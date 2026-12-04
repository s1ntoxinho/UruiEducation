import hmac
import json
import tempfile
import time
import unittest
from contextlib import closing
from datetime import timedelta
from http.client import HTTPConnection
from pathlib import Path
from threading import Thread
from urllib.parse import urlencode
from unittest.mock import Mock, patch

from bot.__main__ import Bot
from bot.calendar_link import issue
from bot.diary import school_today
from bot.store import Store
from mini_app_server import INIT_DATA_MAX_AGE, make_server, telegram_user_id


TOKEN = "1234:test-bot"
SECRET = hmac.digest(b"WebAppData", TOKEN.encode(), "sha256")


def init_data(user=10, stamp=None):
    fields = {
        "auth_date": str(int(time.time()) if stamp is None else stamp),
        "signature": "telegram-signature-field",
        "user": json.dumps({"id": user, "first_name": "Тест"}, ensure_ascii=False),
    }
    message = "\n".join(f"{name}={value}" for name, value in sorted(fields.items())).encode()
    return urlencode({**fields, "hash": hmac.digest(SECRET, message, "sha256").hex()})


class FakeModel:
    def __init__(self):
        self.last_messages = []
        self.last_prompt = ""
        self.decision = None
        self.transcribe = Mock(return_value="Проверка речи")

    def complete(self, prompt, context):
        return self.decision

    def complete_messages(self, prompt, messages, **_kwargs):
        self.last_prompt = prompt
        self.last_messages = messages
        question = messages[-1]["content"]
        if question.startswith('{"request":'):
            question = json.loads(question)["request"]
        return {"answer": question}


