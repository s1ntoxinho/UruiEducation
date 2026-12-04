import io
import json
import os
import unittest
from datetime import date
from unittest.mock import Mock, patch
from urllib.parse import parse_qs, urlsplit

from bot.__main__ import Bot
from bot.diary import DemoDiary, DiaryError, NetSchoolDiary, SGO_HOST, configured_diary
from bot.store import Store


DATE = date(2025, 1, 13)
PRIVATE_TEXT = "Секретная проверочная запись"


class Response(io.BytesIO):
    def __init__(self, status, payload):
        super().__init__(json.dumps(payload).encode())
        self.status = status


class FakeSGO:
    def __init__(self, student_id=200, status=200):
        self.status = status
        self.student_id = student_id
        self.requests = []

    def __call__(self, host, timeout):
        assert host == SGO_HOST and timeout > 0
        return self

    def request(self, method, url, headers):
        assert method == "GET" and headers["at"] == "fixture-access-token"
        self.requests.append(url)

    def getresponse(self):
        url = urlsplit(self.requests[-1])
        self.last_query = parse_qs(url.query)
        payloads = {
            "/webapi/student/diary/init": {"students": [{"studentId": self.student_id}]},
            "/webapi/mysettings/yearlist": [{"id": 450, "name": "(*) 2024/2025"}],
            "/webapi/grade/assignment/types": [{"id": 22, "name": "Домашнее задание"}],
            "/webapi/student/diary": {"weekDays": [{"date": "2025-01-13", "lessons": [{
                "startTime": "08:30", "subjectName": "Математика", "assignments": [{
                    "assignmentName": PRIVATE_TEXT, "typeId": 22, "mark": {"mark": 4, "dutyMark": False},
                    "dueDate": "2025-01-14T00:00:00",
                }],
            }]}]},
        }
        return Response(self.status, payloads[url.path])

    def close(self):
        pass


def add_family(store, parent, child):
    with store.db:
        store.create_parent(parent, "Демо родитель")
        code = store.invite(parent)
        store.link_child(child, "Демо ученик", code, 6)


def update(chat, message_id, text):
    return {"update_id": message_id, "message": {
        "chat": {"id": chat, "type": "private"}, "from": {"id": chat}, "text": text,
    }}


class DiaryTests(unittest.TestCase):
    def test_token_presence_selects_source(self):
        with patch.dict(os.environ, {"SGO_API_TOKEN": ""}):
            self.assertIsInstance(configured_diary(), DemoDiary)
        with patch.dict(os.environ, {"SGO_API_TOKEN": "fixture-access-token"}):
            self.assertIsInstance(configured_diary(), NetSchoolDiary)

    def test_demo_reads_the_existing_database(self):
        lessons = DemoDiary().week(DATE)
        self.assertTrue(any(lesson.subject == "Математика" for lesson in lessons))
        self.assertEqual(sum(item.homework for lesson in lessons for item in lesson.assignments), 11)

    def test_live_request_finds_ids_and_normalizes_web_api(self):
        service = FakeSGO()
        diary = NetSchoolDiary("fixture-access-token", connection=service)
        (lesson,) = diary.week(DATE)
        (item,) = lesson.assignments
        self.assertEqual((lesson.time, item.grade, item.due), ("08:30", "4", date(2025, 1, 14)))
        self.assertTrue(item.homework)
        request = next(url for url in service.requests if url.startswith("/webapi/student/diary?"))
        self.assertEqual(parse_qs(urlsplit(request).query), {
            "studentId": ["200"], "yearId": ["450"], "weekStart": ["2025-01-13"], "weekEnd": ["2025-01-19"],
        })

    def test_wrong_token_and_redirect_fail_without_demo_fallback(self):
        for status in (401, 403, 302):
            with self.subTest(status=status):
                service = FakeSGO(status=status)
                diary = NetSchoolDiary("fixture-access-token", connection=service)
                with self.assertRaisesRegex(DiaryError, "отклонил доступ"):
                    diary.week(DATE)
                self.assertEqual(service.requests, ["/webapi/student/diary/init"])

    def test_telegram_access_is_pinned_to_family_and_student(self):
        store = Store(":memory:")
        self.addCleanup(store.db.close)
        add_family(store, 10, 11)
        telegram, model = Mock(), Mock()
        service = FakeSGO()
        bot = Bot(telegram, model, store, NetSchoolDiary("fixture-access-token", connection=service))
        add_family(store, 20, 21)

        bot.process_update(update(21, 1, "/assignments 2025-01-14"))
        self.assertEqual(service.requests, [])
        bot.process_update(update(11, 2, "Что задали по математике 2025-01-14?"))
        bot.process_update(update(10, 3, "/grades 2025-01-13"))
        self.assertEqual([call.args[0] for call in telegram.send.call_args_list], [11, 10])
        self.assertIn(PRIVATE_TEXT, telegram.send.call_args_list[0].args[1])
        self.assertFalse(model.mock_calls)
        self.assertFalse(any(PRIVATE_TEXT in row[0] for row in store.db.execute("SELECT text FROM outbox")))

        other = FakeSGO(student_id=300)
        other_bot = Bot(telegram, model, store, NetSchoolDiary("fixture-access-token", connection=other))
        other_bot.process_update(update(11, 4, "/diary 2025-01-13"))
        self.assertEqual(other.requests, ["/webapi/student/diary/init"])
        self.assertEqual(telegram.send.call_count, 2)

    def test_subjects_catalog_and_live_diary_use_separate_sources(self):
        store = Store(":memory:")
        self.addCleanup(store.db.close)
        add_family(store, 10, 11)
        service = FakeSGO()
        telegram = Mock()
        bot = Bot(telegram, Mock(), store, NetSchoolDiary("fixture-access-token", connection=service))
        add_family(store, 20, 21)

        bot.process_update(update(21, 1, "/subjects diary 2025-01-13"))
        self.assertEqual(service.requests, [])
        bot.process_update(update(11, 2, "/subjects 8"))
        result = store.db.execute("SELECT text FROM outbox WHERE chat_id=11 ORDER BY id").fetchall()
        self.assertIn("Вероятность и статистика", result[-1][0])
        self.assertIn("Химия", result[-1][0])
        self.assertNotIn("Обществознание", result[-1][0])
        self.assertEqual(service.requests, [])

        bot.process_update(update(10, 3, "/subjects diary 2025-01-13"))
        response = telegram.send.call_args.args[1]
        self.assertIn("Математика", response)
        self.assertIn("Сетевой город", response)
        self.assertNotIn("Физика", response)
        self.assertNotIn(PRIVATE_TEXT, response)

    def test_no_automatic_binding_if_more_than_one_family_exists(self):
        store = Store(":memory:")
        self.addCleanup(store.db.close)
        add_family(store, 10, 11)
        add_family(store, 20, 21)
        service = FakeSGO()
        bot = Bot(Mock(), Mock(), store, NetSchoolDiary("fixture-access-token", connection=service))
        bot.process_update(update(11, 1, "/diary 2025-01-13"))
        self.assertEqual(service.requests, [])
