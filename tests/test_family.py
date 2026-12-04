import json
import unittest
from datetime import datetime, timedelta
from unittest.mock import Mock, patch

from bot.__main__ import Bot
from bot.diary import SCHOOL_TZ
from bot.family_store import FamilyStore
from bot.store import Store
from bot.tutor import (
    ATTEMPT_PROMPT, EXPLANATION_PROMPT, FEEDBACK_PROMPT, HINT_PROMPT, QUESTIONS_PROMPT,
    RECOMMENDATION_PROMPT, SCHOOL_CHECK_PROMPT, TOPIC_PROMPT,
)


class Model:
    def __init__(self):
        self.requests = []

    def complete(self, prompt, context):
        self.requests.append((prompt, context))
        if prompt == FEEDBACK_PROMPT:
            return {
                "items": [{"correct": item["answer"] == item["expected"], "feedback": "Проверь правило."}
                          for item in context["entries"]],
                "recommendation": "Попробуй повторить тему на другом примере.",
            }
        if prompt == ATTEMPT_PROMPT:
            return {"correct": context["answer"] == context["expected"], "feedback": "Проверь правило.",
                    "retry": {"question": "Похожий пример", "expected": "да"}}
        if prompt == HINT_PROMPT:
            return {"hint": "Вспомни правило."}
        if prompt == RECOMMENDATION_PROMPT:
            return {"recommendation": "Попробуй повторить тему на другом примере."}
        if prompt == TOPIC_PROMPT:
            return {"action": "explain_homework_topic", "topic": context["query"], "subject": "Математика"}
        if prompt == EXPLANATION_PROMPT:
            return {"explanation": "Рассмотрим похожую задачу."}
        if prompt in (SCHOOL_CHECK_PROMPT, QUESTIONS_PROMPT):
            return {"questions": [{"question": f"Проверочный вопрос {n}", "expected": "да"}
                                  for n in range(1, context.get("count", 3) + 1)]}
        raise AssertionError("Неизвестный промпт в учебном тесте.")


