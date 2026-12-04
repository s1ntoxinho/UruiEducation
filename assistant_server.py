"""Local HTTP bridge between the Expo study chat and the contest GigaChat API."""

import json
import logging
import os
import sqlite3
from pathlib import Path
from contextlib import closing
from datetime import timedelta
from bot.calendar_link import calendar_exchange, calendar_grant
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

from bot.clients import ApiError, GigaChat, MAX_VOICE_BYTES, configured_gigachat_model, configured_lesson_model
from bot.app_quiz import generate_quiz
from bot.diary import DemoDiary, DiaryError, configured_diary, monday, school_today
from bot.family import CURRICULUM, topics_from_past_weeks, topics_in_catalog
from bot.privacy import CITY_ONLY, PRECISE_LOCATION, WEATHER_REQUEST
from bot.speech import AUDIO_FORMATS, SpeechRecognition
from school_calendar import act_status, calendar_for_grade
from weather_service import forecast


EXPO_ORIGINS = {"http://localhost:8081", "http://127.0.0.1:8081"}
MAX_BODY_BYTES = 32_768
DB_PATH = Path(__file__).resolve().parent / ".urui" / "bot.sqlite3"
TUTOR_PROMPT = """
Ты Уруй, дружелюбный учебный помощник школьника. Отвечай по-русски и подстраивайся
под уровень 5 класса. Если спрашивают о конкретной задаче, дай подсказку или
разбери похожий пример и предложи школьнику сделать следующий шаг самому.
На теоретические вопросы отвечай простым языком. Можно дать обратную связь на
попытку ученика. Не проси личные данные и не утверждай, что можешь читать школьный
дневник, менять календарь или выполнять внешние действия. Ответ до 1200 символов.
Верни только JSON с одним строковым полем answer.
"""


def valid_messages(value):
    if not isinstance(value, dict):
        return None
    messages = value.get("messages")
    if not isinstance(messages, list) or not 1 <= len(messages) <= 9 or len(messages) % 2 != 1:
        return None
    previous_roles = ("user", "assistant")
    for index, message in enumerate(messages):
        if not isinstance(message, dict) or message.get("role") != previous_roles[index % 2]:
            return None
        text = message.get("text")
        if not isinstance(text, str) or not text.strip() or len(text) > 1600:
            return None
    return [{"role": message["role"], "content": message["text"]} for message in messages]


