from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
from threading import Thread
from unittest import TestCase
from unittest.mock import Mock, patch

from bot.__main__ import Bot
from bot.clients import ApiError
from bot.diary_login import LoginPageHandler, PAGE_PATH, REDIRECT_PATH, SGO_LOGIN_URL, diary_login_url, render_page
from bot.store import Store

class LoginPageTests(TestCase):
    def setUp(self):
        server = ThreadingHTTPServer(("127.0.0.1", 0), LoginPageHandler)
        server.page = render_page("UruiDemoBot")
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(thread.join)
        self.addCleanup(server.shutdown)
        self.port = server.server_port

    def get(self, path):
        connection = HTTPConnection("127.0.0.1", self.port, timeout=4)
        try:
            connection.request("GET", path)
            response = connection.getresponse()
            return response.status, response.headers, response.read().decode("utf-8")
        finally:
            connection.close()

    def test_page_links_to_official_login_and_back_to_bot(self):
        status, headers, html = self.get(PAGE_PATH)
        self.assertEqual(status, 200)
        self.assertEqual(headers["Referrer-Policy"], "no-referrer")
        self.assertIn(f'href="{REDIRECT_PATH}"', html)
        self.assertIn('href="https://t.me/UruiDemoBot?start=diary_return"', html)
        self.assertNotIn("<form", html)

    def test_destination_is_fixed_even_with_a_query_string(self):
        status, headers, _ = self.get(REDIRECT_PATH + "?next=https://example.org/")
        self.assertEqual((status, headers["Location"]), (303, SGO_LOGIN_URL))
        self.assertEqual(self.get("/callback")[0], 404)


class LoginCommandTests(TestCase):
    def setUp(self):
        self.store = Store(":memory:")
        self.addCleanup(self.store.db.close)
        with self.store.db:
            self.store.create_parent(10, "Демо родитель")
            self.store.link_child(11, "Демо ученик", self.store.invite(10), 6)
        self.telegram = Mock()
        self.bot = Bot(self.telegram, Mock(), self.store)

    def command(self, chat_id, update_id):
        self.bot.process_update({"update_id": update_id, "message": {
            "chat": {"id": chat_id, "type": "private"}, "from": {"id": chat_id}, "text": "/connect_diary",
        }})

    def test_parent_receives_configured_page_and_child_gets_guidance(self):
        with patch.dict("os.environ", {"URUI_DIARY_LOGIN_URL": "https://urui.example/connect-diary"}):
            self.command(11, 1)
            self.telegram.send.assert_not_called()
            self.command(10, 2)
        message = self.telegram.send.call_args
        self.assertEqual(message.args[0], 10)
        self.assertEqual(message.kwargs["reply_markup"]["inline_keyboard"][0][0]["url"],
                         "https://urui.example/connect-diary")

    def test_button_delivery_failure_leaves_the_official_link_in_outbox(self):
        self.telegram.send.side_effect = ApiError("Telegram", 503)
        with patch.dict("os.environ", {"URUI_DIARY_LOGIN_URL": ""}):
            self.command(10, 1)
        self.assertIn(SGO_LOGIN_URL, self.store.next_delivery()["text"])

    def test_non_https_url_uses_the_official_school_link(self):
        with patch.dict("os.environ", {"URUI_DIARY_LOGIN_URL": "http://example.org/diary"}):
            self.assertEqual(diary_login_url(), SGO_LOGIN_URL)