class FamilyFlowTests(unittest.TestCase):
    def setUp(self):
        self.store = Store(":memory:")
        self.addCleanup(self.store.db.close)
        self.model = Model()
        self.bot = Bot(Mock(), self.model, self.store)
        self.now = datetime(2026, 12, 4, 16, tzinfo=SCHOOL_TZ)
        self.bot.family.now = lambda: self.now
        self.update_id = 1
        with self.store.db:
            for parent, child in ((100, 101), (200, 201)):
                self.store.create_parent(parent, "Родитель")
                self.store.link_child(child, "Саша", self.store.invite(parent), 5)

    def send(self, chat_id, text):
        self.bot.process_update({"update_id": self.update_id, "message": {
            "chat": {"id": chat_id, "type": "private"}, "from": {"id": chat_id}, "text": text,
        }})
        self.update_id += 1

    def messages(self, chat_id):
        return "\n".join(row[0] for row in self.store.db.execute(
            "SELECT text FROM outbox WHERE chat_id=? ORDER BY id", (chat_id,)
        ))

    def tap(self, chat_id, data, *, message_chat=None):
        self.bot.process_update({"update_id": self.update_id, "callback_query": {
            "id": str(self.update_id), "from": {"id": chat_id}, "data": data,
            "message": {"chat": {"id": message_chat or chat_id, "type": "private"}, "message_id": 42},
        }})
        self.bot.telegram.answer_callback.assert_called_with(str(self.update_id))
        self.update_id += 1
        return self.bot.telegram.edit_message.call_args

    def last_scale(self, chat_id):
        row = self.store.db.execute(
            "SELECT text, reply_markup FROM outbox WHERE chat_id=? AND reply_markup IS NOT NULL ORDER BY id DESC LIMIT 1",
            (chat_id,),
        ).fetchone()
        return row["text"], json.loads(row["reply_markup"])

    def answer(self, *answers):
        for answer in answers:
            self.send(101, answer)

    def test_day_plan_parent_can_choose_time_or_switch_to_ai(self):
        self.send(101, "Разгрузи день")
        self.assertIn("Демодневник", self.messages(100))
        self.assertIn("Математика", self.messages(100))
        self.assertIn("/with_child 18:30", self.messages(100))
        self.send(100, "/with_child 18:30")
        self.assertIn("18:30–18:55", self.messages(101))
        self.send(100, "/ai_help")
        self.assertIn("/help_today", self.messages(101))
        self.send(101, "/help_today 1")
        self.assertEqual(self.store.lesson(101)["school_topic"], "Диаграммы и повторение")
        self.assertNotIn("assignmentName", str(self.model.requests))

    def test_daily_plan_is_opt_in_and_once_per_day(self):
        self.send(100, "/daily 16:00")
        self.bot.family.tick()
        self.bot.family.tick()
        self.assertEqual(self.messages(100).count("Разгрузи день"), 1)
        self.send(100, "/daily off")
        self.now += timedelta(days=1)
        self.bot.family.tick()
        self.assertEqual(self.messages(100).count("Разгрузи день"), 1)
        self.assertNotIn("Разгрузи день", self.messages(200))

    def test_requesting_another_date_updates_the_parent_decision(self):
        self.send(100, "/day 2025-05-23")
        self.send(100, "/ai_help")
        self.send(100, "/day 2025-05-22")
        plan = self.store.family.plan(101, self.now.date().isoformat())
        self.assertEqual((plan["study_day"], plan["mode"]), ("2025-05-22", "pending"))

    def test_scheduled_check_reminds_both_and_reports_weak_topic(self):
        self.send(100, "/test_plan 2026-12-04 18:00 | Десятичные дроби")
        self.send(101, "/take_test 1")
        self.assertIsNone(self.store.lesson(101))
        self.send(201, "/take_test 1")
        self.assertIsNone(self.store.lesson(201))
        self.now += timedelta(hours=2)
        self.bot.family.tick()
        self.bot.family.tick()
        self.assertEqual(self.messages(100).count("Напоминание о совместной проверке"), 1)
        self.send(101, "/take_test 1")
        self.assertEqual(self.model.requests[0], (SCHOOL_CHECK_PROMPT, {"topic": "Десятичные дроби", "grade": 5}))
        self.answer("да", "нет", "нет")
        self.assertEqual(self.store.family.check(101, 1)["status"], "completed")
        self.send(100, "/goal_suggest")
        self.assertIn("По последним проверкам полезно повторить — Десятичные дроби", self.messages(100))

    def test_family_task_notifies_linked_parent_only(self):
        self.send(100, "/give_task Собрать портфель")
        self.send(201, "/done 1")
        self.send(101, "/done 1")
        self.send(101, "/done 1")
        self.assertEqual(self.messages(100).count("отметил выполнение поручения"), 1)
        self.assertNotIn("портфель", self.messages(200))
        self.send(200, "/confirm_task 1")
        self.assertEqual(self.store.family.tasks(101), [])
        row = self.store.db.execute("SELECT status,reviewed_at FROM family_tasks WHERE id=1").fetchone()
        self.assertEqual(tuple(row), ("submitted", None))
        self.send(100, "/confirm_task 1")
        self.assertEqual(self.store.family.tasks(101), [])

    def test_task_aliases_share_records_and_preserve_parent_comment(self):
        self.send(100, "/assign Собери спортивную форму")
        self.send(101, "/done 1")
        self.send(200, "/confirm 1 Не моё поручение")
        self.assertNotIn("Не моё поручение", self.messages(101))
        self.send(100, "/confirm_task 1 Спасибо за помощь!")
        self.send(101, "Задачи на сегодня")
        row = self.store.family.tasks(101, self.now.date().isoformat())[0]
        self.assertEqual((row["status"], row["comment"]), ("confirmed", "Спасибо за помощь!"))
        self.assertIn("Комментарий: Спасибо за помощь!", self.messages(101))
        self.assertIn("Собери спортивную форму · выполнено", self.messages(101))

    def test_training_retries_mistakes_and_keeps_independence_separate(self):
        self.send(101, "/homework Десятичные дроби")
        self.send(101, "/hint")
        self.assertIn("Подсказка 1/3", self.messages(101))
        self.answer("нет", "да", "да", "да")
        row = self.store.reports(100)[0]
        report = json.loads(self.store.report(100, row["id"])["content"])
        self.assertEqual((report["first_score"], report["score"]), (2, 3))
        self.assertEqual(report["metrics"], {"independence": 75, "hints": 2, "follow_ups": 1})
        self.assertIn("Похожий пример", self.messages(101))
        self.assertIn("Исправлено", self.messages(100))
        self.assertIsNone(self.store.lesson(101))

    def test_calendar_commands_and_confirmed_break_notifications(self):
        self.bot.school.today = lambda: self.now.date()
        period = {"title": "Каникулы", "start": "2026-12-04", "end": "2026-12-06", "confirmed": True,
                  "sourceLabel": "Школа", "source": "https://school.example.test/calendar"}
        with patch("bot.school.calendar_for_grade", return_value={"vacations": [period], "holidays": []}):
            self.send(100, "/calendar")
            self.bot.school.tick()
            self.bot.school.tick()
        self.assertIn("Учебный календарь · 5 класс", self.messages(100))
        self.assertEqual(self.messages(101).count("Хороших каникул"), 1)
        with patch("bot.school.act_status", return_value={"status": "confirmed", "message": "Подтверждена",
                                                         "source": period["source"]}) as act_status:
            self.send(101, "/akt завтра")
        act_status.assert_called_once_with(5, self.now.date() + timedelta(days=1))
        self.assertIn("Подтверждена", self.messages(101))

    def test_reward_threshold_counts_distinct_topics_and_parent_grants_prize(self):
        self.send(100, "/goal Настольная игра | Десятичные дроби; Имя существительное")
        self.send(101, "/practice 1")
        self.answer("да", "нет", "нет")
        self.send(101, "/progress")
        self.assertIn("0 из 2 тем", self.last_scale(101)[0])
        for _ in range(2):
            self.send(101, "/practice 1")
            self.answer("да", "да", "нет")
        self.assertIn("1 из 2 тем", self.last_scale(101)[0])
        self.send(100, "/rewarded")
        self.assertEqual(self.store.family.goal(101)["status"], "active")
        self.send(101, "/practice 2")
        self.answer("да", "да", "да")
        self.assertEqual(self.store.family.goal(101)["status"], "ready")
        self.assertEqual(self.messages(100).count("освоил все темы цели"), 1)
        self.send(100, "/rewarded")
        self.assertEqual(self.store.family.goal(101, history=True)["status"], "granted")
        self.assertIn("Родитель подтвердил вручение", self.messages(101))

    def test_course_goal_expands_two_subjects_for_the_selected_grade(self):
        self.send(100, "/goal Книга | курс по математике и русскому за 5 класс")
        goal = self.store.family.goal(101)
        topics = self.store.family.goal_topics(goal["id"])
        self.assertEqual(len(topics), 16)
        self.assertIn("Глагол", {row["topic"] for row in topics})
        self.assertIn("Десятичные дроби", {row["topic"] for row in topics})

    def test_course_topic_without_a_school_record_waits_for_the_parent(self):
        with patch.object(self.bot.diary, "school_topics", return_value=[]):
            self.send(100, "/goal Книга | математика")
        self.send(101, "/practice 1")
        self.assertIsNone(self.store.lesson(101))
        self.assertIn("ждёт урока", self.messages(101))
        self.send(100, "/topic_ready 1")
        self.send(101, "/practice 1")
        self.assertEqual(self.store.lesson(101)["school_topic"], "Натуральные числа и вычисления")

    def test_parent_builds_gift_list_one_item_at_a_time(self):
        self.send(100, "/gifts")

        def button(label):
            _, markup = self.last_scale(100)
            return next(item["callback_data"] for row in markup["inline_keyboard"] for item in row
                        if item["text"] == label)

        add = button("Добавить подарок")
        self.tap(200, add)
        self.assertIsNone(self.store.family.gift_entry(200, int(self.now.timestamp())))
        self.tap(100, add)
        self.send(100, "Книга")
        self.assertIn("1. Книга", self.messages(100))
        self.assertNotIn("Книга", self.messages(101))
        self.tap(100, add)
        self.assertIn("Список уже изменился", self.messages(100))
        self.tap(100, button("Добавить подарок"))
        self.send(100, "книга")
        self.assertIn("Этот подарок уже в списке", self.messages(100))
        self.send(100, "Настольная игра")
        self.assertIsNone(self.store.family.pending_gifts(101))

        undo = button("Убрать последний")
        card = self.tap(100, undo)
        self.assertNotIn("Настольная игра", card.args[2])
        self.send(100, "/gifts Поход в кино")
        publish = button("Отправить ребёнку")
        self.tap(100, publish)
        self.assertEqual(json.loads(self.store.family.pending_gifts(101)["choices"]), ["Книга", "Поход в кино"])
        self.assertIn("2. Поход в кино", self.messages(101))
        self.tap(100, publish)
        self.assertEqual(self.messages(101).count("Родитель предложил подарки"), 1)

    def test_parent_proposes_and_only_linked_child_chooses_for_next_goal(self):
        self.send(101, "/gifts Книга; Настольная игра")
        self.assertIn("Варианты предлагает родитель", self.messages(101))
        self.assertIsNone(self.store.family.pending_gifts(101))
        self.send(100, "/gifts Книга; Настольная игра; Поход в кино")
        _, markup = self.last_scale(101)
        first, second, *_ = [row[0]["callback_data"] for row in markup["inline_keyboard"]]
        self.tap(100, second)
        self.tap(201, second)
        self.send(101, "/gifts_cancel")
        self.assertIsNotNone(self.store.family.pending_gifts(101))
        self.tap(101, second)
        self.tap(101, first)
        self.assertEqual(self.store.family.agreed_gift(101)["selected"], "Настольная игра")
        self.assertIn("Ребёнок выбрал подарок — Настольная игра", self.messages(100))
        self.send(100, "/goal | Десятичные дроби")
        self.assertEqual(self.store.family.goal(101)["prize"], "Настольная игра")
        self.assertIsNone(self.store.family.agreed_gift(101))

    def test_saved_child_proposals_close_but_agreed_prizes_survive(self):
        choices = json.dumps(["Книга", "Пазл"], ensure_ascii=False)
        with self.store.db:
            self.store.db.executemany(
                "INSERT INTO gift_offers(child_id,author,choices,selected) VALUES (101,101,?,?)",
                [(choices, "Книга"), (choices, None)],
            )
        self.store.family = FamilyStore(self.store.db)
        self.assertIsNone(self.store.family.pending_gifts(101))
        self.assertEqual(self.store.family.agreed_gift(101)["selected"], "Книга")
        self.send(100, "/gifts Ролики; Поход в кино")
        self.assertEqual(self.store.family.pending_gifts(101)["author"], 100)

    def test_child_chooses_from_parent_list_without_resetting_goal(self):
        self.send(100, "/goal Книга | Десятичные дроби")
        goal = self.store.family.goal(101)
        self.send(100, "/gifts Ролики; Поход в кино")
        self.send(101, "/gifts Другой подарок; Рюкзак")
        self.assertIn("Варианты предлагает родитель", self.messages(101))
        self.send(100, "/gift_choose 2")
        self.assertEqual(self.store.family.goal(101)["prize"], "Книга")
        self.send(101, "/gift_choose 2")
        after = self.store.family.goal(101)
        self.assertEqual((after["id"], after["status"], after["prize"]),
                         (goal["id"], goal["status"], "Поход в кино"))
        self.assertIn("Ребёнок выбрал подарок — Поход в кино", self.messages(100))

        self.send(100, "/gifts Самокат; Рюкзак")
        old_offer_id = self.store.family.pending_gifts(101)["id"]
        self.send(100, "/goal_cancel")
        self.send(100, "/goal Новый приз | Десятичные дроби")
        self.tap(101, f"gift:{old_offer_id}:1")
        self.assertEqual(self.store.family.goal(101)["prize"], "Новый приз")

    def test_reward_buttons_from_school_lesson_to_granted_prize(self):
        with patch.object(self.bot.family, "goal_scope", return_value=[("Десятичные дроби", 0)]):
            self.send(100, "/goal Книга | Десятичные дроби")
        goal_id = self.store.family.goal(101)["id"]
        _, markup = self.last_scale(101)
        topic = markup["inline_keyboard"][0][0]["callback_data"]
        self.bot.flush()
        self.assertTrue(any(
            call.args[0] == 101 and call.kwargs.get("reply_markup") == markup
            for call in self.bot.telegram.send.call_args_list
        ))
        child_card = self.tap(101, topic).args
        self.assertIn("Ждёт урока", child_card[2])
        self.assertNotIn("Начать проверку", str(child_card[3]))
        self.tap(101, f"reward:open:{goal_id}:1")
        self.tap(101, f"reward:start:{goal_id}:1")
        self.assertIsNone(self.store.lesson(101))
        parent_card = self.tap(100, topic).args[3]["inline_keyboard"]
        self.tap(100, parent_card[0][0]["callback_data"])
        self.assertIn("Десятичные дроби» открыта", self.last_scale(101)[0])
        start = self.tap(101, topic).args[3]["inline_keyboard"][0][0]["callback_data"]
        self.tap(101, start)
        self.assertEqual(self.store.lesson(101)["reward_goal_id"], goal_id)
        self.answer("да", "да", "нет")
        self.assertIn("🟩", self.last_scale(101)[0])
        self.tap(101, f"reward:grant:{goal_id}:0")
        self.assertEqual(self.store.family.goal(101)["status"], "ready")
        prize = self.last_scale(100)[1]["inline_keyboard"][-1][0]["callback_data"]
        confirm = self.tap(100, prize).args[3]["inline_keyboard"][0][0]["callback_data"]
        self.assertEqual(self.store.family.goal(101)["status"], "ready")
        self.assertIn("Приз вручён", self.tap(100, confirm).args[2])
        self.tap(100, confirm)
        self.assertEqual(self.messages(101).count("Родитель подтвердил вручение"), 1)

    def test_reward_button_pagination_and_private_family_scope(self):
        self.send(100, "/goal Книга | курс по математике и русскому за 5 класс")
        goal_id = self.store.family.goal(101)["id"]
        action = f"reward:page:{goal_id}:3"
        self.assertIsNone(self.tap(201, action))
        self.assertIsNone(self.tap(101, action, message_chat=201))
        _, _, text, markup = self.tap(101, action).args
        self.assertIn("Страница 4 из 4", text)
        topic = markup["inline_keyboard"][0][0]["callback_data"]
        detail = self.tap(101, topic).args[3]["inline_keyboard"]
        self.assertEqual(detail[-1][0]["callback_data"], action)

    def test_old_reward_quiz_cannot_fill_replacement_goal(self):
        self.send(100, "/goal Книга | Десятичные дроби")
        goal_id = self.store.family.goal(101)["id"]
        self.tap(101, f"reward:start:{goal_id}:1")
        self.send(100, "/goal_cancel")
        self.send(100, "/goal Поход в кино | Десятичные дроби")
        self.answer("да", "да", "да")
        self.tap(101, f"reward:start:{goal_id}:1")
        self.assertIsNone(self.store.lesson(101))
        self.assertEqual(self.store.family.goal(101)["status"], "active")
        self.assertIn("0 из 1 темы", self.last_scale(101)[0])
