"""Build and inspect a synthetic SQLite diary with NetSchool web fixtures."""

import argparse
from collections import defaultdict
from contextlib import closing
from datetime import date, datetime, time, timedelta
from itertools import count
import json
from pathlib import Path
import random
import sqlite3
import sys
import tempfile


ROOT = Path(__file__).resolve().parent
OUTPUT = ROOT / "urui_demo_diary.sqlite3"
STUDENT_ID = 900001
STUDENT_NAME = "Саша (демо)"
HOMEWORK = 3
QUIZ = 101
WEEK_COUNTS = (8, 8, 10, 8)
SCHOOL_YEARS = (
    (2024, 5, ("2024-09-02", "2024-11-04", "2025-01-13", "2025-03-31")),
    (2025, 6, ("2025-09-01", "2025-11-03", "2026-01-12", "2026-03-30")),
)
NON_TEACHING_DAYS = frozenset(date.fromisoformat(value) for value in (
    "2024-11-04", "2025-05-01", "2025-05-02", "2025-05-08", "2025-05-09",
    "2025-11-03", "2025-11-04", "2026-02-23", "2026-03-09", "2026-05-01", "2026-05-11",
))
# An illustrative five-day school timetable for the selected eleven subjects.
TIMETABLE = (
    (4, 1, 5, 3, 11, 2), (1, 4, 6, 8, 10, 10), (4, 1, 2, 3, 7, 11),
    (1, 4, 5, 3, 9), (4, 1, 2, 11),
)
SHORT_WEEK_SUBJECTS = (4, 1, 5, 3, 11, 2, 6, 8, 10, 7, 9, 4, 1, 3, 2)
ATTACHMENT = {
    "id": 950001,
    "name": "fraction_grid.txt",
    "originalFileName": "fraction_grid.txt",
    "description": "Модель для изображения дробей",
}


def iso_day(day: date) -> str:
    return datetime.combine(day, time()).isoformat()


def json_text(payload) -> str:
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":"))


def diary_days(first: date, ids) -> list[dict]:
    dates = [first + timedelta(days=offset) for offset in range(5)]
    open_days = [day for day in dates if day not in NON_TEACHING_DAYS]
    schedule = TIMETABLE if len(open_days) == 5 else [
        SHORT_WEEK_SUBJECTS[i::len(open_days)] for i in range(len(open_days))
    ]
    days = []
    for day, subjects in zip(open_days, schedule, strict=True):
        lessons = []
        for number, subject_id in enumerate(subjects, 1):
            start = datetime.combine(day, time(8, 30)) + timedelta(minutes=55 * (number - 1))
            lessons.append({
                "classmeetingId": str(next(ids)), "day": iso_day(day), "number": number,
                "room": "Спортзал" if subject_id == 11 else str(200 + subject_id),
                "startTime": start.time().isoformat(),
                "endTime": (start + timedelta(minutes=45)).time().isoformat(),
                "subjectName": "", "assignments": [],
                "isDistanceLesson": False, "relay": 1, "extraActivity": False, "addEducation": False,
                "subject_id": subject_id,
            })
        days.append({"date": iso_day(day), "lessons": lessons})
    return days


def result_mark(rng: random.Random, grade: int, subject: int, quarter: int, topic: str) -> int:
    base = (4.10, 4.20, 3.80, 3.65, 4.04, 4.60, 4.48, 4.33, 4.27, 4.60, 4.19)[subject - 1]
    improvement = (0.48 if subject in (3, 4) else 0.12) if grade == 6 else 0
    if grade == 5 and subject == 4 and "дробей" in topic:
        base -= 0.35
    return max(2, min(5, round(rng.gauss(base + improvement + 0.08 * (quarter - 1), 0.57))))


def assignment_row(assignment_id: int, lesson: dict, kind: int, text: str,
                   mark: int | None, duty: bool, comment: str, with_attachment: bool) -> dict:
    mark_record = None
    if mark is not None or duty:
        mark_record = {"assignmentId": assignment_id, "studentId": STUDENT_ID,
                       "mark": mark, "dutyMark": duty}
    return {
        "id": assignment_id, "typeId": kind, "assignmentName": text,
        "weight": 1 if kind == HOMEWORK else 2, "dueDate": lesson["day"],
        "classMeetingId": int(lesson["classmeetingId"]), "existsTestPlan": False,
        "mark": mark_record, "attachments": [ATTACHMENT] if with_attachment else [],
        "markComment": {"name": comment} if comment else None,
        "markDate": lesson["day"] if mark is not None else None,
    }


def assignment_card(row: dict, subject: dict, year_id: int, class_name: str,
                    topic: str, description: str) -> dict:
    teacher = {"id": 940000 + subject["id"], "name": f"Учитель {subject['id']:02d} (демо)"}
    group = {"id": year_id * 100 + subject["id"], "name": f"{class_name}/{subject['name']}"}
    return {
        "id": row["id"], "assignmentName": row["assignmentName"],
        "activityName": None, "problemName": None, "subjectGroup": group,
        "teacher": teacher, "teachers": [teacher], "productId": None,
        "isDeleted": False, "weight": row["weight"], "date": row["dueDate"],
        "description": f"Тема: {topic}. {description}", "attachments": row["attachments"],
        "contentElements": [], "codeContentElements": [],
    }


