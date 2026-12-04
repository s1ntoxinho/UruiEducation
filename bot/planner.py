"""Persistent calendars, shopping, recurrence and personal morning deliveries."""
import re
from datetime import datetime, timedelta

from weather_service import locate, weather_text
from .diary import DiaryError, monday
from .calendar_link import SCHEMA as LINK_SCHEMA, issue
from .family import plan_date, positive_id
from .onboarding import keyboard



TOOLS = {
    "today": "сводка на сегодня или завтра, аргумент завтра или пусто",
    "events": "события: сегодня|завтра|неделя|ГГГГ-ММ-ДД и необязательно школа или семья через пробел",
    "event": "создать событие: школа|семья ГГГГ-ММ-ДД ЧЧ:ММ название",
    "move": "перенести событие по номеру: ID ГГГГ-ММ-ДД ЧЧ:ММ. Неизвестную дату или время обозначь знаком ?",
    "move_named": "перенести событие по названию: ГГГГ-ММ-ДД ЧЧ:ММ название. Неизвестную дату или время обозначь знаком ?",
    "remove_event": "отменить событие: ID",
    "shopping": "общий список покупок: пусто для чтения, + название, куплено ID или удалить ID",
    "weather": "погода и одежда: сегодня или завтра",
    "city": "изменить город ребёнка: название (родитель)",
    "alarm": "личный будильник: ЧЧ:ММ или ГГГГ-ММ-ДД ЧЧ:ММ, затем необязательное название",
    "child_alarm": "родитель ставит будильник ребёнку: необязательный #ID ребёнка, дата ГГГГ-ММ-ДД при необходимости, ЧЧ:ММ и необязательное название",
    "morning": "утренняя сводка ежедневно: ЧЧ:ММ или off",
    "repeat": "поручение родителя: дни ЧЧ:ММ ГГГГ-ММ-ДД описание; дни = ежедневно или пн,ср,пт",
    "series": "серии поручений: пусто для списка, стоп ID, пропуск ID ГГГГ-ММ-ДД или изменить ID дни ЧЧ:ММ",
}
SCHEMA = """
CREATE TABLE IF NOT EXISTS planner_clarification(sender INTEGER PRIMARY KEY, request TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS task_deadlines(task INTEGER PRIMARY KEY, due TEXT NOT NULL, warned INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS planner_city(child INTEGER PRIMARY KEY, city TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS planner_events(id INTEGER PRIMARY KEY AUTOINCREMENT, child INTEGER NOT NULL,
 family INTEGER NOT NULL, calendar TEXT NOT NULL, author INTEGER NOT NULL, day TEXT NOT NULL, clock TEXT NOT NULL,
 title TEXT NOT NULL, version INTEGER NOT NULL DEFAULT 0, warned INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS event_requests(id INTEGER PRIMARY KEY AUTOINCREMENT, event INTEGER NOT NULL UNIQUE,
 version INTEGER NOT NULL, day TEXT, clock TEXT, requester INTEGER);
CREATE TABLE IF NOT EXISTS event_move_drafts(sender INTEGER PRIMARY KEY, event INTEGER NOT NULL,
 version INTEGER NOT NULL, day TEXT, clock TEXT, expires INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS groceries(id INTEGER PRIMARY KEY AUTOINCREMENT, family INTEGER NOT NULL, title TEXT NOT NULL, bought INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS purchase_history(item INTEGER PRIMARY KEY, family INTEGER NOT NULL, buyer INTEGER NOT NULL,
 title TEXT NOT NULL, bought_at TEXT NOT NULL, reviewed_at TEXT, comment TEXT);
CREATE TABLE IF NOT EXISTS planner_alarm(id INTEGER PRIMARY KEY, recipient INTEGER NOT NULL, due TEXT NOT NULL, title TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS morning_schedule(recipient INTEGER NOT NULL, child INTEGER NOT NULL, clock TEXT NOT NULL, last_day TEXT,
 PRIMARY KEY(recipient,child));
CREATE TABLE IF NOT EXISTS task_series(id INTEGER PRIMARY KEY AUTOINCREMENT, child INTEGER NOT NULL, days TEXT NOT NULL,
 clock TEXT NOT NULL, start TEXT NOT NULL, title TEXT NOT NULL, active INTEGER NOT NULL DEFAULT 1);

"""


