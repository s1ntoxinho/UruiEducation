import re
from datetime import datetime, time, timedelta


def clock_time(value):
    if not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", value):
        raise ValueError("Укажите время в формате ЧЧ:ММ, например 18:30.")
    return time.fromisoformat(value)


def day_homework(lessons, study_day, *, pending_only=False):
    return list(dict.fromkeys(
        (lesson.subject, item.text)
        for lesson in lessons for item in lesson.assignments
        if item.homework and item.text and (item.due or lesson.day) == study_day
        and (not pending_only or item.grade is None)
    ))


def study_plan(lessons, study_day, homework, available_at=None, not_before=None):
    ends = [clock_time(lesson.end_time) for lesson in lessons if lesson.day == study_day and lesson.end_time]
    start = datetime.combine(study_day, time(16))
    if ends:
        start = max(start, datetime.combine(study_day, max(ends)) + timedelta(minutes=45))
    if not_before:
        start = max(start, datetime.combine(study_day, not_before))
    if available_at:
        start = max(start, datetime.combine(study_day, clock_time(available_at)))

    ordered = sorted(homework, key=lambda task: not re.search(r"математик|алгебр|русск|физик", task[0].casefold()))
    limit = datetime.combine(study_day, time(21))
    lines = []
    for subject, text in ordered:
        duration = 25 if re.search(r"математик|алгебр|русск|иностранн|физик", subject.casefold()) else 20
        finish = start + timedelta(minutes=duration)
        if finish > limit:
            break
        lines.append(f"{start:%H:%M}–{finish:%H:%M} · {subject} — {short_task(text)}")
        start = finish + timedelta(minutes=5)
    remaining = len(ordered) - len(lines)
    if remaining:
        lines.append(f"Ещё {remaining} заданий. Согласуйте время отдельно, чтобы закончить до 21:00.")
    return lines


def short_task(text):
    return text if len(text) <= 150 else text[:147].rsplit(" ", 1)[0] + "…"