def add_week(db: sqlite3.Connection, year_id: int, grade: int, quarter: int, index: int,
             period_size: int, first: date, subjects: dict, ids, rng: random.Random) -> None:
    days = diary_days(first, ids)
    lessons_for_subject = defaultdict(list)
    for day in days:
        for lesson in day["lessons"]:
            subject_id = lesson.pop("subject_id")
            lesson["subjectName"] = subjects[subject_id]["name"]
            lessons_for_subject[subject_id].append(lesson)

    cards = []
    attachment_id = None
    halfway = (period_size + 1) // 2
    unit = (quarter - 1) * 2 + int(index >= halfway)
    variant = index % halfway
    class_name = f"{grade}А"
    for subject_id, subject in subjects.items():
        topic, material = subject[str(grade)][unit]
        if isinstance(material, list):
            material = material[variant]
        task = f"{topic}. {material} {subject['tasks'][variant]}"
        lesson = lessons_for_subject[subject_id][-1]
        due_on = date.fromisoformat(lesson["day"][:10])
        assigned_on = date.fromisoformat(lessons_for_subject[subject_id][0]["day"][:10])

        miss = rng.random() < 0.035
        checked = not miss and rng.random() < 0.80
        mark = result_mark(rng, grade, subject_id, quarter, topic) if checked else None
        comment = ""
        if miss:
            comment = "Задание не сдано. Уточни срок повторной сдачи."
        elif mark is not None and mark <= 3:
            comment = ("При сложении дробей сначала проверь знаменатели."
                       if subject_id == 4 and "Сложение и вычитание обыкновенных дробей" == topic
                       else "Перепроверь объяснение и исправь один пример.")
        elif mark == 5 and rng.random() < 0.12:
            comment = "Хорошо объяснён ход работы."

        with_attachment = grade == 5 and subject_id == 4 and quarter == 3 and index == 0
        row = assignment_row(next(ids), lesson, HOMEWORK, task, mark, miss, comment, with_attachment)
        lesson["assignments"].append(row)
        cards.append((row["id"], year_id, first.isoformat(), subject_id, topic, assigned_on.isoformat(),
                      None if miss else due_on.isoformat(),
                      json_text(assignment_card(row, subject, year_id, class_name, topic, task))))
        if with_attachment:
            attachment_id = row["id"]

        if index == period_size - 1:
            column_title = f"Проверочная работа · {topic}"
            score = result_mark(rng, grade, subject_id, quarter, topic)
            quiz = assignment_row(next(ids), lesson, QUIZ, column_title, score, False, "", False)
            lesson["assignments"].append(quiz)
            cards.append((quiz["id"], year_id, first.isoformat(), subject_id, topic, due_on.isoformat(),
                          due_on.isoformat(), json_text(assignment_card(
                              quiz, subject, year_id, class_name, topic, "Проверка на уроке. " + material,
                          ))))

    payload = {"weekStart": iso_day(first), "weekEnd": iso_day(first + timedelta(days=5)),
               "weekDays": days, "termName": f"{quarter} четверть", "className": class_name}
    db.execute("INSERT INTO diary_weeks VALUES (?, ?, ?, ?)", (year_id, first.isoformat(), quarter, json_text(payload)))
    db.executemany("INSERT INTO assignment_cards VALUES (?, ?, ?, ?, ?, ?, ?, ?)", cards)
    if attachment_id is not None:
        db.execute("INSERT INTO attachment_files VALUES (?, ?, ?, ?)", (
            ATTACHMENT["id"], attachment_id, ATTACHMENT["name"],
            "Нарисуй три одинаковых отрезка. Раздели каждый на девять равных частей.\n"
            "На первом отметь 2/9, на втором 4/9, на третьем покажи их сумму.\n",
        ))


def add_period_marks(db: sqlite3.Connection, year_id: int) -> None:
    rows = db.execute("""
        SELECT subject_id, quarter, CAST(SUM(mark * weight) * 1.0 / SUM(weight) + 0.5 AS INTEGER)
        FROM gradebook WHERE year_id = ? GROUP BY subject_id, quarter
    """, (year_id,)).fetchall()
    db.executemany("INSERT INTO period_marks VALUES (?, ?, ?, ?)", [(year_id, *row) for row in rows])
    db.execute("""
        INSERT INTO period_marks
        SELECT year_id, subject_id, 0, CAST(AVG(mark) + 0.5 AS INTEGER)
        FROM period_marks WHERE year_id = ? AND quarter BETWEEN 1 AND 4 GROUP BY year_id, subject_id
    """, (year_id,))