MOVE_DATE = r"[0-9]{4}-[0-9]{2}-[0-9]{2}|сегодня|завтра|послезавтра"
MOVE_TIME = r"[0-9]{1,2}:[0-9]{2}"
EVENT_DECISION = re.compile(r"event:(approve|decline):([1-9][0-9]{0,18})")
WEEKDAYS = ("пн", "вт", "ср", "чт", "пт", "сб", "вс")
REPEAT_WEEKDAYS = ("понедельникам", "вторникам", "средам", "четвергам", "пятницам", "субботам", "воскресеньям")

# The demonstration sections: two for every day of the week, the diary supplies the lessons.
DEMO_SECTION_TIMES = ("16:00", "18:00")
DEMO_SECTIONS = (
    ("Волейбол", "Плавание"),
    ("Футбол", "Робототехника"),
    ("Баскетбол", "Шахматы"),
    ("Теннис", "Рисование"),
    ("Волейбол", "Танцы"),
    ("Футбол", "Плавание"),
    ("Баскетбол", "Шахматы"),
)


def parse_days(value):
    days = set(WEEKDAYS if value == "ежедневно" else value.split(","))
    if days.difference(WEEKDAYS):
        raise ValueError("Укажите дни, например пн,ср или ежедневно.")
    return ",".join(str(index) for index, day in enumerate(WEEKDAYS) if day in days)


def clock(value):
    if not re.fullmatch(r"(?:[01]?\d|2[0-3]):[0-5]\d", value):
        raise ValueError("Укажите время в формате ЧЧ:ММ.")
    return value.zfill(5)


ALARM_INSTRUCTION = re.compile(
    r"(?:поставь(?:те)?|заведи(?:те)?|установи(?:те)?)\s+"
    r"(?:(?:мне|реб[её]нку|сыну|дочери)\s+)?будильник"
    r"(?:\s+(?:реб[её]нку|сыну|дочери))?"
    r"(?:\s+(?:(?:сегодня|завтра)\s+)?(?:на|в)\s+[0-9]{1,2}:[0-9]{2})?",
    re.IGNORECASE,
)


def alarm_title(label):
    if not label.strip() or ALARM_INSTRUCTION.fullmatch(label.strip().rstrip(".!? ")):
        return "Подъём"
    return label.strip()


def title(value):
    if not 1 <= len(value.strip()) <= 200:
        raise ValueError("Укажите название от 1 до 200 символов.")
    return value.strip()


