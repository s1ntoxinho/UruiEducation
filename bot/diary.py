import json
import os
import re
import sqlite3
from contextlib import closing
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from functools import cached_property
from http.client import HTTPException, HTTPSConnection
from pathlib import Path
from urllib.parse import urlencode


SGO_HOST = "sgo.e-yakutia.ru"
DEFAULT_DEMO = Path(__file__).resolve().parent.parent / "knowledge" / "urui_demo_diary.sqlite3"
HOMEWORK_ID = 3
MAX_RESPONSE = 2 * 1024 * 1024
SCHOOL_TZ = timezone(timedelta(hours=9))


class DiaryError(Exception):
    """A message safe to show without exposing the API credential or its response body."""


@dataclass(frozen=True)
class Assignment:
    text: str
    homework: bool
    grade: str | None
    overdue: bool
    due: date | None


@dataclass(frozen=True)
class Lesson:
    day: date
    time: str
    subject: str
    assignments: tuple[Assignment, ...]
    end_time: str = ""


def school_today():
    return datetime.now(SCHOOL_TZ).date()


def monday(day):
    return day - timedelta(days=day.weekday())


def api_id(value):
    if type(value) is int and value > 0:
        return value
    if isinstance(value, str) and re.fullmatch(r"[0-9]{1,18}", value) and int(value) > 0:
        return int(value)
    raise DiaryError("«Сетевой город» вернул неизвестный формат идентификатора.")


def school_date(raw):
    return date.fromisoformat(raw[:10])


def normalized_text(value, length):
    return " ".join(value.split())[:length] if isinstance(value, str) else ""


def lesson_time(value):
    match = re.search(r"(?:^|[T ])((?:[01]\d|2[0-3]):[0-5]\d)", normalized_text(value, 40))
    return match[1] if match else ""


def normalized_assignment(raw, homework_ids):
    mark = raw.get("mark")
    overdue = isinstance(mark, dict) and mark.get("dutyMark") is True
    if isinstance(mark, dict):
        mark = mark.get("mark") or mark.get("abbr") or mark.get("shortName")
    grade = normalized_text(str(mark), 24) if type(mark) in (int, str) and not overdue else None
    type_id = raw.get("typeId")
    due_date = raw.get("dueDate")
    return Assignment(normalized_text(raw.get("assignmentName"), 500), str(type_id) in homework_ids,
                      grade or None, overdue, school_date(due_date) if due_date else None)


def normalize_week(payload, start, homework_ids):
    try:
        days = payload["weekDays"]
        if not isinstance(days, list):
            raise ValueError
        end = start + timedelta(days=6)
        lessons = [
            Lesson(
                school_date(day["date"]), lesson_time(raw.get("startTime")),
                normalized_text(raw.get("subjectName"), 100),
                tuple(normalized_assignment(entry, homework_ids) for entry in (raw.get("assignments") or [])),
                lesson_time(raw.get("endTime")),
            )
            for day in days if start <= school_date(day["date"]) <= end
            for raw in (day.get("lessons") or [])
        ]
    except (AttributeError, KeyError, TypeError, ValueError):
        raise DiaryError("Дневник вернул неизвестный формат расписания.") from None
    return tuple(sorted(lessons, key=lambda item: (item.day, item.time)))


class DemoDiary:
    label = "Демодневник"
    live = False

    def __init__(self, path=DEFAULT_DEMO):
        self.path = Path(path).resolve()

    def query(self, sql, params=(), *, all_rows=False):
        try:
            with closing(sqlite3.connect(self.path.as_uri() + "?mode=ro", uri=True)) as db:
                result = db.execute(sql, params)
                return result.fetchall() if all_rows else result.fetchone()
        except sqlite3.Error:
            raise DiaryError("Демодневник недоступен. Проверь файл учебных данных.") from None

    def default_week(self):
        row = self.query("SELECT max(week_start) FROM diary_weeks")
        if not row or not row[0]:
            raise DiaryError("В демодневнике нет учебных недель.")
        return date.fromisoformat(row[0])

    def week(self, start):
        row = self.query("SELECT payload FROM diary_weeks WHERE week_start = ?", (start.isoformat(),))
        if not row:
            return None
        return normalize_week(json.loads(row[0]), start, {str(HOMEWORK_ID)})

    def example_day(self, grade):
        row = self.query("SELECT max(due_on) FROM homework WHERE grade=?", (grade,))
        return date.fromisoformat(row[0]) if row and row[0] else None

    def school_topics(self, grade, before):
        return self.query("""
            SELECT topic, subject FROM homework WHERE grade=? AND due_on<?
            GROUP BY topic, subject ORDER BY max(due_on) DESC, subject, topic
        """, (grade, before.isoformat()), all_rows=True)


