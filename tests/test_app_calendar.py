import unittest
from datetime import date

from bot.app_calendar import is_change_request, plan_change
from bot.clients import ApiError

TODAY = date(2026, 12, 4)
EVENTS = [
    {"date": "2026-12-04", "time": "09:00", "title": "Математика", "source": "school"},
    {"date": "2026-12-05", "time": "16:00", "title": "Волейбол", "source": "family"},
]


class FakeModel:
    def __init__(self, decision=None, error=None):
        self.decision = decision
        self.error = error
        self.context = None

    def complete(self, prompt, context):
        self.context = context
        if self.error is not None:
            raise self.error
        return self.decision


class ChangeRequestTest(unittest.TestCase):
    def test_only_calendar_edits_reach_the_model(self):
        for text in ("Добавь футбол завтра в 17:00", "Перенеси волейбол на 18:00",
                     "Убери тренировку из календаря", "Поставь в календарь секцию теннис"):
            with self.subTest(text=text):
                self.assertTrue(is_change_request(text))
        for text in ("Что у меня сегодня?", "Объясни дроби", "Удали заметку из памяти",
                     "Добавь хлеб в покупки"):
            with self.subTest(text=text):
                self.assertFalse(is_change_request(text))


class PlanChangeTest(unittest.TestCase):
    def test_added_event_uses_the_requested_day(self):
        model = FakeModel({"action": "add", "title": "Футбол", "date": "2026-12-05",
                           "time": "17:00", "source": "family"})
        answer, change = plan_change(model, "Добавь футбол завтра в 17:00", EVENTS, TODAY)
        self.assertEqual(answer, "Добавил в календарь: «Футбол», завтра в 17:00.")
        self.assertEqual(change, {"action": "add", "title": "Футбол", "date": "2026-12-05",
                                  "time": "17:00", "source": "family"})
        self.assertEqual(model.context["events"], EVENTS)

    def test_move_uses_the_calendar_spelling_and_original_day(self):
        model = FakeModel({"action": "move", "title": "волейбол", "date": "2026-12-06", "time": "18:00"})
        answer, change = plan_change(model, "Перенеси волейбол на воскресенье в 18:00", EVENTS, TODAY)
        self.assertEqual(answer, "Перенёс «Волейбол» на 06.12 в 18:00.")
        self.assertEqual(change, {"action": "move", "title": "Волейбол", "date": "2026-12-06",
                                  "time": "18:00", "from": "2026-12-05"})

    def test_remove_keeps_the_day_of_the_event(self):
        model = FakeModel({"action": "remove", "title": "Математика"})
        answer, change = plan_change(model, "Убери математику", EVENTS, TODAY)
        self.assertEqual(answer, "Убрал «Математика» из календаря на сегодня.")
        self.assertEqual(change, {"action": "remove", "title": "Математика", "date": "2026-12-04"})

    def test_unknown_or_invalid_decisions_change_nothing(self):
        cases = [
            None,
            {},
            {"action": "none"},
            {"action": "add", "title": "Футбол", "date": "2026-12-05", "time": "25:00"},
            {"action": "add", "title": "Футбол", "date": "2026-12-01", "time": "17:00"},
            {"action": "add", "title": "", "date": "2026-12-05", "time": "17:00"},
            {"action": "move", "title": "Хоккей", "date": "2026-12-06", "time": "18:00"},
            {"action": "remove", "title": "Хоккей"},
        ]
        for decision in cases:
            with self.subTest(decision=decision):
                self.assertIsNone(plan_change(FakeModel(decision), "Добавь футбол завтра", EVENTS, TODAY))

    def test_provider_failure_reaches_the_request_handler(self):
        model = FakeModel(error=ApiError("GigaChat", 502))
        with self.assertRaises(ApiError):
            plan_change(model, "Добавь футбол завтра в 17:00", EVENTS, TODAY)


if __name__ == "__main__":
    unittest.main()
