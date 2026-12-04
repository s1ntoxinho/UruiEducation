"""Local HTTP bridge between the Expo study chat and the contest GigaChat API."""

import json
import logging
import os
import re
import sqlite3
from pathlib import Path
from contextlib import closing
from datetime import timedelta
from bot.calendar_link import calendar_exchange, calendar_grant
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

from bot.clients import (
    ApiError, GigaChat, MAX_VOICE_BYTES, configured_chat_client, configured_chat_model, configured_gigachat_model,
    configured_lesson_model,
)
from bot.app_quiz import generate_quiz
from bot.app_calendar import is_change_request, plan_change
from bot.diary import DemoDiary, DiaryError, configured_diary, monday, school_today
from bot.dialogue import MESSAGE_LIMIT, RECENT_TURNS, answer_chat, memory_reply, model_history
from bot.family import CURRICULUM, topics_from_past_weeks, topics_in_catalog
from bot.privacy import CITY_ONLY, PRECISE_LOCATION, WEATHER_REQUEST
from bot.speech import VOICE_CONTENT_TYPES, SpeechRecognition
from school_calendar import act_status, calendar_for_grade
from weather_service import forecast


EXPO_ORIGINS = {"http://localhost:8081", "http://127.0.0.1:8081"}
MAX_BODY_BYTES = 65_536
DB_PATH = Path(__file__).resolve().parent / ".urui" / "bot.sqlite3"
CALENDAR_QUESTION = re.compile(r"календар|расписан|план на |\bчто\b.{0,24}\b(?:сегодня|завтра|послезавтра)\b", re.I)


def valid_messages(value):
    if not isinstance(value, dict):
        return None
    messages = value.get("messages")
    if not isinstance(messages, list) or not 1 <= len(messages) <= 2 * RECENT_TURNS + 1 or len(messages) % 2 != 1:
        return None
    previous_roles = ("user", "assistant")
    for index, message in enumerate(messages):
        if not isinstance(message, dict) or message.get("role") != previous_roles[index % 2]:
            return None
        text = message.get("text")
        if not isinstance(text, str) or not text.strip() or len(text) > MESSAGE_LIMIT:
            return None
    return [{"role": message["role"], "content": message["text"]} for message in messages]


CALENDAR_LIMIT = 80


def valid_calendar(value):
    if value is None:
        return []
    if not isinstance(value, list) or len(value) > CALENDAR_LIMIT:
        raise ValueError()
    events = []
    for item in value:
        if not isinstance(item, dict):
            raise ValueError()
        date, time, title, source = (item.get(key) for key in ("date", "time", "title", "source"))
        if not isinstance(date, str) or len(date) != 10 or date[4] != "-" or date[7] != "-" \
                or not (date[:4] + date[5:7] + date[8:]).isdigit():
            raise ValueError()
        if not isinstance(time, str) or len(time) > 5 or not isinstance(title, str) \
                or not title.strip() or len(title) > 120 or source not in ("school", "family"):
            raise ValueError()
        events.append({"date": date, "time": time, "title": title.strip(), "source": source})
    return events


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
            logging.warning("Распознавание речи: %s · формат %s", error, content_type)
            if error.service == "Audio":
                self.send_json(error.status, {"error": "invalid_recording"})
            elif error.service == "FFmpeg":
                self.send_json(503, {"error": "audio_converter_unavailable"})
            elif error.service == "SpeechConfig":
                self.send_json(503, {"error": "speech_not_configured"})
            elif error.status == 429:
                self.send_json(429, {"error": "speech_rate_limited"})
            else:
                self.send_json(503, {"error": "speech_unavailable"})
            return
        if not text:
            logging.warning("Распознавание речи: пустой результат · формат %s · %s байт", content_type, len(audio))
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
        if content_type not in (VOICE_CONTENT_TYPES if voice else {"application/json"}):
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
            calendar = valid_calendar(data.get("calendar")) if isinstance(data, dict) else []
        except (OSError, ValueError):
            messages = None
        if messages is None:
            self.send_json(400, {"error": "invalid_messages"})
            return
        self.send_study_reply(messages, calendar)

    def send_study_reply(self, messages, calendar=()):
        self.send_json(*self.study_reply(messages, calendar=calendar))

    def study_reply(self, messages, memory=None, *, role="child", grade=None, calendar=()):
        question = messages[-1]["content"]
        if WEATHER_REQUEST.search(question) and any(
            PRECISE_LOCATION.search(message["content"]) for message in messages
        ):
            return 200, {"answer": CITY_ONLY, "source": "privacy"}

        reply = memory_reply(question, memory, messages[:-1])
        if reply is not None:
            return 200, {"answer": reply, "source": "identity"}

        if self.server.model is None:
            return 503, {"error": "not_configured"}
        history = memory.messages(question) if memory is not None else model_history(messages[:-1])
        if WEATHER_REQUEST.search(question) and any(PRECISE_LOCATION.search(turn["content"]) for turn in history):
            return 200, {"answer": CITY_ONLY, "source": "privacy"}
        try:
            if calendar and is_change_request(question):
                planned = plan_change(self.server.model, question, calendar, school_today())
                if planned is not None:
                    answer, change = planned
                    if memory is not None:
                        memory.record(question, answer)
                    return 200, {"answer": answer, "calendarChange": change}
            notes = memory.facts() if memory is not None else ()
            query = question.casefold()
            relevant_calendar = calendar if CALENDAR_QUESTION.search(question) or any(
                event["title"].casefold() in query for event in calendar
            ) else ()
            answer = answer_chat(self.server.model, [*history, messages[-1]], role=role, grade=grade,
                                 notes=notes, calendar=relevant_calendar)
        except ApiError as error:
            logging.warning("Учебный чат: %s%s", error, f" · {error.reason}" if error.reason else "")
            if error.status == 429:
                return 429, {"error": "provider_rate_limited"}
            return 502, {"error": "provider_unavailable"}
        if memory is not None:
            memory.record(question, answer)
        return 200, {"answer": answer}


def main():
    key = (os.environ.get("TEAM_KEY") or os.environ.get("GIGACHAT_API_KEY") or "").strip()
    model_name = configured_chat_model()
    with ThreadingHTTPServer(("127.0.0.1", 8765), StudyChatHandler) as server:
        server.model = configured_chat_client(key) if key else None
        server.quiz_model = GigaChat(key, configured_lesson_model()) if key else None
        server.speech = SpeechRecognition(GigaChat(key, configured_gigachat_model()) if key else None, retry_empty=True)
        print("Учебный чат: http://127.0.0.1:8765", flush=True)
        print("Режим: " + (model_name if key else "встроенные подсказки в приложении"), flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