class StudyChatHandler(BaseHTTPRequestHandler):
    def log_message(self, _format, *_args):
        return

    def send_json(self, status, value=None):
        data = json.dumps(value, ensure_ascii=False).encode("utf-8") if value is not None else b""
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Vary", "Origin")
        if self.headers.get("Origin") in EXPO_ORIGINS:
            self.send_header("Access-Control-Allow-Origin", self.headers["Origin"])
            self.send_header("Access-Control-Allow-Methods", "POST, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization")
        self.end_headers()
        if data:
            self.wfile.write(data)

    def verify_route(self):
        if self.path not in ("/api/study-chat", "/api/calendar", "/api/voice", "/api/quiz"):
            self.send_json(404, {"error": "not_found"})
            return False
        origin = self.headers.get("Origin")
        if origin is not None and origin not in EXPO_ORIGINS:
            self.send_json(403, {"error": "origin_denied"})
            return False
        return True

    def do_OPTIONS(self):
        if self.verify_route():
            self.send_json(204)

    def do_GET(self):
        url = urlsplit(self.path)
        if url.path == "/api/weather":
            try:
                self.send_json(200, forecast())
            except (ApiError, ValueError):
                self.send_json(503, {"error":"weather_unavailable"})
            return
        if url.path == "/health":
            self.send_json(200, {"gigachat": self.server.model is not None})
            return
        if url.path not in ("/api/school-calendar", "/api/act-status"):
            self.send_json(404, {"error": "not_found"})
            return
        raw_grade = parse_qs(url.query).get("grade", ["5"])[0]
        if raw_grade not in {str(n) for n in range(1, 12)}:
            self.send_json(400, {"error": "invalid_grade"})
            return
        grade = int(raw_grade)
        self.send_json(200, calendar_for_grade(grade) if url.path == "/api/school-calendar" else act_status(grade))

    def database_path(self):
        return Path(os.environ.get("URUI_DB") or DB_PATH)

    def calendar_request(self, data):
        path = self.database_path()
        try:
            auth = self.headers.get("Authorization","")
            if not auth.startswith("Bearer "):
                raise PermissionError()
            with closing(sqlite3.connect(path.resolve().as_uri()+"?mode=rw", uri=True)) as db, db:
                db.row_factory = sqlite3.Row
                db.execute("BEGIN IMMEDIATE")
                result = calendar_exchange(db,auth[7:],data)
        except PermissionError:
            self.send_json(403, {"error":"grant_expired"})
        except ValueError:
            self.send_json(400, {"error":"invalid_event"})
        except sqlite3.Error:
            self.send_json(503, {"error":"calendar_unavailable"})
        else:
            self.send_json(200, result)

    def voice_request(self, audio, content_type):
        try:
            text = self.server.speech.transcribe(audio, content_type)
        except ApiError as error:
            if error.service == "Audio":
                self.send_json(error.status, {"error": "invalid_recording"})
            else:
                self.send_json(503, {"error": "speech_unavailable"})
            return
        if not text:
            self.send_json(422, {"error": "no_speech"})
            return
        self.send_json(200, {"text": text[:1600]})

    def quiz_scope(self):
        authorization = self.headers.get("Authorization")
        today = school_today()
        if authorization is None:
            return 5, DemoDiary().school_topics(5, today), "demo"
        if not authorization.startswith("Bearer "):
            raise PermissionError()
        path = self.database_path()
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
            _actor, child, _family = calendar_grant(db, authorization[7:])
            grade = db.execute("SELECT grade FROM profiles WHERE chat_id=?", (child,)).fetchone()[0]
            diary = configured_diary()
            if not diary.live:
                return grade, diary.school_topics(grade, today), "demo"
            binding = db.execute("SELECT sgo_student_id FROM diary_binding WHERE child_id=?", (child,)).fetchone()
        if not binding or not binding[0] or binding[0] != diary.student_id:
            raise PermissionError()
        weeks = [diary.week(monday(today - timedelta(days=days))) or () for days in (0, 7)]
        catalog = json.loads(CURRICULUM.read_text(encoding="utf-8"))["subjects"]
        topics = topics_from_past_weeks(tuple(topics_in_catalog(catalog, grade)), weeks, today)
        return grade, topics, "diary"

    def quiz_request(self):
        model = self.server.quiz_model
        try:
            grade, topics, scope = self.quiz_scope()
            if not topics:
                self.send_json(422, {"error": "no_covered_topics"})
                return
            if model is None:
                self.send_json(503, {"error": "not_configured"})
                return
            quiz = generate_quiz(model, grade, topics)
        except PermissionError:
            self.send_json(403, {"error": "grant_expired"})
        except (DiaryError, sqlite3.Error, OSError):
            self.send_json(503, {"error": "diary_unavailable"})
        except ApiError as error:
            self.send_json(429 if error.status == 429 else 502, {"error": "provider_unavailable"})
        else:
            self.send_json(200, {**quiz, "scope": scope})

    def do_POST(self):
        if not self.verify_route():
            return
        voice = self.path == "/api/voice"
        content_type = self.headers.get_content_type()
        if content_type not in (AUDIO_FORMATS if voice else {"application/json"}):
            self.send_json(415, {"error": "unsupported_format"})
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            length = 0
        if not 1 <= length <= (MAX_VOICE_BYTES if voice else MAX_BODY_BYTES):
            self.send_json(413, {"error": "invalid_body_size"})
            return
        try:
            self.connection.settimeout(10)
            raw = self.rfile.read(length)
            if len(raw) != length:
                raise ValueError()
            if voice:
                self.voice_request(raw, content_type)
                return
            data = json.loads(raw)
            if self.path == "/api/quiz":
                if not isinstance(data, dict):
                    raise ValueError()
                self.quiz_request()
                return
            if self.path == "/api/calendar":
                if not isinstance(data,dict):
                    self.send_json(400, {"error":"invalid_event"})
                    return
                self.calendar_request(data)
                return
            messages = valid_messages(data)
        except (OSError, ValueError):
            messages = None
        if messages is None:
            self.send_json(400, {"error": "invalid_messages"})
            return
        if WEATHER_REQUEST.search(messages[-1]["content"]) and any(
            PRECISE_LOCATION.search(message["content"]) for message in messages
        ):
            self.send_json(200, {"answer": CITY_ONLY, "source": "privacy"})
            return
        if self.server.model is None:
            self.send_json(503, {"error": "not_configured"})
            return
        try:
            result = self.server.model.complete_messages(TUTOR_PROMPT, messages, max_tokens=650)
            answer = result.get("answer") if isinstance(result, dict) else None
            if not isinstance(answer, str) or not answer.strip() or len(answer) > 1600:
                raise ApiError("GigaChat")
        except ApiError as error:
            status = 429 if error.status == 429 else 502
            logging.warning("Учебный чат: %s", error)
            self.send_json(status, {"error": "provider_unavailable"})
            return
        self.send_json(200, {"answer": answer.strip()})


def main():
    key = (os.environ.get("TEAM_KEY") or os.environ.get("GIGACHAT_API_KEY") or "").strip()
    model_name = configured_gigachat_model()
    with ThreadingHTTPServer(("127.0.0.1", 8765), StudyChatHandler) as server:
        server.model = GigaChat(key, model_name) if key else None
        server.quiz_model = GigaChat(key, configured_lesson_model()) if key else None
        server.speech = SpeechRecognition(server.model)
        print("Учебный чат: http://127.0.0.1:8765", flush=True)
        print("Режим: " + (model_name if key else "встроенные подсказки в приложении"), flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
