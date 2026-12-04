import re
from pathlib import Path
from urllib.parse import urlencode


GUIDE_VIDEO = Path(__file__).with_name("media") / "family-guide.mp4"
INVITE_CODE = re.compile(r"[0-9A-Fa-f]{12}")
GRADE_TEXT = re.compile(r"(1[01]|[1-9])(?:\s*класс)?[.!]?", re.IGNORECASE)
WELCOME = (
    "Привет, я Уруй! Помогаю понять темы, разобрать ошибки и собрать дела на день.\n\n"
    "Выбери свою роль. Родитель сможет открыть школьный дневник и пригласить ребёнка."
)
GUIDE_TEXT = (
    "Уруй за минуту\n\n"
    "Родителю: выберите «Я родитель», откройте школьный дневник или пропустите этот шаг. "
    "Пригласите ребёнка. Чтобы дать поручение, напишите /assign Собрать рюкзак. "
    "Подтверждение — /confirm_task номер.\n\n"
    "Школьнику: открой приглашение, укажи класс и напиши «Объясни дроби». "
    "Уруй объяснит тему и задаст контрольные вопросы. После проверки родителю придёт отчёт. "
    "История открывается командой /reports, подробности — /reports номер.\n\n"
    "Поручения — /tasks, план на сегодня — /today, календарь — /calendar, погода — /weather.\n\n"
    "Снова посмотреть инструкцию можно командой /guide."
)


def bot_handle(value):
    name = value.strip().removeprefix("@") if isinstance(value, str) else ""
    return name if re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{4,31}", name) else ""


def start_link(username, action):
    return f"https://t.me/{username}?start={action}" if username else None


def share_link(url):
    return "https://t.me/share/url?" + urlencode({"url": url, "text": "Приглашение в Уруй.Учёбу"})


def button(text, action):
    return {"text": text, "callback_data": "onboard:" + action}


def keyboard(*rows):
    return {"inline_keyboard": list(rows)}


WELCOME_KEYS = keyboard([button("Я родитель", "parent"), button("Я школьник", "child")],
                        [button("Как это работает", "guide")])
GUIDE_KEYS = keyboard([button("Смотреть видеогайд", "guide")])
RETURN_KEYS = keyboard([button("Вернулся из дневника", "diary_return")],
                       [button("Пропустить пока", "diary_demo")])
READY_KEYS = keyboard([button("Пригласить ребёнка", "invite")], [button("Смотреть видеогайд", "guide")])
