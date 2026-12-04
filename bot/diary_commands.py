import re
from datetime import date, timedelta

from .diary import monday, school_today


DIARY_COMMANDS = {
    "/diary": "overview", "/assignments": "homework", "/grades": "grades", "/schedule": "schedule",
}
SUBJECT_FILTERS = (
    (r"математик|алгебр|геометр", r"математик|алгебр|геометр"),
    (r"русск", r"русск"), (r"литератур", r"литератур"), (r"английск", r"английск"),
    (r"истори", r"истори"), (r"географи", r"географи"), (r"биологи", r"биологи"),
    (r"музык", r"музык"), (r"рисован|\bизо\b", r"изобразительн|\bизо\b"),
    (r"технологи|\bтруд", r"технологи|\bтруд"), (r"физкультур", r"физкультур|физическ"),
    (r"информатик", r"информатик"), (r"физик", r"физик"), (r"хими", r"хими"),
)


def diary_intent(text):
    text = text.casefold()
    if re.search(r"что (?:нам |мне )?задали|(?:какая|покажи) домашка|покажи домашн|^домашк[ау](?:\s|$)", text):
        return "homework"
    if re.search(r"какие (?:у меня )?оценки|покажи оценки|^оценки(?:\s|$)", text):
        return "grades"
    if re.search(r"(?:(?:покажи|какое)\s+)?расписание (?:на |уроков)|какие (?:у меня )?уроки|^расписание$", text):
        return "schedule"
    return None


def diary_selection(provider, argument):
    argument = argument.casefold()
    explicit = re.search(r"\b\d{4}-\d{2}-\d{2}\b", argument)
    target = None
    if explicit:
        target = date.fromisoformat(explicit[0])
    elif "послезавтра" in argument:
        target = school_today() + timedelta(days=2)
    elif "завтра" in argument:
        target = school_today() + timedelta(days=1)
    elif "сегодня" in argument:
        target = school_today()
    elif "вчера" in argument:
        target = school_today() - timedelta(days=1)

    subject = next((pattern for query, pattern in SUBJECT_FILTERS if re.search(query, argument)), None)
    return (monday(target) if target else provider.default_week()), target, subject


def diary_text(provider, view, argument):
    start, target, subject = diary_selection(provider, argument)
    lessons = provider.week(start)
    heading = f"{provider.label} · {target:%d.%m.%Y}" if target else f"{provider.label} · неделя с {start:%d.%m.%Y}"
    if lessons is None:
        note = " Открой /diary без даты для примера." if not provider.live else ""
        return heading, ["За этот период данных нет." + note]

    if view == "subjects":
        seen = {}
        for lesson in lessons:
            if lesson.subject:
                seen.setdefault(lesson.subject.casefold(), lesson.subject)
        return (f"{provider.label} · предметы за неделю с {start:%d.%m.%Y}",
                sorted(seen.values(), key=str.casefold) or ["На этой неделе предметов в расписании нет."])

    lines = []
    for lesson in lessons:
        if target and view != "homework" and lesson.day != target:
            continue
        if subject and not re.search(subject, lesson.subject.casefold()):
            continue
        if view == "schedule":
            lines.append(f"{lesson.day:%d.%m} {lesson.time} · {lesson.subject}")
            continue
        for item in lesson.assignments:
            if (view == "homework" and not item.homework) or (view == "grades" and not item.grade):
                continue
            day = (item.due or lesson.day) if view == "homework" else lesson.day
            if target and day != target:
                continue
            value = " · ".join(filter(None, (item.text, f"Оценка {item.grade}" if item.grade else "",
                                              "Задолженность" if item.overdue else "")))
            if value:
                lines.append(f"{day:%d.%m} · {lesson.subject} — {value}")

    if not lines:
        return heading, [{"overview": "Записей нет.", "schedule": "Уроков нет.",
                          "homework": "Домашних заданий нет.", "grades": "Оценок нет."}[view]]
    return heading, lines


def diary_messages(heading, lines):
    message = heading
    for line in lines:
        if len(message) + len(line) + 3 > 1750:
            yield message
            message = heading
        message += f"\n• {line}"
    yield message