class NetSchoolDiary:
    label = "Сетевой город"
    live = True

    def __init__(self, token, selected_student=None, *, connection=HTTPSConnection):
        token = token.strip()
        if not re.fullmatch(r"[!-~]{1,4096}", token):
            raise DiaryError("В SGO_API_TOKEN нужен токен доступа «Сетевого города».")
        self.token = token
        self.selected_student = selected_student
        self.connection = connection

    def get(self, path, **query):
        endpoint = f"/webapi/{path}"
        if query:
            endpoint += "?" + urlencode(query)
        with closing(self.connection(SGO_HOST, timeout=12)) as conn:
            try:
                conn.request("GET", endpoint, headers={"at": self.token, "Accept": "application/json"})
                with conn.getresponse() as result:
                    if result.status in (401, 403) or 300 <= result.status < 400:
                        raise DiaryError("«Сетевой город» отклонил доступ. Проверь, действует ли токен API.")
                    if result.status == 429:
                        raise DiaryError("«Сетевой город» ограничил запросы. Попробуй позже.")
                    if result.status != 200:
                        raise DiaryError(f"«Сетевой город» вернул HTTP {result.status}. Попробуй позже.")
                    body = result.read(MAX_RESPONSE + 1)
                    if len(body) > MAX_RESPONSE:
                        raise DiaryError("Ответ «Сетевого города» слишком большой.")
                    return json.loads(body)
            except (OSError, HTTPException):
                raise DiaryError("Не удалось связаться с «Сетевым городом». Попробуй позже.") from None
            except ValueError:
                raise DiaryError("«Сетевой город» вернул неожиданный ответ. Проверь доступ к API.") from None

    @cached_property
    def student_id(self):
        data = self.get("student/diary/init")
        if not isinstance(data, dict):
            raise DiaryError("«Сетевой город» не подтвердил доступ к ученику.")
        students = data.get("students")
        if not isinstance(students, list):
            raise DiaryError("«Сетевой город» не вернул список доступных учеников.")
        available = {api_id(item.get("studentId")) for item in students if isinstance(item, dict)}
        if self.selected_student:
            selected = api_id(self.selected_student)
            if selected in available:
                return selected
            raise DiaryError("Токен «Сетевого города» не даёт доступ к выбранному ученику.")
        if len(available) == 1:
            return next(iter(available))
        if not available:
            raise DiaryError("Токен «Сетевого города» не даёт доступ к ученику.")
        raise DiaryError("Токен даёт доступ к нескольким ученикам. Укажи нужного в SGO_STUDENT_ID на сервере.")

    @cached_property
    def year_ids(self):
        years = self.get("mysettings/yearlist")
        if not isinstance(years, list):
            raise DiaryError("«Сетевой город» вернул неизвестный формат списка учебных лет.")
        ids = {}
        for year in years:
            if isinstance(year, dict) and isinstance(year.get("name"), str):
                match = re.search(r"(?<!\d)(\d{4})\s*[/–-]\s*(\d{4})(?!\d)", year["name"])
                if match and int(match[2]) == int(match[1]) + 1:
                    ids[int(match[1])] = api_id(year.get("id"))
        if not ids:
            raise DiaryError("«Сетевой город» не вернул доступные учебные годы.")
        return ids

    @cached_property
    def homework_ids(self):
        types = self.get("grade/assignment/types")
        if not isinstance(types, list):
            raise DiaryError("«Сетевой город» вернул неизвестный формат типов заданий.")
        ids = {
            str(api_id(item.get("id"))) for item in types if isinstance(item, dict)
            and (item.get("abbr") == "ДЗ" or item.get("name") == "Домашнее задание")
        }
        return ids or {str(HOMEWORK_ID)}

    def default_week(self):
        return monday(school_today())

    def week(self, start):
        student_id = self.student_id
        # A full week can straddle 1 September. Ask for the year of the last day first.
        friday = start + timedelta(days=4)
        academic_start = friday.year if friday.month >= 9 else friday.year - 1
        year_id = self.year_ids.get(academic_start)
        if not year_id:
            return None
        payload = self.get("student/diary", studentId=student_id, yearId=year_id,
                           weekStart=start.isoformat(), weekEnd=(start + timedelta(days=6)).isoformat())
        return normalize_week(payload, start, self.homework_ids)


def configured_diary():
    token = os.environ.get("SGO_API_TOKEN", "").strip()
    if token:
        return NetSchoolDiary(token, os.environ.get("SGO_STUDENT_ID", "").strip() or None)
    return DemoDiary(os.environ.get("URUI_DEMO_DIARY", DEFAULT_DEMO))