def write_demo_diary(db: sqlite3.Connection) -> None:
    db.executescript((ROOT / "diary_schema.sql").read_text(encoding="utf-8"))
    curriculum = json.loads((ROOT / "diary_curriculum.json").read_text(encoding="utf-8"))
    subjects = {subject["id"]: subject for subject in curriculum["subjects"]}
    db.executemany("INSERT INTO subjects VALUES (?, ?, ?)", [
        (subject["id"], subject["name"], subject["source"]) for subject in subjects.values()
    ])
    db.executemany("INSERT INTO metadata VALUES (?, ?)", {
        "data_kind": "Синтетические данные. Саша, школа, преподаватели, ID, календарь и оценки вымышлены.",
        "curriculum_registry": curriculum["registry"],
        "curriculum_programs": curriculum["program_catalog"],
        "provider_documentation": "https://www.ir-tech.ru/?products=integrirovannye-produkty",
        "web_api_community_schema": "https://github.com/kmlebedev/netcitybot/blob/main/swagger.yaml",
        "web_api_client_reference": "https://pypi.org/project/netschoolpy/10.0.0/",
        "compatibility": "Демосхема по публичным описаниям клиентов. Ключи действующего якутского API требуют сверки с ответом тестового стенда.",
        "api_week_path": "/student/diary — diary_weeks.payload по году и дате начала недели",
        "api_assignment_path": "/student/diary/assigns/{assignId} — assignment_cards.payload по id",
        "api_documents": "/student/diary/init, /grade/assignment/types, /mysettings/yearlist — api_documents",
        "period_marks": "0 — год, 1–4 — четверть. Итоги рассчитаны по правилам демодневника и хранятся локально.",
    }.items())

    ids = count(910001)
    rng = random.Random(216034)
    year_list = []
    for year_id, grade, starts in SCHOOL_YEARS:
        year_name = f"{year_id}/{year_id + 1}"
        start = date.fromisoformat(starts[0])
        end = date.fromisoformat(starts[-1]) + timedelta(weeks=WEEK_COUNTS[-1] - 1, days=4)
        db.execute("INSERT INTO school_years VALUES (?, ?, ?, ?, ?, ?, ?, ?)", (
            year_id, STUDENT_ID, STUDENT_NAME, grade, f"{grade}А", year_name, start.isoformat(), end.isoformat(),
        ))
        year_list.append({"id": year_id, "name": year_name})
        for quarter, (start_on, size) in enumerate(zip(starts, WEEK_COUNTS, strict=True), 1):
            first = date.fromisoformat(start_on)
            for index in range(size):
                add_week(db, year_id, grade, quarter, index, size, first + timedelta(weeks=index), subjects, ids, rng)
        add_period_marks(db, year_id)

        student = {"studentId": STUDENT_ID, "nickName": STUDENT_NAME, "className": None,
                   "classId": 900000 + grade, "iupGrade": 0}
        init = {
            "students": [student], "currentStudentId": STUDENT_ID, "weekStart": iso_day(start),
            "yaClass": False, "yaClassAuthUrl": "", "newDiskToken": "", "newDiskWasRequest": False,
            "ttsuRl": "", "externalUrl": "", "weight": True, "maxMark": 5, "withLaAssigns": True,
        }
        db.execute("INSERT INTO api_documents VALUES (?, ?, ?)", ("/student/diary/init", str(year_id), json_text(init)))

    assignment_types = [
        {"id": HOMEWORK, "abbr": "ДЗ", "order": 15, "name": "Домашнее задание", "isActive": True},
        {"id": QUIZ, "abbr": "ПР", "order": 20, "name": "Проверочная работа", "isActive": True},
    ]
    db.executemany("INSERT INTO api_documents VALUES (?, '', ?)", [
        ("/mysettings/yearlist", json_text(year_list)),
        ("/grade/assignment/types", json_text(assignment_types)),
    ])


def build() -> None:
    with tempfile.TemporaryDirectory(prefix=".urui-diary-", dir=ROOT) as directory:
        staged = Path(directory) / OUTPUT.name
        with closing(sqlite3.connect(staged)) as db:
            with db:
                write_demo_diary(db)
                if db.execute("PRAGMA integrity_check").fetchone() != ("ok",):
                    raise RuntimeError("Проверка целостности демодневника не пройдена.")
                if db.execute("PRAGMA foreign_key_check").fetchone() is not None:
                    raise RuntimeError("В демодневнике есть ссылки на отсутствующие записи.")
        staged.replace(OUTPUT)
    print(f"Демодневник собран: {OUTPUT}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Собрать демодневник или вывести один ответ NetSchool.")
    query = parser.add_mutually_exclusive_group()
    query.add_argument("--week", type=date.fromisoformat, help="Дата понедельника в виде ГГГГ-ММ-ДД")
    query.add_argument("--assignment", type=int, help="ID карточки задания")
    args = parser.parse_args()
    if args.week is None and args.assignment is None:
        build()
        return
    if not OUTPUT.is_file():
        parser.error("Сначала соберите демодневник, запустив скрипт без параметров.")

    sql, key = ("SELECT payload FROM diary_weeks WHERE week_start = ?", args.week.isoformat()) if args.week else (
        "SELECT payload FROM assignment_cards WHERE id = ?", args.assignment,
    )
    with closing(sqlite3.connect(OUTPUT.as_uri() + "?mode=ro", uri=True)) as db:
        row = db.execute(sql, (key,)).fetchone()
    if row is None:
        parser.error(f"Нет записи для {key}.")
    sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps(json.loads(row[0]), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
