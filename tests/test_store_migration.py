import sqlite3
import tempfile
import unittest
from pathlib import Path

from bot.store import SCHEMA, Store


class TaskMigrationTests(unittest.TestCase):
    def test_both_original_task_schemas_open_without_losing_records(self):
        designs = {
            "deadline": (
                """CREATE TABLE family_tasks (
                    id INTEGER PRIMARY KEY, parent_id INTEGER NOT NULL REFERENCES profiles(chat_id),
                    child_id INTEGER NOT NULL REFERENCES profiles(chat_id), title TEXT NOT NULL,
                    due_day TEXT NOT NULL, state TEXT NOT NULL, submitted_at INTEGER, reviewed_at INTEGER, comment TEXT
                );
                CREATE INDEX family_tasks_child ON family_tasks(child_id, due_day, id);
                INSERT INTO family_tasks VALUES (28,100,101,'Портфель','2026-12-04','confirmed',1000,1100,'Готово');
                """,
                ("confirmed", "1970-01-01T00:16:40Z", "2026-12-04", 1100, "Готово"),
            ),
            "family": (
                """CREATE TABLE family_tasks (
                    id INTEGER PRIMARY KEY AUTOINCREMENT, child_id INTEGER NOT NULL REFERENCES profiles(chat_id),
                    title TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'open', completed_at TEXT
                );
                CREATE INDEX family_tasks_child ON family_tasks(child_id, status, id);
                INSERT INTO family_tasks VALUES (28,101,'Портфель','submitted','2026-12-04T16:00:00+09:00');
                """,
                ("submitted", "2026-12-04T16:00:00+09:00", None, None, None),
            ),
        }
        with tempfile.TemporaryDirectory() as directory:
            for name, (schema, expected) in designs.items():
                with self.subTest(name=name):
                    path = Path(directory) / f"{name}.sqlite3"
                    db = sqlite3.connect(path)
                    with db:
                        db.executescript(SCHEMA)
                        db.execute("INSERT INTO profiles VALUES (100,'parent','Родитель',NULL,NULL)")
                        db.execute("INSERT INTO profiles VALUES (101,'child','Саша',100,5)")
                        db.executescript(schema)
                    db.close()
                    for reopen in (False, True):
                        store = Store(path)
                        with store.db:
                            row = store.db.execute("SELECT * FROM family_tasks WHERE child_id=101 AND id=28").fetchone()
                            self.assertEqual(row["id"], 28)
                            self.assertEqual(tuple(row[field] for field in (
                                "status", "completed_at", "due_day", "reviewed_at", "comment",
                            )), expected)
                            if not reopen:
                                self.assertGreater(store.family.create_task(101, "Новое поручение"), 28)
                        store.db.close()


if __name__ == "__main__":
    unittest.main()