class MiniAppTest(unittest.TestCase):
    def test_telegram_signature_and_age(self):
        now = int(time.time())
        signed = init_data(stamp=now)
        self.assertEqual(telegram_user_id(signed, SECRET, now), 10)
        for invalid in ("", signed + "&auth_date=1", signed.replace("10%2C", "11%2C"),
                        init_data(stamp=now - INIT_DATA_MAX_AGE - 1), init_data(stamp=now + 31),
                        init_data(user=True)):
            with self.subTest(invalid=invalid), self.assertRaises(PermissionError):
                telegram_user_id(invalid, SECRET, now)

    def test_web_assets_and_authenticated_api(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            web = root / "web"
            web.mkdir()
            (web / "index.html").write_text("<html><head></head><body>Уруй</body></html>", encoding="utf-8")
            (root / "outside.txt").write_text("outside")
            db_path = root / "bot.sqlite3"
            store = Store(db_path)
            with closing(store.db) as db, db:
                bot = Bot(Mock(), Mock(), store)
                store.create_parent(10, "Родитель")
                store.create_parent(11, "Другая семья")
                store.link_child(12, "Ребёнок", store.invite(10), 7)
                grant = issue(db, 10, 12)
                child_grant = issue(db, 12, 12)
                bot.handle_message(10, "Родитель", {"text": "Меня зовут Вася"})
                bot.handle_message(12, "Ребёнок", {"text": "Запомни: мне проще учиться на примерах"})

            model = FakeModel()
            with make_server(("127.0.0.1", 0), TOKEN, web, db_path, model) as server:
                worker = Thread(target=server.serve_forever)
                worker.start()
                self.addCleanup(worker.join)
                try:
                    def request(method, path, data=None, headers=None):
                        with closing(HTTPConnection(*server.server_address, timeout=5)) as client:
                            body = json.dumps(data) if isinstance(data, dict) else data
                            client.request(method, path, body,
                                           {"Content-Type": "application/json", **(headers or {})})
                            response = client.getresponse()
                            return response.status, response.read()

                    status, html = request("GET", "/")
                    self.assertEqual(status, 200)
                    self.assertIn(b"telegram.org/js/telegram-web-app.js", html)
                    self.assertEqual(request("GET", "/%2E%2E/outside.txt")[0], 404)

                    messages = {"messages": [{"role": "user", "text": "Дроби"}]}
                    self.assertEqual(request("POST", "/api/study-chat", messages)[0], 401)
                    self.assertEqual(request("POST", "/api/quiz", {})[0], 401)
                    self.assertEqual(request("POST", "/api/voice", {})[0], 401)
                    registered = {"X-Telegram-Init-Data": init_data()}
                    unknown = {"X-Telegram-Init-Data": init_data(user=99)}
                    self.assertEqual(request("POST", "/api/study-chat", messages, unknown)[0], 403)
                    status, result = request("POST", "/api/study-chat", messages, registered)
                    self.assertEqual((status, json.loads(result)), (200, {"answer": "Дроби"}))
                    name_query = {"messages": [{"role": "user", "text": "Как меня зовут?"}]}
                    status, result = request("POST", "/api/study-chat", name_query, registered)
                    self.assertEqual((status, json.loads(result)["answer"]), (200, "Тебя зовут Вася."))
                    status, result = request("POST", "/api/study-chat", name_query, {"X-Telegram-Init-Data": init_data(user=11)})
                    self.assertEqual((status, json.loads(result)["answer"]), (200, "Напиши «Меня зовут …», и я запомню имя."))
                    follow_up = {"messages": [{"role": "user", "text": "А как их складывать?"}]}
                    self.assertEqual(request("POST", "/api/study-chat", follow_up, registered)[0], 200)
                    model_data = json.loads(model.last_messages[-1]["content"])
                    self.assertEqual(model_data["request"], "А как их складывать?")
                    self.assertIn("Имя пользователя: Вася", model_data["saved_notes"])

                    learner_headers = {"X-Telegram-Init-Data": init_data(user=12)}
                    self.assertEqual(request("POST", "/api/study-chat", messages, learner_headers)[0], 200)
                    self.assertIn("7 класс", model.last_prompt)
                    model_data = json.loads(model.last_messages[-1]["content"])
                    self.assertEqual(model_data, {"request": "Дроби", "saved_notes": ["мне проще учиться на примерах"]})
                    calendar = {"messages": [{"role": "user", "text": "Что будем завтра делать?"}],
                                "calendar": [{"date": "2026-12-05", "time": "11:00",
                                              "title": "Окружающий мир", "source": "school"}]}
                    self.assertEqual(request("POST", "/api/study-chat", calendar, learner_headers)[0], 200)
                    model_data = json.loads(model.last_messages[-1]["content"])
                    self.assertEqual(model_data["calendar"], calendar["calendar"])
                    unrelated = {**calendar, "messages": [{"role": "user", "text": "Объясни, почему идёт дождь."}]}
                    self.assertEqual(request("POST", "/api/study-chat", unrelated, learner_headers)[0], 200)
                    self.assertNotIn("calendar", json.loads(model.last_messages[-1]["content"]))
                    tomorrow = (school_today() + timedelta(days=1)).isoformat()
                    model.decision = {"action": "add", "title": "Футбол", "date": tomorrow,
                                      "time": "17:00", "source": "family"}
                    add_request = {"messages": [{"role": "user", "text": "Добавь футбол завтра в 17:00"}],
                                   "calendar": calendar["calendar"]}
                    status, result = request("POST", "/api/study-chat", add_request, learner_headers)
                    self.assertEqual((status, json.loads(result)["calendarChange"]),
                                     (200, {"action": "add", "title": "Футбол", "date": tomorrow,
                                            "time": "17:00", "source": "family"}))
                    self.assertEqual(request("POST", "/api/study-chat", messages, registered)[0], 200)
                    self.assertNotIn("мне проще учиться на примерах", str(model.last_messages))

                    clear = {"messages": [{"role": "user", "text": "Очисти память"}]}
                    self.assertEqual(request("POST", "/api/study-chat", clear, learner_headers)[0], 200)
                    store = Store(db_path)
                    with closing(store.db) as db, db:
                        Bot(Mock(), Mock(), store).handle_message(12, "Ребёнок", {"text": "Что ты запомнил?"})
                        answer = db.execute("SELECT text FROM outbox WHERE chat_id=12 ORDER BY id DESC LIMIT 1").fetchone()[0]
                    self.assertIn("Сохранённых заметок пока нет", answer)

                    audio = b"\x00\x00\x00\x18ftypM4A "
                    audio_headers = {**registered, "Content-Type": "application/octet-stream"}
                    with patch("bot.speech.convert_recording", return_value=b"OggSnormalized") as converter:
                        status, result = request("POST", "/api/voice", audio, audio_headers)
                    self.assertEqual((status, json.loads(result)), (200, {"text": "Проверка речи"}))
                    converter.assert_called_once_with(audio, "audio/mp4", pcm=False)
                    model.transcribe.assert_called_once_with(b"OggSnormalized")

                    wav = b"RIFF\x00\x00\x00\x00WAVE"
                    model.transcribe.side_effect = ["", "Вопрос по математике"]
                    with patch("bot.speech.convert_recording", side_effect=[b"OggSoriginal", b"OggSenhanced"]) as converter:
                        status, result = request("POST", "/api/voice", wav, {**registered, "Content-Type": "audio/wav"})
                    self.assertEqual((status, json.loads(result)), (200, {"text": "Вопрос по математике"}))
                    converter.assert_called_with(wav, "audio/wav", pcm=False, normalize=True)

                    private_query = {"messages": [{"role": "user", "text": "Погода по координатам 62,034; 129,731?"}]}
                    status, result = request("POST", "/api/study-chat", private_query, registered)
                    self.assertEqual((status, json.loads(result)["source"]), (200, "privacy"))

                    calendar = {"Authorization": "Bearer " + grant}
                    other_user = {"X-Telegram-Init-Data": init_data(user=11)}
                    child = {"X-Telegram-Init-Data": init_data(user=12)}
                    payload = {"action": "list"}
                    self.assertEqual(request("POST", "/api/calendar", payload, {**calendar, **other_user})[0], 403)
                    self.assertEqual(request("POST", "/api/quiz", {}, {**calendar, **child})[0], 403)
                    self.assertEqual(request("POST", "/api/calendar", payload, {**calendar, **child})[0], 403)
                    status, result = request("POST", "/api/calendar", payload, {**calendar, **registered})
                    self.assertEqual((status, json.loads(result)), (200, {"events": []}))
                    child_headers = {**child, "Authorization": "Bearer " + child_grant}
                    self.assertEqual(request("POST", "/api/calendar", payload, child_headers)[0], 200)
                    self.assertEqual(request("POST", "/api/calendar", {"action": "remove"}, child_headers)[0], 400)
                finally:
                    server.shutdown()


if __name__ == "__main__":
    unittest.main()
