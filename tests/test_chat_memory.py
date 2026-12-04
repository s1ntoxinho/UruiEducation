import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from bot.dialogue import HISTORY_SECONDS, RECENT_TURNS, STORED_TURNS, ChatMemory, memory_reply
from bot.store import Store


class ChatMemoryTests(unittest.TestCase):
    def test_old_topic_is_retrieved_after_reopening_database(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "memory.sqlite3"
            with closing(Store(path).db) as db, db:
                db.execute("INSERT INTO profiles VALUES (1, 'parent', 'Тест', NULL, NULL)")
                db.execute("INSERT INTO profiles VALUES (2, 'parent', 'Сосед', NULL, NULL)")
                memory = ChatMemory(db, 1)
                with patch("bot.dialogue.time.time", return_value=100):
                    memory.record("Что такое болотные экосистемы?", "Это более старая, уже недоступная реплика.")
                with patch("bot.dialogue.time.time", return_value=HISTORY_SECONDS):
                    memory.record("Какие бывают болотные экосистемы?", "Разбирали верховые и низинные болота.")
                    memory.record("Поговорим про оркестр", "Тогда обсуждали оркестр.")
                    for n in range(12):
                        memory.record(f"Вопрос о космосе {n}", f"Ответ о космосе {n}")
            with patch("bot.dialogue.time.time", return_value=HISTORY_SECONDS + 101):
                with closing(Store(path).db) as db:
                    memory = ChatMemory(db, 1)
                    context = memory.messages("Напомни о болотной экосистеме")
                    self.assertEqual(context[1]["content"], "Разбирали верховые и низинные болота.")
                    self.assertEqual(context[-1]["content"], "Ответ о космосе 11")
                    self.assertNotIn("оркестр", str(context))
                    self.assertNotIn("уже недоступная", str(context))
                    self.assertEqual(ChatMemory(db, 2).messages("Напомни о болотной экосистеме"), [])
                    self.assertNotIn("болота", str(memory.messages(routing=True)))

    def test_clear_blocks_in_flight_response_and_keeps_other_account(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "memory.sqlite3"
            store = Store(path)
            with closing(store.db) as db:
                with db:
                    store.create_parent(1, "Тест")
                    store.create_parent(2, "Другой")
                    memory = ChatMemory(db, 1)
                    memory_reply("Меня зовут Вася", memory)
                    memory_reply("Запомни: объясняй на примерах", memory)
                    rejected = memory_reply("Запомни: мой номер телефона +7 900 123 45 67", memory)
                    self.assertIn("сохранять нельзя", rejected)
                    memory.record("Расскажи про марс", "Начали изучать планеты.")
                    ChatMemory(db, 2).record("Что такое орбита?", "Орбита — это траектория.")
                self.assertEqual(memory.notes(), ["объясняй на примерах"])
                with closing(Store(path).db) as mini_app_db, mini_app_db:
                    memory_reply("Очисти память", ChatMemory(mini_app_db, 1))
                with db:
                    memory.record("Допиши ответ про марс", "Запоздалый ответ.")
                clean = ChatMemory(db, 1)
                self.assertIsNone(clean.name())
                self.assertEqual(clean.notes(), [])
                self.assertEqual(clean.messages("Про марс"), [])
                self.assertTrue(ChatMemory(db, 2).messages("про орбиту"))

    def test_name_and_age_are_shared_with_the_model(self):
        store = Store(":memory:")
        with closing(store.db) as db, db:
            store.create_parent(1, "Тест")
            memory = ChatMemory(db, 1)
            self.assertIn("Приятно познакомиться", memory_reply("Меня зовут Айсен", memory))
            self.assertIn("Запомнил возраст", memory_reply("Мне 10 лет", memory))
            self.assertEqual(memory.age(), 10)
            self.assertIn("Имя пользователя: Айсен", memory.facts())
            self.assertIn("Возраст пользователя: 10 лет", memory.facts())
            self.assertEqual(memory_reply("Сколько мне лет?", memory), "Тебе 10 лет.")
            self.assertIn("Айсен", memory_reply("Меня зовут Айсен, мне 10 лет", memory))
            memory.clear()
            self.assertIsNone(memory.age())
            self.assertEqual(memory.facts(), [])

    def test_turn_storage_cap_is_independent_of_retrieval_window(self):
        store = Store(":memory:")
        with closing(store.db) as db, db:
            store.create_parent(1, "Тест")
            memory = ChatMemory(db, 1)
            for n in range(STORED_TURNS + 1):
                memory.record(f"Вопрос {n}", f"Ответ {n}")
            count, first = db.execute("SELECT COUNT(*), MIN(id) FROM chat_turns").fetchone()
            self.assertEqual((count, first), (STORED_TURNS, 2))
            self.assertEqual(len(memory.messages()), 2 * RECENT_TURNS)


if __name__ == "__main__":
    unittest.main()
