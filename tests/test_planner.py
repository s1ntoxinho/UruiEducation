import json
import unittest
from datetime import datetime, timedelta
from unittest.mock import Mock, patch

from bot.__main__ import Bot
from bot.clients import ApiError
from bot.diary import SCHOOL_TZ
from bot.store import Store
from weather_service import cached


class PlannerTests(unittest.TestCase):
    def setUp(self):
        self.store = Store(":memory:")
        self.addCleanup(self.store.db.close)
        self.bot = Bot(Mock(), Mock(), self.store)
        self.now = datetime(2026, 12, 4, 7, 0, tzinfo=SCHOOL_TZ)
        self.bot.family.now = lambda: self.now
        with self.store.db:
            for parent in (100, 200):
                self.store.create_parent(parent, "Родитель")
                self.store.link_child(parent+1, "Ребёнок", self.store.invite(parent), 5)
        self.update = 0

    def send(self, who, text):
        self.update += 1
        self.bot.process_update({"update_id":self.update,"message":{"chat":{"id":who,"type":"private"},
                                "from":{"id":who},"text":text}})

    def messages(self, who):
        return "\n".join(r[0] for r in self.store.db.execute("SELECT text FROM outbox WHERE chat_id=? ORDER BY id",(who,)))

    def test_child_calendar_is_filled_with_the_demo_week(self):
        self.bot.register_child(300, "Новый", f"{self.store.invite(100)} 5")
        rows = self.store.db.execute(
            "SELECT day,clock,calendar,title FROM planner_events WHERE child=300 ORDER BY day,clock").fetchall()
        self.assertEqual(len(rows), 14)
        self.assertEqual(rows[0][:3], (self.now.date().isoformat(), "16:00", "семья"))
        self.assertEqual({row[2] for row in rows}, {"семья"})
        self.bot.planner.seed_demo_week(300, 100)
        self.assertEqual(self.store.db.execute("SELECT count(*) FROM planner_events WHERE child=300").fetchone()[0], 14)

    def test_schedule_command_shows_the_week(self):
        self.bot.register_child(300, "Новый", f"{self.store.invite(100)} 5")
        self.send(300, "/schedule")
        answer = self.messages(300)
        self.assertIn("Волейбол", answer)
        self.assertIn("Плавание", answer)
        self.assertIn("Расписание", answer)

    def test_calendars_and_guarded_parent_changes(self):
        self.send(101,"/event школа 2026-12-04 10:00 Теннис")
        self.send(100,"/event семья 2026-12-04 09:00 Завтрак")
        self.send(101,"/events сегодня")
        answer = self.messages(101)
        self.assertLess(answer.index("семья · Завтрак"), answer.index("школа · Теннис"))
        self.send(101,"/move 2 2026-12-04 11:00")
        self.send(200,"/approve 1")
        self.send(101,"/approve 1")
        self.assertEqual(self.store.db.execute("SELECT clock FROM planner_events WHERE id=2").fetchone()[0],"09:00")
        self.send(100,"/approve 1")
        self.assertEqual(self.store.db.execute("SELECT clock FROM planner_events WHERE id=2").fetchone()[0],"11:00")
        self.send(201,"/remove_event 1")
        self.assertEqual(self.store.db.execute("SELECT count(*) FROM planner_events").fetchone()[0],2)
        self.send(101,"/remove_event 1")
        self.assertEqual(self.store.db.execute("SELECT count(*) FROM planner_events").fetchone()[0],1)

    def test_move_dialog_and_parent_buttons(self):
        self.send(100, "/event школа 2026-12-05 15:00 Футбол")
        self.bot.model.complete.return_value = {"tool": "move_named", "argument": "завтра ? футбол"}
        self.send(101, "Перенеси футбол на завтра")
        self.assertIn("Во сколько перенести «Футбол»", self.messages(101))
        self.assertIsNone(self.store.db.execute("SELECT 1 FROM event_requests").fetchone())

        self.bot = Bot(self.bot.telegram, self.bot.model, self.store)
        self.bot.family.now = lambda: self.now
        self.send(101, "В 17:00")
        self.bot.model.complete.assert_called_once()
        self.assertEqual(self.store.db.execute("SELECT clock FROM planner_events").fetchone()[0], "15:00")
        card = self.store.db.execute("SELECT text,reply_markup FROM outbox WHERE chat_id=100 AND reply_markup IS NOT NULL").fetchone()
        approve, decline = json.loads(card["reply_markup"])["inline_keyboard"][0]

        def click(actor, button):
            self.update += 1
            self.bot.process_update({"update_id": self.update, "callback_query": {
                "id": str(self.update), "from": {"id": actor}, "data": button["callback_data"],
                "message": {"message_id": 1, "chat": {"id": actor, "type": "private"}, "text": card["text"]},
            }})

        click(101, approve)
        click(200, approve)
        self.assertEqual(self.store.db.execute("SELECT clock FROM planner_events").fetchone()[0], "15:00")
        click(100, approve)
        click(100, approve)
        self.assertEqual(self.store.db.execute("SELECT clock FROM planner_events").fetchone()[0], "17:00")
        self.assertEqual(self.messages(101).count("Родитель подтвердил перенос «Футбол» на 05.12.2026 в 17:00."), 1)
        self.bot.telegram.edit_message.assert_called_once()

        self.send(101, "/move 1 2026-12-05 19:00")
        card = self.store.db.execute("""SELECT text,reply_markup FROM outbox WHERE chat_id=100
            AND reply_markup IS NOT NULL ORDER BY id DESC LIMIT 1""").fetchone()
        decline = json.loads(card["reply_markup"])["inline_keyboard"][0][1]
        click(100, decline)
        self.assertEqual(self.store.db.execute("SELECT clock FROM planner_events").fetchone()[0], "17:00")
        self.assertIn("Родитель отклонил изменение события «Футбол».", self.messages(101))

    def test_calendar_approval_migrates_existing_requests(self):
        self.send(100, "/event школа 2026-12-05 15:00 Футбол")
        self.send(101, "/move 1 завтра 17:30")
        self.store.db.execute("ALTER TABLE event_requests DROP COLUMN requester")
        self.bot = Bot(self.bot.telegram, self.bot.model, self.store)
        self.send(100, "/approve 1")
        self.assertEqual(self.store.db.execute("SELECT clock FROM planner_events").fetchone()[0], "17:30")
        self.assertIn("Изменение календаря подтверждено.", self.messages(100))

    def test_move_draft_rejects_stale_event_and_can_be_cancelled(self):
        self.send(100, "/event семья 2026-12-05 15:00 Тренировка")
        self.send(101, "/move 1 завтра")
        self.send(100, "/move 1 2026-12-05 16:00")
        self.send(101, "В 17:00")
        self.assertIn("Запрос на перенос устарел", self.messages(101))
        self.assertIsNone(self.store.db.execute("SELECT 1 FROM event_requests").fetchone())

        self.send(101, "/move 1 ? 18:00")
        self.assertIn("На какой день перенести", self.messages(101))
        self.send(101, "/cancel")
        self.assertIn("Перенос отменён", self.messages(101))
        self.assertIsNone(self.store.db.execute("SELECT 1 FROM event_move_drafts").fetchone())

        self.send(101, "/move 1 завтра")
        self.send(101, "Покажи задачи")
        self.assertIsNone(self.store.db.execute("SELECT 1 FROM event_move_drafts").fetchone())
        self.assertEqual(self.store.db.execute("SELECT clock FROM planner_events").fetchone()[0], "16:00")
        self.bot.model.complete.assert_not_called()

    @patch("bot.planner.weather_text", return_value="Якутск · −20 °C · шапка")
    def test_morning_occurrences_alarm_and_notifications(self, weather):
        self.send(101,"/morning 07:00")
        self.send(100,"/repeat ежедневно 07:00 2026-12-04 Собрать форму")
        self.send(100,"/event школа 2026-12-04 07:30 Футбол")
        self.send(101,"/alarm 07:00 Подъём")
        self.bot.planner.tick()
        self.bot.planner.tick()
        text = self.messages(101)
        for phrase in ("Доброе утро","⏰ Подъём","Пора выполнить","В 07:30", "шапка"):
            self.assertEqual(text.count(phrase),1,phrase)
        self.send(101,"/done Собрать форму")
        self.send(100,"/confirm 1 Отлично")
        self.send(100,"/reports")
        self.assertIn("Отлично",self.messages(100))
        self.now += timedelta(days=1)
        self.bot.planner.tick()
        self.assertEqual(self.store.db.execute("SELECT count(*) FROM occurrences").fetchone()[0],2)
        self.send(100,"/series пропуск 1 2026-12-06")
        self.now += timedelta(days=1)
        self.bot.planner.tick()
        self.assertEqual(self.store.db.execute("SELECT count(*) FROM family_tasks").fetchone()[0],2)
        self.send(100,"/series стоп 1")

    def test_alarm_uses_short_default_and_keeps_custom_title(self):
        self.now -= timedelta(minutes=1)
        self.bot.model.complete.return_value = {"tool": "alarm", "argument": "07:00 Поставь будильник на 7:00"}
        self.send(101, "Поставь будильник на 7:00")
        self.send(101, "/alarm 07:01 Зарядка")
        with self.store.db:
            self.store.db.execute(
                "INSERT INTO planner_alarm(recipient,due,title) VALUES (?,?,?)",
                (100, "2026-12-04T07:00+09:00", "Заведи мне будильник на 07:00!"),
            )
        self.now += timedelta(minutes=1)
        self.bot.planner.tick()
        self.assertIn("⏰ Подъём", self.messages(101))
        self.assertIn("⏰ Подъём", self.messages(100))
        self.assertNotIn("⏰ Поставь", self.messages(101))
        self.assertNotIn("⏰ Зарядка", self.messages(101))
        self.now += timedelta(minutes=1)
        self.bot.planner.tick()
        self.assertIn("⏰ Зарядка", self.messages(101))

    def test_parent_can_set_alarm_only_for_a_linked_child(self):
        self.now -= timedelta(minutes=1)
        self.bot.model.complete.return_value = {"tool": "child_alarm", "argument": "07:00"}
        self.send(100, "Поставь ребёнку будильник на 7:00")
        self.send(100, "/child_alarm #201 07:00 Чужой будильник")
        self.send(101, "/child_alarm 07:00 Личный запрет")
        self.assertIn("Родитель поставил тебе будильник «Подъём»", self.messages(101))
        self.assertIn("не связан с вашим аккаунтом", self.messages(100))
        self.assertIn("Для себя используй /alarm", self.messages(101))
        alarms = self.store.db.execute("SELECT recipient,title FROM planner_alarm").fetchall()
        self.assertEqual([tuple(row) for row in alarms], [(101, "Подъём")])

        self.bot.planner.tick()
        self.assertNotIn("⏰ Подъём", self.messages(101))
        self.now += timedelta(minutes=1)
        self.bot.planner.tick()
        self.bot.planner.tick()
        self.assertEqual(self.messages(101).count("⏰ Подъём"), 1)
        self.assertNotIn("⏰", self.messages(100))
        self.assertFalse(self.messages(201))

    def test_parent_selects_child_if_more_than_one_is_linked(self):
        with self.store.db:
            self.store.link_child(102, "Второй ребёнок", self.store.invite(100), 6)
        self.send(100, "/child_alarm 07:30 Школа")
        self.assertIn("Например /child_alarm #101", self.messages(100))
        self.assertIsNone(self.store.db.execute("SELECT 1 FROM planner_alarm").fetchone())

        self.send(100, "/child_alarm #102 2026-12-05 07:30 Школа")
        alarm = self.store.db.execute("SELECT recipient,due,title FROM planner_alarm").fetchone()
        self.assertEqual(tuple(alarm), (102, "2026-12-05T07:30+09:00", "Школа"))
        self.assertIn("Родитель поставил тебе будильник «Школа»", self.messages(102))
        self.assertNotIn("Школа", self.messages(101))

    @patch("bot.planner.weather_text", return_value="Якутск · прогноз")
    def test_morning_subscriptions_are_daily_and_per_chat(self, weather):
        self.send(101, "/morning 07:00")
        self.send(100, "/morning 07:30")
        self.bot.planner.tick()
        self.bot.planner.tick()
        self.assertEqual(self.messages(101).count("Доброе утро"), 1)
        self.assertNotIn("Доброе утро", self.messages(100))

        self.now += timedelta(minutes=30)
        self.bot.planner.tick()
        self.assertEqual(self.messages(100).count("Доброе утро"), 1)
        self.send(101, "/morning off")
        self.now += timedelta(days=1)
        self.bot.planner.tick()
        self.assertEqual(self.messages(101).count("Доброе утро"), 1)
        self.assertEqual(self.messages(100).count("Доброе утро"), 2)

    def test_name_is_remembered_for_the_sender_without_the_router(self):
        self.bot.model.complete.return_value = {"tool": "get_shopping_list", "argument": ""}
        self.send(101, "Меня зовут Вася")
        self.send(101, "Как меня зовут?")
        self.send(201, "Как меня зовут?")
        self.assertIn("Тебя зовут Вася.", self.messages(101))
        self.assertNotIn("Вася", self.messages(201))
        self.assertEqual(self.store.profile(101)["first_name"], "Ребёнок")
        self.bot.model.complete.assert_not_called()

    def test_extraneous_shopping_tool_answers_with_recent_dialogue(self):
        self.bot.model.complete.side_effect = [
            {"tool": "chat", "argument": "Ответ от диспетчера."},
            {"tool": "get_shopping_list", "argument": ""},
        ]
        self.bot.chat_model = Mock()
        self.bot.chat_model.complete_messages.side_effect = [
            {"answer": "Поговорим о космосе."}, {"answer": "Мы говорили о космосе."},
        ]
        self.send(101, "Поговорим о космосе")
        self.send(101, "О чём мы только что говорили?")
        history = self.bot.model.complete.call_args.args[1]["recent_dialogue"]
        self.assertEqual(history[-1]["content"], "Поговорим о космосе.")
        self.bot.model.complete_messages.assert_not_called()
        prompt, messages = self.bot.chat_model.complete_messages.call_args.args
        self.assertIn("5 класс", prompt)
        self.assertEqual(messages, [*history, {"role": "user", "content": "О чём мы только что говорили?"}])
        self.assertNotIn("Ответ от диспетчера.", self.messages(101))
        self.assertIn("Мы говорили о космосе.", self.messages(101))
        self.assertNotIn("Список покупок", self.messages(101))

    def test_shopping_roles_model_quota_and_clarification(self):
        self.bot.model.complete.side_effect = [
            {"tool":"ask","argument":"Какой продукт?"},{"tool":"add_to_shopping_list","argument":"молоко"},
            ApiError("GigaChat",429)]
        self.send(101,"Добавь покупку")
        self.send(101,"Молоко")
        self.assertIn("Добавь покупку", self.bot.model.complete.call_args.args[1]["request"])
        self.send(201,"/shopping куплено 1")
        self.send(101,"/shopping куплено 1")
        self.assertIn("Куплено · молоко",self.messages(100))
        self.send(100,"Что купить?")
        self.assertIn("ограничивает запросы",self.messages(100))
        self.send(100,"/shopping удалить 1")
        self.assertFalse(self.store.db.execute("SELECT 1 FROM groceries").fetchone())

    @patch("weather_service.request")
    def test_weather_outage_and_invalid_payload(self, request):
        request.return_value = {"current": None}
        with self.assertRaises(ApiError):
            cached("Якутск", 123)
        self.assertTrue(request.call_args.args[0].startswith("https://api.open-meteo.com/"))
        self.send(101, "/weather завтра")
        self.assertIn("недоступен", self.messages(101))

    @patch("bot.clients.request")
    def test_contest_json_with_extra_closing_delimiter(self, request):
        from bot.clients import CONTEST_GIGACHAT_MODEL, GigaChat
        model = GigaChat("test", CONTEST_GIGACHAT_MODEL)
        def content(text):
            request.return_value = {"choices": [{"message": {"content": text}}]}
        content('{"correct":true,"feedback":"Верно"}]')
        self.assertTrue(model.complete("prompt", {})["correct"])
        self.assertEqual(request.call_args.kwargs["payload"]["response_format"], {"type": "json_object"})
        content('{"correct":true} {"tool":"remove_event"}')
        with self.assertRaises(ApiError):
            model.complete("prompt", {})

    @patch("bot.clients.request")
    def test_contest_retries_gateway_error_but_respects_quota(self, request):
        from bot.clients import GigaChat
        model = GigaChat("test", "example-model")
        request.side_effect = [
            ApiError("GigaChat", 502),
            {"choices": [{"message": {"content": '{"answer":"Готово"}'}}]},
        ]
        self.assertEqual(model.complete("prompt", {}), {"answer": "Готово"})
        self.assertEqual(request.call_count, 2)
        self.assertLessEqual(request.call_args.kwargs["timeout"], 40)
        request.reset_mock()
        request.side_effect = ApiError("GigaChat", 429)
        with self.assertRaises(ApiError):
            model.complete("prompt", {})
        request.assert_called_once()

    @patch("bot.clients.request")
    def test_chat_uses_reserve_for_timeout_or_invalid_answer_but_not_quota(self, request):
        from bot.clients import CONTEST_CHAT_MODEL, CONTEST_GIGACHAT_MODEL, configured_chat_client
        from bot.dialogue import answer_chat

        model = configured_chat_client("test")
        context = [{"role": "user", "content": "Почему идёт дождь?"}]
        good = {"choices": [{"message": {"content": '{"answer":"Из облаков выпадают капли."}'}}]}
        bad = {"choices": [{"message": {"content": '{"answer":""}'}}]}
        for failure in (ApiError("GigaChat", reason="timeout"), bad):
            with self.subTest(failure=failure):
                request.reset_mock()
                request.side_effect = [failure, good]
                self.assertEqual(answer_chat(model, context), "Из облаков выпадают капли.")
                calls = request.call_args_list
                self.assertEqual([call.kwargs["payload"]["model"] for call in calls],
                                 [CONTEST_CHAT_MODEL, CONTEST_GIGACHAT_MODEL])
                self.assertLessEqual(sum(call.kwargs["timeout"] for call in calls), 28)
        for code in (401, 403, 429):
            request.reset_mock()
            request.side_effect = ApiError("GigaChat", code)
            with self.assertRaises(ApiError):
                answer_chat(model, context)
            request.assert_called_once()

    def test_new_task_notifications_reach_only_the_assigned_child(self):
        self.send(100, "/give_task Собрать портфель")
        self.send(100, "/deadline 2026-12-04 17:00 Заполнить анкету")
        self.send(100, "/repeat ежедневно 18:00 2026-12-07 Читать")
        self.send(100, "/repeat ср,пн 19:30 2026-12-07 Полить цветы")
        self.send(101, "/repeat пн 20:00 2026-12-07 Чужая серия")
        self.bot.planner.tick()
        self.bot.flush()

        deliveries = [(call.args[0], call.args[1]) for call in self.bot.telegram.send.call_args_list]
        child_messages = [message for chat_id, message in deliveries if chat_id == 101]
        notices = [message for message in child_messages if "от родителя" in message]
        self.assertEqual(len(notices), 4)
        self.assertIn("Новое поручение от родителя №1 — Собрать портфель", notices[0])
        self.assertIn("/done 1", notices[0])
        self.assertIn("Срок — 04.12.2026 в 17:00 по Якутску.", notices[1])
        self.assertIn("Новое ежедневное поручение от родителя — Читать", notices[2])
        self.assertIn("Каждый день в 18:00", notices[2])
        self.assertIn("Новое еженедельное поручение от родителя — Полить цветы", notices[3])
        self.assertIn("По понедельникам, средам в 19:30", notices[3])
        self.assertNotIn("Пора выполнить", "\n".join(child_messages))
        self.assertFalse(any(chat_id == 201 for chat_id, _ in deliveries))
        self.assertEqual(self.store.db.execute("SELECT count(*) FROM task_series").fetchone()[0], 2)

    def test_completion_today_and_optional_parent_comment(self):
        self.send(100, "/assign Сделать домашку по русскому")
        self.send(101, "Домашка по русскому готова")
        self.send(101, "/tasks")
        self.assertIn("Сделать домашку по русскому · выполнено", self.messages(101))
        self.assertIsNone(self.store.db.execute("SELECT reviewed_at FROM family_tasks WHERE id=1").fetchone()[0])
        self.assertIn("отметил выполнение поручения №1", self.messages(100))
        self.send(200, "/comment_task 1 Чужой комментарий")
        self.send(100, "/comment_task 1 Спасибо!")
        self.send(100, "/comment_task 1 Спасибо!")
        self.assertEqual(self.messages(101).count("Комментарий: Спасибо!"), 1)
        self.assertNotIn("Чужой комментарий", self.messages(101))

        self.send(100, "/repeat ежедневно 18:00 2026-12-04 Полить цветы")
        self.now += timedelta(days=1)
        self.send(101, "/done 2")
        self.assertIn("Какое поручение выполнено?\n/done 3 · Полить цветы", self.messages(101))
        self.send(101, "Сделал: полить цветы")
        statuses = self.store.db.execute("SELECT status FROM family_tasks WHERE id IN (2,3) ORDER BY id")
        self.assertEqual([row[0] for row in statuses], ["open", "submitted"])
        self.bot.model.complete.assert_not_called()

    def test_family_notification_log_tracks_delivery_and_isolation(self):
        self.send(100, "/assign Выучить стих")
        self.send(101, "Сделал: выучить стих")
        self.send(100, "/reports notifications")
        self.assertIn("в очереди", self.messages(100))
        self.bot.flush()
        self.send(100, "/comment_task 1 Отлично!")
        self.bot.telegram.send.side_effect = ApiError("Telegram", 403)
        self.bot.flush()

        notices = self.store.family_notices(100, 10, 0)
        self.assertEqual(len(notices), 2)
        self.assertIsNotNone(notices[0]["failed_at"])
        self.assertIsNotNone(notices[1]["sent_at"])
        self.send(100, "/reports notifications")
        self.assertIn("Родителю · отправлено", self.messages(100))
        self.assertIn("Ребёнку · не доставлено", self.messages(100))
        self.send(200, "/reports notifications")
        self.assertIn("На этой странице уведомлений нет.", self.messages(200))
        self.assertNotIn("Выучить стих", self.messages(200))

    def test_deadline_and_privacy(self):
        self.send(101,"/deadline 2026-12-05 08:00 Чужое поручение")
        self.send(100,"/deadline 2026-12-04 07:30 Тетрадь")
        self.now += timedelta(minutes=30)
        self.bot.planner.tick()
        self.assertIn("Пора выполнить «Тетрадь»",self.messages(101))
        self.send(101,"Какая погода на улице Ленина 4?")
        self.bot.model.complete.assert_not_called()

