import hmac
import json
import tempfile
import time
import unittest
from contextlib import closing
from http.client import HTTPConnection
from pathlib import Path
from threading import Thread
from urllib.parse import urlencode
from unittest.mock import Mock

from bot.__main__ import Bot
from bot.calendar_link import issue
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
    def complete_messages(self, _prompt, messages, **_kwargs):
        return {"answer": messages[-1]["content"]}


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
                Bot(Mock(), Mock(), store)
                store.create_parent(10, "Родитель")
                store.create_parent(11, "Другая семья")
                store.link_child(12, "Ребёнок", store.invite(10), 5)
                grant = issue(db, 10, 12)
                child_grant = issue(db, 12, 12)

            with make_server(("127.0.0.1", 0), TOKEN, web, db_path, FakeModel()) as server:
                worker = Thread(target=server.serve_forever)
                worker.start()
                self.addCleanup(worker.join)
                try:
                    def request(method, path, data=None, headers=None):
                        with closing(HTTPConnection(*server.server_address, timeout=5)) as client:
                            client.request(method, path, json.dumps(data) if data is not None else None,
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
