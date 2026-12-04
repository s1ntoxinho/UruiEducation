import unittest
from datetime import datetime
from unittest.mock import Mock, patch

from bot.__main__ import Bot
from bot.calendar_link import calendar_exchange, issue
from bot.diary import SCHOOL_TZ
from bot.store import Store


class CalendarBridgeTests(unittest.TestCase):
    def test_app_event_in_morning_message_with_idempotence_and_isolation(self):
        store = Store(":memory:")
        self.addCleanup(store.db.close)
        bot = Bot(Mock(), Mock(), store)
        bot.family.now = lambda: datetime(2026,12,4,7,tzinfo=SCHOOL_TZ)
        for parent in (100,200):
            store.create_parent(parent,"Демо")
            store.link_child(parent+1,"Школьник",store.invite(parent),5)
        token = issue(store.db,100,101)
        other = issue(store.db,200,201)
        body = {"action":"add","event":{"id":"ui-1","title":"Турнир по волейболу","time":"17:00",
                                        "date":"2026-12-04","icon":"🏆","source":"school"}}
        with store.db:
            calendar_exchange(store.db,token,body)
            self.assertEqual(len(calendar_exchange(store.db,token,body)["events"]),1)
            self.assertEqual(calendar_exchange(store.db,other,{"action":"list"})["events"],[])
            self.assertEqual(calendar_exchange(store.db,token,{"action":"list"})["events"][0]["icon"],"🏆")
            bot.planner.run(store.profile(101),"morning","07:00")
        with patch("bot.planner.weather_text",return_value="Якутск · −20 °C"):
            bot.planner.tick()
        summary = store.db.execute("SELECT text FROM outbox WHERE chat_id=101 ORDER BY id DESC LIMIT 1").fetchone()[0]
        self.assertIn("Турнир по волейболу",summary)
        self.assertIn("17:00",summary)
        store.db.execute("DELETE FROM calendar_grants")
        with self.assertRaises(PermissionError):
            calendar_exchange(store.db,token,body)

