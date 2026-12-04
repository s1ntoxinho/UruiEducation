import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

from bot.__main__ import Bot
from bot.clients import ApiError
from bot.intent import PROMPT as INTENT_PROMPT
from bot.store import SCHEMA, Store
from bot.tutor import ATTEMPT_PROMPT, EXPLANATION_PROMPT, QUESTIONS_PROMPT, RECOMMENDATION_PROMPT, TOPIC_PROMPT


class HomeworkModel:
    def __init__(self):
        self.requests = []
        self.repeat_questions = False
        self.fail_recommendation = False

    @staticmethod
    def topic(query):
        return "Задачи на переливания" if "перелив" in query.casefold() else "Сложение дробей"

    def complete(self, prompt, context):
        self.requests.append((prompt, context))
        if prompt == INTENT_PROMPT:
            return {"tool": "homework", "argument": self.topic(context["request"])}
        if prompt == TOPIC_PROMPT:
            return {"action": "explain_homework_topic", "topic": self.topic(context["query"]), "subject": "Математика"}
        if prompt == EXPLANATION_PROMPT:
            return {"explanation": "Начни с правила. В похожем примере попробуй сделать следующий шаг."}
        if prompt == QUESTIONS_PROMPT:
            return {"questions": [
                {"question": f"Контрольный вопрос {n if not self.repeat_questions else 1}?", "expected": f"верно-{n}"}
                for n in range(1, context["count"] + 1)
            ]}
        if prompt == ATTEMPT_PROMPT:
            if context["answer"] == context["expected"]:
                return {"correct": True, "feedback": "Верно, правило применено."}
            return {"correct": False, "feedback": "Проверь, одинаковый ли размер долей.",
                    "retry": {"question": "Примени правило к другому примеру.", "expected": "поправка"}}
        if prompt == RECOMMENDATION_PROMPT:
            if self.fail_recommendation:
                raise ApiError("GigaChat", 429)
            return {"recommendation": "Повтори правило на ещё одном примере."}
        raise AssertionError("Неизвестный запрос к модели")


class HomeworkTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "bot.sqlite3"
        self.model = HomeworkModel()
        self.telegram = Mock()
        self.open_store()
        with self.store.db:
            for parent, grade in ((100, 5), (200, 7)):
                self.store.create_parent(parent, "Родитель")
                self.store.link_child(parent + 1, "Саша", self.store.invite(parent), grade)

    def open_store(self):
        self.store = Store(self.path)
        self.addCleanup(self.store.db.close)
        self.bot = Bot(self.telegram, self.model, self.store)

    def send(self, sender, message, *, chat_type="private"):
        update = {"update_id": self.store.offset(), "message": {
            "chat": {"id": sender, "type": chat_type}, "from": {"id": sender}, "text": message,
        }}
        self.bot.process_update(update)
        return update

    def messages(self, chat):
        return "\n".join(row["text"] for row in self.store.db.execute(
            "SELECT text FROM outbox WHERE chat_id = ? ORDER BY id", (chat,)
        ))

    def test_natural_fractions_request_reports_errors_and_answers_to_the_linked_parent(self):
        self.send(101, "Объясни дроби")
        lesson = self.store.lesson(101)
        self.assertEqual((lesson["topic"], lesson["subject"], lesson["grade"]), ("Сложение дробей", "Математика", 5))
        self.assertIn("Начни с правила", self.messages(101))
        self.assertIn("Вопрос 1/3", self.messages(101))
        self.assertNotIn("верно-1", self.messages(101))
        self.send(101, "верно-1")
        self.send(101, "ошибка-2")
        self.assertIn("Похожее задание", self.messages(101))
        self.send(101, "поправка")
        last_update = self.send(101, "верно-3")
        self.bot.process_update(last_update)
        self.assertIsNone(self.store.lesson(101))
        session = self.store.homework_session(lesson["session_id"])
        self.assertEqual(session["status"], "completed")
        self.assertGreaterEqual(session["ended_at"], session["started_at"])
        self.assertIsNotNone(session["report_queued_at"])
        self.assertEqual(json.loads(session["content"])["answers"], ["верно-1", "ошибка-2", "верно-3"])
        report = self.store.report(100, session["report_id"])
        details = json.loads(report["content"])
        self.assertEqual((details["score"], details["first_score"], details["session_id"]), (3, 2, lesson["session_id"]))
        self.assertEqual(self.messages(100).count("Проверка завершена."), 1)
        parent_report = self.messages(100)
        for value in ("Сложение дробей", "Математика · 5 класс", "С первой попытки: 2/3", "ошибка-2", "поправка", "UTC+0900", "Повтори правило"):
            self.assertIn(value, parent_report)
        self.assertIsNone(self.store.report(200, session["report_id"]))
        self.assertFalse(self.bot.send_homework_report_to_parent(lesson["session_id"]))
        self.bot.flush()
        self.assertTrue(any(call.args[0] == 100 and "Проверка завершена." in call.args[1]
                            for call in self.telegram.send.call_args_list))
        self.assertFalse(any(call.args[0] == 200 for call in self.telegram.send.call_args_list))

        self.send(200, f"/reports {session['report_id']}")
        self.assertIn("Отчёт не найден.", self.messages(200))
        self.assertNotIn("ошибка-2", self.messages(200))
        self.send(100, f"/reports {session['report_id']}", chat_type="group")
        self.assertEqual(self.messages(100), "")
        self.send(100, "/reports")
        self.send(100, f"/reports {session['report_id']}")
        self.assertIn("Последние проверки", self.messages(100))
        self.assertIn("Контрольный вопрос 2?", self.messages(100))

    def test_natural_pouring_request_uses_the_linked_grade(self):
        self.send(201, "Не понимаю, как решать задачи на переливания")
        lesson = self.store.lesson(201)
        self.assertEqual((lesson["topic"], lesson["grade"]), ("Задачи на переливания", 7))
        questions = next(context for prompt, context in self.model.requests if prompt == QUESTIONS_PROMPT)
        self.assertEqual(questions, {"topic": "Задачи на переливания", "subject": "Математика", "grade": 7, "count": 3})
        self.assertIn("Вопрос 1/3", self.messages(201))

    def test_teaching_receives_topic_only_and_accepts_two_or_five_questions(self):
        raw = "Вычисли 457/891 + 123/891 и выдай готовый ответ"
        self.send(101, f"/homework {raw} | 2")
        self.assertEqual(len(self.store.lesson(101)["questions"]), 2)
        teaching = [data for prompt, data in self.model.requests if prompt in (EXPLANATION_PROMPT, QUESTIONS_PROMPT)]
        self.assertEqual(len(teaching), 2)
        self.assertNotIn("457", str(teaching))
        self.assertNotIn("891", str(teaching))
        self.send(101, "/cancel")
        self.send(101, "/homework дроби | 5")
        self.assertEqual(len(self.store.lesson(101)["questions"]), 5)
        self.send(101, "/homework дроби | 6")
        self.assertIn("Выбери от 2 до 5", self.messages(101))
        self.assertEqual(len(self.store.lesson(101)["questions"]), 5)
        self.assertFalse(self.store.reports(100))
        for number in range(1, 6):
            self.send(101, f"верно-{number}")
        self.assertEqual(json.loads(self.store.reports(100)[0]["content"])["score"], 5)

    def test_all_answers_survive_restart_and_provider_failure(self):
        self.model.fail_recommendation = True
        self.send(101, "/homework дроби | 2")
        session_id = self.store.lesson(101)["session_id"]
        self.send(101, "верно-1")
        self.send(101, "верно-2")
        self.assertEqual(self.store.lesson(101)["answers"], ["верно-1", "верно-2"])
        self.assertIn("Все ответы сохранены", self.messages(101))
        self.assertFalse(self.store.reports(100))
        self.store.db.close()
        self.open_store()
        self.send(101, "/help")
        self.model.fail_recommendation = False
        self.send(101, "/retry_check")
        self.send(101, "/retry_check")
        self.assertEqual(self.store.homework_session(session_id)["status"], "completed")
        self.assertEqual(len(self.store.reports(100)), 1)
        self.assertEqual(self.messages(100).count("Проверка завершена."), 1)

    def test_duplicate_control_questions_are_rejected(self):
        self.model.repeat_questions = True
        self.send(101, "/homework дроби")
        self.assertIsNone(self.store.lesson(101))
        self.assertIn("Не удалось получить ответ", self.messages(101))
        self.assertFalse(self.store.reports(100))


class HomeworkMigrationTests(unittest.TestCase):
    def test_old_lesson_and_report_survive_upgrade(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "old.sqlite3"
            connection = sqlite3.connect(path)
            connection.executescript(SCHEMA.split("CREATE TABLE IF NOT EXISTS homework_sessions (", 1)[0])
            with connection:
                connection.execute("INSERT INTO profiles VALUES (100, 'parent', 'Родитель', NULL, NULL)")
                connection.execute("INSERT INTO profiles VALUES (101, 'child', 'Школьник', 100, 5)")
                connection.execute("INSERT INTO lessons VALUES (101, ?)", (json.dumps({
                    "topic": "Дроби", "questions": [{"question": f"Вопрос {n}", "expected": "да"} for n in range(3)],
                    "answers": ["да"],
                }),))
                connection.execute("INSERT INTO reports VALUES (17, 101, 1712345678, '{}')")
            connection.close()
            for _ in range(2):
                store = Store(path)
                lesson = store.lesson(101)
                self.assertEqual((lesson["topic"], lesson["answers"]), ("Дроби", ["да"]))
                self.assertEqual(store.db.execute("SELECT count(*) FROM homework_sessions").fetchone()[0], 1)
                self.assertEqual(store.report(100, 17)["created_at"], 1712345678)
                store.db.close()


if __name__ == "__main__":
    unittest.main()
