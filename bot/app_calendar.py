"""Let the study chat change the app calendar: add, move and cancel events by request."""
import re
from datetime import date, timedelta

from .clients import ApiError

CHANGE = re.compile(
    r"(?i)\b(?:добав\w*|созда\w*|запиш\w*|запис\w*|внес\w*|постав\w*|включ\w*|"
    r"перенес\w*|перенос\w*|сдвин\w*|перестав\w*|"
    r"удал\w*|убер\w*|отмен\w*|убери\w*)")
EVENT = re.compile(
    r"(?i)событ|календар|урок|занят|трениров|секци|кружок|матч|олимпиад|экзамен|план")
WHEN = re.compile(
    r"(?i)\b(?:сегодня|завтра|послезавтра|понедельник\w*|вторник\w*|сред\w*|четверг\w*|пятниц\w*|"
    r"суббот\w*|воскресень\w*|пн|вт|ср|чт|пт|сб|вс)\b"
    r"|\b\d{1,2}[:.]\d{2}\b|\b\d{4}-\d{2}-\d{2}\b"
    r"|\b\d{1,2}\s+(?:января|февраля|марта|апреля|мая|июня|июля|августа|сентября|октября|ноября|декабря)\b")
PROMPT = """Ты планировщик календаря школьника. Разбери просьбу и верни JSON
{"action":"add|move|remove|none","title":"название","date":"ГГГГ-ММ-ДД","time":"ЧЧ:ММ","from":"ГГГГ-ММ-ДД","source":"school|family"}
Правила:
- add — новое событие, нужны title, date и time.
- move — перенос события из списка events; title возьми из списка, from — его текущая дата, date и time — новые.
- remove — отмена события из списка; title возьми из списка, date — его дата.
- none — просьба не про изменение календаря или данных не хватает.
Сегодня {today}. Завтра — следующий день. Даты только в будущем, не дальше месяца.
Название события — короткое, как в календаре. Источник school — уроки, family — секции и семейные дела.
"""

MAX_TITLE = 70
HORIZON = 60


def is_change_request(text):
    return bool(CHANGE.search(text) and (EVENT.search(text) or WHEN.search(text)))


def _day_word(day, today):
    delta = (day - today).days
    return {0: "сегодня", 1: "завтра", -1: "вчера"}.get(delta, day.strftime("%d.%m"))


def _event(calendar, title):
    wanted = title.casefold().strip()
    if not wanted:
        return None
    matches = [item for item in calendar if wanted in item["title"].casefold()
               or item["title"].casefold() in wanted]
    return matches[0] if len(matches) == 1 else None


def plan_change(model, request, calendar, today):
    """Returns (answer, change) for the app, or None when the request is not a calendar change."""
    try:
        decision = model.complete(PROMPT.replace("{today}", today.isoformat()),
                                  {"request": request, "events": list(calendar)[:60]})
    except ApiError:
        return None
    if not isinstance(decision, dict):
        return None
    action = decision.get("action")
    title = decision.get("title")
    if action not in {"add", "move", "remove"} or not isinstance(title, str):
        return None
    title = " ".join(title.split())[:MAX_TITLE]
    if not title:
        return None
    if action == "add":
        try:
            day = date.fromisoformat(str(decision.get("date")))
        except ValueError:
            return None
        when = str(decision.get("time") or "")
        if not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", when) or not today <= day <= today + timedelta(days=HORIZON):
            return None
        source = "school" if decision.get("source") == "school" else "family"
        return (f"Добавил в календарь: «{title}», {_day_word(day, today)} в {when}.",
                {"action": "add", "title": title, "date": day.isoformat(), "time": when, "source": source})
    event = _event(calendar, title)
    if event is None:
        return None
    if action == "move":
        try:
            day = date.fromisoformat(str(decision.get("date")))
        except ValueError:
            return None
        when = str(decision.get("time") or "")
        if not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", when) or not today <= day <= today + timedelta(days=HORIZON):
            return None
        return (f"Перенёс «{event['title']}» на {_day_word(day, today)} в {when}.",
                {"action": "move", "title": event["title"], "date": day.isoformat(), "time": when,
                 "from": event["date"]})
    return (f"Убрал «{event['title']}» из календаря на {_day_word(date.fromisoformat(event['date']), today)}.",
            {"action": "remove", "title": event["title"], "date": event["date"]})