class Planner:
    def __init__(self, bot):
        self.bot = bot
        self.store = bot.store
        self.db = self.store.db
        self.db.executescript(SCHEMA + LINK_SCHEMA)
        columns = {column["name"] for column in self.db.execute("PRAGMA table_info(event_requests)")}
        if "requester" not in columns:
            with self.db:
                self.db.execute("ALTER TABLE event_requests ADD COLUMN requester INTEGER")

    def seed_demo_week(self, child, family):
        """Fills an empty calendar with the demonstration sections for the week.

        Lessons come from the diary, so only the two daily sections are stored here.
        """
        if self.db.execute("SELECT 1 FROM planner_events WHERE child=? LIMIT 1", (child,)).fetchone():
            return 0
        today = self.bot.family.now().date()
        rows = []
        for offset in range(7):
            day = (today + timedelta(days=offset)).isoformat()
            for when, name in zip(DEMO_SECTION_TIMES, DEMO_SECTIONS[offset]):
                rows.append((child, family, "семья", child, day, when, name))
        with self.db:
            self.db.executemany(
                "INSERT INTO planner_events(child,family,calendar,author,day,clock,title) VALUES (?,?,?,?,?,?,?)",
                rows)
        return len(rows)

    def run(self, profile, action, argument, *, narrate=False):
        sender = profile["chat_id"]
        parent = profile["role"] == "parent"
        family = sender if parent else profile["parent_id"]
        try:
            if action == "shopping":
                result = self.shopping(family, argument, profile)
            elif action == "purchase_confirm":
                if not parent:
                    raise ValueError("Покупку подтверждает родитель.")
                num, _, note = argument.partition(" ")
                if len(note)>300:
                    raise ValueError("Комментарий должен быть короче 300 символов.")
                row = self.db.execute("""UPDATE purchase_history SET reviewed_at=?,comment=?
                    WHERE family=? AND item=? AND reviewed_at IS NULL AND buyer!=family RETURNING buyer,title""",
                    (self.bot.family.now().isoformat(),note,family,positive_id(num,"/purchase_confirm 1"))).fetchone()
                if not row:
                    raise ValueError("Покупка для подтверждения не найдена.")
                self.store.enqueue(row["buyer"], f"Родитель отозвался о покупке «{row['title']}». {note}", family_id=family)
                result = "Покупка подтверждена."
            elif action == "alarm":
                result = self.alarm(sender, argument)
            elif action == "child_alarm":
                if not parent:
                    raise ValueError("Будильник ребёнку может поставить связанный родитель. Для себя используй /alarm.")
                child, arg = self.bot.family.child(profile, argument, example="/child_alarm")
                result = self.alarm(child["chat_id"], arg, child_name=child["first_name"])
            elif action == "approve":
                result = self.approve(profile, argument)
            else:
                child, arg = self.bot.family.child(profile, argument)
                result = self.for_child(profile, child, family, action, arg)
            if result:
                if narrate and action == "weather" and "недоступен" not in result:
                    from .clients import ApiError
                    try:
                        answer = self.bot.model.complete(
                            'Сформулируй короткий совет школьнику по погоде. Используй только facts. Верни JSON {"answer":"совет"}.',
                            {"facts": result})
                        if isinstance(answer, dict) and isinstance(answer.get("answer"), str):
                            result += "\n" + answer["answer"][:300]
                    except ApiError:
                        result += "\nДополнительный совет модели сейчас недоступен."
                self.store.enqueue(sender, result)
        except (ValueError, DiaryError) as error:
            self.store.enqueue(sender, str(error))

    def shopping(self, family, arg, profile):
        if arg.startswith("+"):
            self.db.execute("INSERT INTO groceries(family,title) VALUES (?,?)", (family, title(arg[1:])))
        elif arg:
            op, _, raw = arg.partition(" ")
            item = positive_id(raw, "/shopping куплено 1")
            if op == "куплено":
                row = self.db.execute("UPDATE groceries SET bought=1 WHERE id=? AND family=? AND bought=0 RETURNING title", (item, family)).fetchone()
            elif op == "удалить":
                row = self.db.execute("DELETE FROM groceries WHERE id=? AND family=? RETURNING title", (item, family)).fetchone()
            else:
                raise ValueError("Используйте /shopping + молоко, /shopping куплено 1 или /shopping удалить 1.")
            if not row:
                raise ValueError("Такого доступного пункта нет.")
            if op == "куплено":
                self.db.execute("INSERT INTO purchase_history(item,family,buyer,title,bought_at) VALUES (?,?,?,?,?)",
                                (item,family,profile["chat_id"],row[0],self.bot.family.now().isoformat()))
                if profile["role"] == "child":
                    self.store.enqueue(family, f"Куплено · {row[0]} · {self.bot.family.now():%H:%M}. "
                                       f"Можно ответить через /purchase_confirm {item} комментарий.", family_id=family)
        rows = self.db.execute("SELECT * FROM groceries WHERE family=? ORDER BY bought,id", (family,))
        return "Список покупок\n" + ("\n".join(f"{'✓' if r['bought'] else '○'} №{r['id']} {r['title']}" for r in rows) or "Пока пусто.")

    def alarm(self, recipient, arg, *, child_name=None):
        parts = arg.split(maxsplit=2)
        now = self.bot.family.now().replace(second=0, microsecond=0)
        if not parts:
            command = "/child_alarm" if child_name is not None else "/alarm"
            raise ValueError(f"Например {command} 07:00 Подъём.")
        day = now.date()
        fixed = "-" in parts[0]
        if fixed:
            day = plan_date(parts.pop(0))
        time_text, _, label = " ".join(parts).partition(" ")
        at = datetime.fromisoformat(f"{day}T{clock(time_text)}").replace(tzinfo=now.tzinfo)
        if at < now:
            if fixed:
                raise ValueError("Выберите будущее время.")
            at += timedelta(days=1)
        name = title(alarm_title(label))
        self.db.execute("INSERT INTO planner_alarm(recipient,due,title) VALUES (?,?,?)",
                        (recipient, at.isoformat(timespec="minutes"), name))
        when = f"{at:%d.%m в %H:%M} по Якутску"
        if child_name is not None:
            self.store.enqueue(recipient, f"Родитель поставил тебе будильник «{name}» на {when}.")
            return f"Будильник установлен. {child_name} получит напоминание {when}."
        return f"Напомню {when}."

    def city(self, child):
        row = self.db.execute("SELECT city FROM planner_city WHERE child=?", (child,)).fetchone()
        return row[0] if row else "Якутск"

    def for_child(self, profile, child, family, action, arg):
        cid, sender = child["chat_id"], profile["chat_id"]
        today = self.bot.family.now().date()
        if action in {"city", "repeat", "series"} and sender != family:
            raise ValueError("Эту настройку меняет родитель.")
        if action == "city":
            if not re.fullmatch(r"[А-Яа-яЁёA-Za-z -]{2,64}", arg):
                raise ValueError("Введите название города.")
            locate(arg)
            self.db.execute("INSERT OR REPLACE INTO planner_city VALUES (?,?)", (cid, arg))
            return f"Город для прогноза — {arg}."
        if action == "link_calendar":
            if arg == "off":
                self.db.execute("DELETE FROM calendar_grants WHERE actor=? AND child=?", (sender,cid))
                return "Доступ приложения отозван."
            token = issue(self.db,sender,cid)
            self.bot.telegram.send(sender, f"Вставьте код в календаре приложения. Он действует один час.\n{token}\nОтозвать доступ: /link_calendar off")
            return None
        if action == "morning":
            if arg == "off":
                self.db.execute("DELETE FROM morning_schedule WHERE recipient=? AND child=?", (sender, cid))
                return "Утренняя сводка выключена в этом чате."
            stamp = clock(arg or "07:00")
            self.db.execute("""INSERT INTO morning_schedule VALUES (?,?,?,NULL) ON CONFLICT(recipient,child)
                DO UPDATE SET clock=excluded.clock""", (sender, cid, stamp))
            return f"Буду присылать утреннюю сводку в этот чат каждый день в {stamp} по Якутску. Отключить — /morning off."
        if action in {"weather", "today", "events"}:
            words = arg.lower().split()
            invalid = [w for w in words if w not in ("сегодня","завтра","неделя","семья","школа") and not re.fullmatch(r"\d{4}-\d{2}-\d{2}",w)]
            if invalid:
                raise ValueError("Выберите сегодня, завтра, неделю или дату ГГГГ-ММ-ДД.")
            day = next((plan_date(w) for w in words if "-" in w), today + timedelta(days="завтра" in words))
            if action == "weather":
                return weather_text(self.city(cid), day)
            self.summary(child, sender, day, action == "today", 7 if "неделя" in words else 1,
                         next((w for w in words if w in ("семья","школа")), None))
            return None
        if action == "event":
            parts = arg.split(maxsplit=3)
            if len(parts) != 4 or parts[0] not in {"школа", "семья"}:
                raise ValueError("Например /event школа 2026-12-05 15:00 Волейбол.")
            cal, day, when, name = parts
            row = self.db.execute("INSERT INTO planner_events(child,family,calendar,author,day,clock,title) VALUES (?,?,?,?,?,?,?) RETURNING id",
                           (cid, family, cal, sender, plan_date(day).isoformat(), clock(when), title(name))).fetchone()
            return f"Событие №{row[0]} добавлено."
        if action in {"move", "move_named", "remove_event"}:
            return self.plan_event_change(profile, cid, family, action, arg, today)
        if action == "repeat":
            parts = arg.split(maxsplit=3)
            if len(parts) != 4:
                raise ValueError("Формат /repeat пн,ср 17:00 ГГГГ-ММ-ДД название.")
            days, when, start, label = parse_days(parts[0]), clock(parts[1]), plan_date(parts[2]), title(parts[3])
            rid = self.db.execute("INSERT INTO task_series(child,days,clock,start,title) VALUES (?,?,?,?,?) RETURNING id",
                                  (cid, days, when, start.isoformat(), label)).fetchone()[0]
            self.materialize(today)
            weekdays = [REPEAT_WEEKDAYS[int(day)] for day in days.split(",")]
            if len(weekdays) == len(WEEKDAYS):
                kind, schedule = "ежедневное", "Каждый день"
            else:
                kind, schedule = "еженедельное", "По " + ", ".join(weekdays)
            self.store.enqueue(cid, f"🔁 Новое {kind} поручение от родителя — {label}\n"
                               f"{schedule} в {when} по Якутску. Начало серии — {start:%d.%m.%Y}.\n"
                               "Поручение на нужный день появится в /tasks.")
            return f"Серия №{rid} создана."
        if action == "deadline":
            if sender != family:
                raise ValueError("Поручение назначает родитель.")
            parts = arg.split(maxsplit=2)
            if len(parts) != 3:
                raise ValueError("Формат /deadline ГГГГ-ММ-ДД ЧЧ:ММ название.")
            day, hm, label = plan_date(parts[0]), clock(parts[1]), title(parts[2])
            due = datetime.fromisoformat(f"{day}T{hm}").replace(tzinfo=self.bot.family.now().tzinfo)
            if due < self.bot.family.now():
                raise ValueError("Срок должен быть в будущем.")
            tid = self.store.family.create_task(cid,label,day.isoformat())
            self.db.execute("INSERT INTO task_deadlines VALUES (?,?,0)", (tid,due.isoformat(timespec="minutes")))
            self.bot.family.notify_new_task(cid, tid, label, due)
            return f"Поручение №{tid} назначено."
        return self.series(cid, arg)

    def plan_event_change(self, profile, child, family, action, argument, today):
        scope = "family=? AND (child=? OR calendar='семья')"
        if action == "move_named":
            parts = argument.split(maxsplit=2)
            if len(parts) != 3:
                raise ValueError("Укажите название события и новую дату или время.")
            day, when, name = parts
            rows = self.db.execute(
                f"SELECT * FROM planner_events WHERE {scope} AND day>=? ORDER BY day,clock,id",
                (family, child, today.isoformat()),
            )
            matches = [row for row in rows if name.casefold() in row["title"].casefold()]
            if len(matches) > 1:
                choices = "\n".join(f"/move {row['id']} {day} {when} · {row['day']} {row['clock']} · {row['title']}"
                                    for row in matches[:5])
                raise ValueError("Нашёл несколько событий. Отправь команду с нужным номером.\n" + choices)
            event = matches[0] if matches else None
        else:
            parts = argument.split()
            if not parts or len(parts) > (3 if action == "move" else 1):
                raise ValueError("Формат /move ID ГГГГ-ММ-ДД ЧЧ:ММ или /remove_event ID.")
            event_id = positive_id(parts[0], "/events")
            event = self.db.execute(f"SELECT * FROM planner_events WHERE {scope} AND id=?",
                                    (family, child, event_id)).fetchone()
            day, when = (parts[1:] + ["?", "?"])[:2]
        if event is None:
            raise ValueError("Событие не найдено. Открой /events, чтобы посмотреть номера событий.")
        sender = profile["chat_id"]
        self.discard_move(sender)
        if action == "remove_event":
            return self.request_event_change(event, sender)
        day = self.move_date(day, today) if day != "?" else None
        when = clock(when) if when != "?" else None
        if day and when:
            return self.request_event_change(event, sender, day, when)
        expiry = int(self.bot.family.now().timestamp()) + 900
        self.db.execute("INSERT INTO event_move_drafts VALUES (?,?,?,?,?,?)",
                        (sender, event["id"], event["version"], day, when, expiry))
        return self.move_question(event["title"], day)

    @staticmethod
    def move_date(value, today):
        offsets = {"сегодня": 0, "завтра": 1, "послезавтра": 2}
        if value in offsets:
            return (today + timedelta(days=offsets[value])).isoformat()
        return plan_date(value).isoformat()

    @staticmethod
    def move_question(name, day):
        if day:
            return f"Во сколько перенести «{name}» на {plan_date(day):%d.%m}? Например, в 17:00."
        return f"На какой день перенести «{name}»? Напиши «завтра» или укажи дату в формате ГГГГ-ММ-ДД."

    def discard_move(self, sender):
        return self.db.execute("DELETE FROM event_move_drafts WHERE sender=?", (sender,)).rowcount > 0

    def continue_move(self, profile, text):
        sender = profile["chat_id"]
        draft = self.db.execute("SELECT * FROM event_move_drafts WHERE sender=?", (sender,)).fetchone()
        if not draft:
            return False
        reply = text.casefold().strip().rstrip(".!?").strip()
        match = re.fullmatch(
            rf"(?:на )?(?P<day>{MOVE_DATE})(?:\s+(?:в\s+)?(?P<time>{MOVE_TIME}))?"
            rf"|(?:на |в )?(?P<only_time>{MOVE_TIME})", reply,
        )
        if not match:
            self.discard_move(sender)
            return False
        now = self.bot.family.now()
        parent = profile["role"] == "parent"
        family = sender if parent else profile["parent_id"]
        event = self.db.execute("""SELECT * FROM planner_events WHERE id=? AND version=? AND family=?
            AND (? OR child=? OR calendar='семья')""",
            (draft["event"], draft["version"], family, parent, sender)).fetchone()
        if not event or draft["expires"] <= int(now.timestamp()):
            self.discard_move(sender)
            self.store.enqueue(sender, "Запрос на перенос устарел. Выбери событие заново через /events.")
            return True
        try:
            day = self.move_date(match["day"], now.date()) if match["day"] else draft["day"]
            time_reply = match["time"] or match["only_time"]
            when = clock(time_reply) if time_reply else draft["clock"]
        except ValueError as error:
            self.store.enqueue(sender, str(error))
            return True
        if day and when:
            self.discard_move(sender)
            result = self.request_event_change(event, sender, day, when)
        else:
            self.db.execute("UPDATE event_move_drafts SET day=?,clock=? WHERE sender=?", (day, when, sender))
            result = self.move_question(event["title"], day)
        self.store.enqueue(sender, result)
        return True

    def request_event_change(self, event, sender, day=None, when=None):
        event_id, family = event["id"], event["family"]
        if sender == family or sender == event["author"]:
            self.change_event(event_id, day, when)
            return "Событие перенесено." if day else "Событие отменено."
        self.db.execute("DELETE FROM event_requests WHERE event=?", (event_id,))
        request_id = self.db.execute(
            "INSERT INTO event_requests(event,version,day,clock,requester) VALUES (?,?,?,?,?) RETURNING id",
            (event_id, event["version"], day, when, sender),
        ).fetchone()[0]
        change = f"перенести на {plan_date(day):%d.%m.%Y} в {when}" if day else "отменить"
        self.store.enqueue(
            family, f"Ребёнок просит {change} «{event['title']}».\n"
                    f"Можно также ответить командой /approve {request_id} или /approve {request_id} нет.",
            reply_markup=keyboard([
                {"text": "Подтвердить", "callback_data": f"event:approve:{request_id}"},
                {"text": "Отклонить", "callback_data": f"event:decline:{request_id}"},
            ]),
        )
        return "Запрос отправлен родителю. Сообщу, когда он ответит."

    def change_event(self, eid, day, when):
        if day:
            self.db.execute("UPDATE planner_events SET day=?,clock=?,version=version+1,warned=0 WHERE id=?", (day,when,eid))
        else:
            self.db.execute("DELETE FROM planner_events WHERE id=?", (eid,))
        self.db.execute("DELETE FROM event_requests WHERE event=?", (eid,))

    def approve(self, profile, arg):
        if profile["role"] != "parent":
            raise ValueError("Подтверждает родитель.")
        family = profile["chat_id"]
        number, _, decision = arg.partition(" ")
        if decision not in ("", "нет"):
            raise ValueError("Укажите номер запроса и при отказе слово нет.")
        row = self.db.execute("""DELETE FROM event_requests WHERE id=? AND EXISTS (
            SELECT 1 FROM planner_events WHERE id=event_requests.event AND family=?
                AND version=event_requests.version
        ) RETURNING *""", (positive_id(number, "/approve 1"), family)).fetchone()
        if not row:
            raise ValueError("Актуальный запрос не найден.")
        event = self.db.execute("SELECT title FROM planner_events WHERE id=?", (row["event"],)).fetchone()
        name = event["title"]
        if decision == "нет":
            result = "Запрос отклонён."
            notice = f"Родитель отклонил изменение события «{name}»."
        else:
            self.change_event(row["event"], row["day"], row["clock"])
            result = "Изменение календаря подтверждено."
            if row["day"]:
                notice = f"Родитель подтвердил перенос «{name}» на {plan_date(row['day']):%d.%m.%Y} в {row['clock']}."
            else:
                notice = f"Родитель подтвердил отмену события «{name}»."
        recipient = self.store.profile(row["requester"]) if row["requester"] is not None else None
        if recipient and recipient["role"] == "child" and recipient["parent_id"] == family:
            self.store.enqueue(recipient["chat_id"], notice)
        return result

    def series(self, cid, arg):
        if not arg:
            rows = self.db.execute("SELECT id,title,clock FROM task_series WHERE child=? AND active=1", (cid,))
            return "\n".join(f"№{r[0]} {r[2]} {r[1]}" for r in rows) or "Активных серий нет."
        parts = arg.split()
        if len(parts) < 2:
            raise ValueError("Укажите действие и номер серии.")
        rid = positive_id(parts[1], "/series стоп 1")
        if not self.db.execute("SELECT id FROM task_series WHERE id=? AND child=? AND active=1",(rid,cid)).fetchone():
            raise ValueError("Серия не найдена.")
        if parts[0] == "стоп" and len(parts)==2:
            self.db.execute("UPDATE task_series SET active=0 WHERE id=?", (rid,))
        elif parts[0] == "изменить" and len(parts)==4:
            self.db.execute("UPDATE task_series SET days=?,clock=? WHERE id=?", (parse_days(parts[2]),clock(parts[3]),rid))
        elif parts[0] == "пропуск" and len(parts)==3:
            day = plan_date(parts[2]).isoformat()
            self.db.execute("INSERT OR IGNORE INTO occurrences(series,day) VALUES (?,?)", (rid,day))
            row = self.db.execute("SELECT task FROM occurrences WHERE series=? AND day=?", (rid,day)).fetchone()
            self.db.execute("DELETE FROM family_tasks WHERE id=? AND status='open'", (row[0],))
        else:
            raise ValueError("Формат /series стоп ID, /series пропуск ID ГГГГ-ММ-ДД или /series изменить ID пн,ср ЧЧ:ММ.")
        return "Настройки серии обновлены."

    def materialize(self, day):
        for r in self.db.execute("SELECT * FROM task_series WHERE active=1 AND start<=?", (day.isoformat(),)):
            if str(day.weekday()) not in r["days"].split(","):
                continue
            if self.db.execute("INSERT OR IGNORE INTO occurrences(series,day) VALUES (?,?)",(r["id"],day.isoformat())).rowcount:
                tid = self.store.family.create_task(r["child"],r["title"],day.isoformat())
                self.db.execute("UPDATE occurrences SET task=? WHERE series=? AND day=?", (tid,r["id"],day.isoformat()))

    def summary(self, child, recipient, day, brief, length=1, calendar=None):
        cid = child["chat_id"]
        end = day + timedelta(days=length-1)
        rows = self.db.execute("""SELECT * FROM planner_events WHERE family=? AND (child=? OR calendar='семья')
           AND day BETWEEN ? AND ? AND (? IS NULL OR calendar=?)""",
           (child["parent_id"],cid,day.isoformat(),end.isoformat(),calendar,calendar))
        items = [(r["day"],r["clock"],f"{r['calendar']} · {r['title']} №{r['id']}") for r in rows]
        heading = f"{'Доброе утро' if brief else 'Расписание'} · {child['first_name']} · {day:%d.%m}"
        homework = []
        if calendar != "семья":
            try:
                source = day
                if not self.bot.diary.live:
                    example = self.bot.diary.example_day(child["grade"])
                    if not example:
                        raise ValueError("Нет демопримера для класса.")
                    source = monday(example) + timedelta(days=day.weekday())
                    heading += f"\nУроки · демопример с {source:%d.%m.%Y}"
                weeks = {monday(source), monday(source + timedelta(days=length-1))}
                for start in sorted(weeks):
                    for lesson in self.bot.family.read_week(child, start):
                        stamp = day + (lesson.day-source)
                        if day <= stamp <= end:
                            items.append((stamp.isoformat(), lesson.time, f"школа · {lesson.subject}"))
                            if brief:
                                homework.extend(f"{lesson.subject}: {a.text}" for a in lesson.assignments if a.homework and a.text)
            except (DiaryError, ValueError):
                heading += "\nРасписание дневника недоступно."
        lines = [heading] + [f"{d[5:]} {t} · {label}" for d,t,label in sorted(items)]
        if not items:
            lines.append("В календарях нет записей.")
        if brief:
            tasks = self.db.execute("""SELECT title FROM family_tasks WHERE child_id=? AND status='open'
                AND (due_day IS NULL OR due_day<=?) ORDER BY due_day,id""", (cid,day.isoformat()))
            lines.append("Поручения · " + ("; ".join(r["title"] for r in tasks) or "свободно"))
            lines.extend("ДЗ · " + task for task in homework)
            lines.append(weather_text(self.city(cid), day))
        from .diary_commands import diary_messages
        return self.bot.deliver_diary(recipient, diary_messages(lines[0], lines[1:]))

    def tick(self):
        now = self.bot.family.now()
        day = now.date().isoformat()
        hm = now.strftime("%H:%M")
        with self.db:
            self.materialize(now.date())
            for r in self.db.execute("""SELECT d.task,t.child_id,t.title FROM task_deadlines d JOIN family_tasks t ON t.id=d.task
                    WHERE d.due<=? AND d.warned=0 AND t.status='open'""",(now.isoformat(timespec="minutes"),)).fetchall():
                self.store.enqueue(r["child_id"],f"Пора выполнить «{r['title']}». /done {r['task']}")
                self.db.execute("UPDATE task_deadlines SET warned=1 WHERE task=?", (r["task"],))
            for r in self.db.execute("SELECT * FROM planner_alarm WHERE due<=?", (now.isoformat(timespec="minutes"),)).fetchall():
                self.store.enqueue(r["recipient"], "⏰ " + alarm_title(r["title"]))
                self.db.execute("DELETE FROM planner_alarm WHERE id=?", (r["id"],))
            for r in self.db.execute("""SELECT s.*,o.task FROM task_series s JOIN occurrences o ON o.series=s.id
               JOIN family_tasks t ON t.id=o.task WHERE o.day=? AND o.notified=0 AND s.active=1 AND s.clock<=? AND t.status='open'""",(day,hm)).fetchall():
                self.store.enqueue(r["child"],f"Пора выполнить «{r['title']}». /done {r['task']}")
                self.db.execute("UPDATE occurrences SET notified=1 WHERE task=?", (r["task"],))
            for r in self.db.execute("SELECT * FROM planner_events WHERE warned=0 AND clock!='' AND (day||'T'||clock) BETWEEN ? AND ?",
                      (now.strftime("%Y-%m-%dT%H:%M"), (now+timedelta(minutes=30)).strftime("%Y-%m-%dT%H:%M"))).fetchall():
                self.store.enqueue(r["child"],f"В {r['clock']} · {r['title']} · {r['calendar']}")
                self.db.execute("UPDATE planner_events SET warned=1 WHERE id=?", (r["id"],))
            for r in self.db.execute("""SELECT * FROM morning_schedule WHERE clock<=? AND (last_day IS NULL OR last_day!=?)
                    AND substr(clock,1,2)=?""",(hm,day,hm[:2])).fetchall():
                child = self.store.profile(r["child"])
                if child and r["recipient"] in (child["parent_id"],child["chat_id"]):
                    if not self.summary(child,r["recipient"],now.date(),True):
                        continue
                self.db.execute("UPDATE morning_schedule SET last_day=? WHERE recipient=? AND child=?",(day,r["recipient"],r["child"]))

