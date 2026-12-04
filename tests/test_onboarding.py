import json
from unittest import TestCase
from unittest.mock import Mock, patch

from bot.__main__ import Bot
from bot.onboarding import GUIDE_VIDEO
from bot.store import Store


class OnboardingTests(TestCase):
    def setUp(self):
        self.store = Store(":memory:")
        self.addCleanup(self.store.db.close)
        self.telegram = Mock()
        self.bot = Bot(self.telegram, Mock(), self.store, username="UruiDemoBot")

    def send(self, sender, text):
        self.bot.process_update({"update_id": self.store.offset(), "message": {
            "chat": {"id": sender, "type": "private"},
            "from": {"id": sender, "first_name": {1: "Лена", 2: "Саша"}.get(sender, "Ученик")},
            "text": text,
        }})

    def click(self, sender, data, *, chat_id=None, chat_type="private"):
        self.bot.process_update({"update_id": self.store.offset(), "callback_query": {
            "id": "test", "data": "onboard:" + data,
            "message": {"chat": {"id": sender if chat_id is None else chat_id, "type": chat_type}},
            "from": {"id": sender, "first_name": "Лена"},
        }})

    def code(self):
        return self.store.db.execute("SELECT code FROM invites").fetchone()["code"]

    def test_registration_diary_return_and_link_with_grade(self):
        self.send(1, "/start")
        row = self.store.next_delivery()
        self.assertIn("Я родитель", str(json.loads(row["reply_markup"])))
        self.click(1, "parent")
        self.assertEqual(self.store.profile(1)["role"], "parent")
        self.assertIsNone(self.store.db.execute("SELECT code FROM invites").fetchone())
        options = self.telegram.send.call_args.kwargs["reply_markup"]["inline_keyboard"]
        self.assertEqual(options[1][0]["callback_data"], "onboard:diary_return")
        self.send(1, "/start diary_return")
        self.click(1, "invite")
        code = self.code()
        self.send(2, f"/start join_{code}")
        self.assertEqual(self.store.pending_child_invite(2), code)
        self.send(2, "12 класс")
        self.assertIsNone(self.store.profile(2))
        self.send(2, "6 класс")
        self.assertEqual(self.store.profile(2)["grade"], 6)
        self.assertEqual(self.store.profile(2)["parent_id"], 1)
        self.send(3, f"/start join_{code}")
        self.send(3, "5")
        self.assertIsNone(self.store.profile(3))
        self.bot.flush()
        self.assertTrue(any(f"https://t.me/UruiDemoBot?start=join_{code}" in call.args[1] for call in self.telegram.send.call_args_list))

    def test_invalidated_invite_can_be_replaced_and_paired_by_code(self):
        self.send(1, "/parent")
        self.send(1, "/invite")
        old_code = self.code()
        self.send(2, f"/start join_{old_code}")
        self.send(1, "/invite")
        self.assertIsNone(self.store.pending_child_invite(2))
        self.send(2, "6")
        self.assertIsNone(self.store.profile(2))
        self.send(2, f"/child {self.code()} 6")
        self.assertEqual(self.store.profile(2)["parent_id"], 1)

    def test_parent_actions_require_same_private_chat(self):
        self.click(1, "parent", chat_type="group")
        self.assertIsNone(self.store.profile(1))
        self.click(1, "parent", chat_id=3)
        self.assertIsNone(self.store.profile(3))
        self.click(2, "invite")
        self.assertIsNone(self.store.db.execute("SELECT code FROM invites").fetchone())

    def test_guide_works_before_registration(self):
        with patch("bot.__main__.GUIDE_VIDEO", GUIDE_VIDEO):
            self.send(2, "/guide")
        self.assertEqual(self.telegram.send_video.call_args.args[:2], (2, GUIDE_VIDEO))
        self.assertIn("Уруй за минуту", self.store.next_delivery()["text"])
