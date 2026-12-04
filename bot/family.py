import json
import re
from datetime import date, datetime, timedelta
from functools import cached_property
from pathlib import Path

from .diary import DiaryError, SCHOOL_TZ, monday
from .diary_commands import diary_messages
from .family_plan import clock_time, day_homework, study_plan
from .reward_card import PAGE_SIZE, prize_card, scale_card, topic_card
from .onboarding import keyboard


GIFT_ACTION = re.compile(r"gift:([1-9][0-9]{0,18}):([1-6])")
GIFT_DRAFT_ACTION = re.compile(r"gift-draft:(add|undo|send):([1-9][0-9]{0,18}):([0-9]{1,12})")


PARENT_ACTIONS = {
    "/family": "menu", "/day": "day", "/daily": "daily", "/with_child": "with_child",
    "/ai_help": "ai_help", "/topics": "show_topics", "/test_plan": "test_plan", "/tests": "tests",
    "/test_cancel": "test_cancel", "/give_task": "give_task", "/assign": "assign", "/tasks": "tasks",
    "/comment_task": "comment_task", "/confirm_task": "review_task", "/confirm": "review_task",
    "/goal": "goal", "/goal_suggest": "goal_suggest",
    "/gifts": "gifts", "/gifts_cancel": "gifts_cancel",
    "/progress": "progress", "/rewarded": "rewarded", "/goal_cancel": "goal_cancel", "/topic_ready": "topic_ready",
}
CHILD_ACTIONS = {
    "/day": "day", "/help_today": "help_today", "/topics": "show_topics", "/tests": "tests",
    "/take_test": "take_test", "/tasks": "tasks", "/done": "done", "/progress": "progress",
    "/practice": "practice", "/gifts": "gifts", "/gift_choose": "gift_choose",
}
FAMILY_COMMANDS = PARENT_ACTIONS.keys() | CHILD_ACTIONS.keys()
CURRICULUM = Path(__file__).resolve().parent.parent / "knowledge" / "diary_curriculum.json"


def completion_subject(text):
    phrase = text.rstrip(" .!?")
    explicit = re.fullmatch(r"(?:сделал(?:а|и)?|выполнил(?:а|и)?)\s*[:—-]\s*(.+)", phrase, re.IGNORECASE)
    if explicit:
        return explicit[1].strip()
    homework = re.fullmatch(
        r"((?:домашк[ау]|домашнее задание|дз)\b.*?)\s+(?:готов[оа]|сделан[оа]|выполнен[оа])",
        phrase, re.IGNORECASE,
    )
    return homework[1].strip() if homework else None


def task_match_key(text):
    key = topic_key(text)
    key = re.sub(r"^(?:сделай|сделать|выполни|выполнить)\s+", "", key)
    return re.sub(r"\b(?:дз|домашк[ау]|домашнее задание)\b", "домашка", key)


def school_now():
    return datetime.now(SCHOOL_TZ)


def topic_key(topic):
    return " ".join(re.findall(r"\w+", topic.casefold().replace("ё", "е")))


def topics_in_catalog(catalog, grade):
    for subject in catalog:
        for label, _material in subject.get(str(grade), []):
            yield label, subject["name"]


def match_catalog_topic(topics, subject, text):
    clean = topic_key(text)
    return next((label for label, name in topics
                 if topic_key(name) == topic_key(subject) and topic_key(label) in clean), None)


def topics_from_past_weeks(topics, weeks, today):
    known = dict.fromkeys(
        (topic, lesson.subject) for lessons in weeks for lesson in reversed(lessons) if lesson.day < today
        for item in lesson.assignments if item.homework
        if (topic := match_catalog_topic(topics, lesson.subject, item.text))
    )
    return list(known)[:16]


def positive_id(value, example):
    if not re.fullmatch(r"[1-9]\d{0,17}", value):
        raise ValueError(f"Укажи номер, например {example}.")
    return int(value)


def plan_date(value):
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        raise ValueError("Укажите дату в формате ГГГГ-ММ-ДД.")
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise ValueError("Проверьте дату. Такого дня нет в календаре.") from None


def at_text(value):
    return datetime.fromisoformat(value).strftime("%d.%m.%Y в %H:%M")


class FamilyWorkflow:
    def __init__(self, store, diary, authorize_diary, deliver_diary, start_check, now=school_now):
        self.store = store
        self.data = store.family
        self.diary = diary
        self.authorize_diary = authorize_diary
        self.deliver_diary = deliver_diary
        self.start_check = start_check
        self.now = now

    @cached_property
    def curriculum(self):
        return json.loads(CURRICULUM.read_text(encoding="utf-8"))["subjects"]

    def child(self, profile, argument, *, example="/day"):
        if profile["role"] == "child":
            return profile, argument
        child_id = None
        if argument.startswith("#"):
            selector, _, argument = argument.partition(" ")
            child_id = positive_id(selector[1:], "#123")
        children = self.data.children(profile["chat_id"])
        if child_id is not None:
            selected = next((child for child in children if child["chat_id"] == child_id), None)
            if selected:
                return selected, argument.strip()
            raise ValueError("Ребёнок с таким номером не связан с вашим аккаунтом.")
        if len(children) == 1:
            return children[0], argument
        if not children:
            raise ValueError("Сначала свяжите аккаунт ребёнка через /invite.")
        choices = ", ".join(f"{child['first_name']} #{child['chat_id']}" for child in children)
        raise ValueError(f"Укажите номер ребёнка первым аргументом. Например {example} #{children[0]['chat_id']}. Ваши профили — {choices}.")

    def handle(self, profile, command, argument):
        actions = PARENT_ACTIONS if profile["role"] == "parent" else CHILD_ACTIONS
        action = actions.get(command)
        if action is None:
            self.store.enqueue(profile["chat_id"], "Эту команду использует другой участник семьи.")
            return
        try:
            getattr(self, action)(profile, argument.strip())
        except (ValueError, DiaryError) as error:
            self.store.enqueue(profile["chat_id"], str(error))

    def menu(self, profile, _argument):
        self.store.enqueue(profile["chat_id"], (
            "Семейные дела\n"
            "/day — план домашних заданий\n"
            "/daily 16:00 — присылать план каждый день по Якутску\n"
            "/topics — пройденные темы для проверки\n"
            "/test_plan дата время | тема — назначить проверку\n"
            "/tests — запланированные проверки\n"
            "/give_task текст — назначить поручение\n"
            "/tasks — поручения ребёнка\n"
            "/goal_suggest — предложить цель для награды\n"
            "/progress — шкала прогресса и приз"
        ))

    def read_week(self, child, day):
        self.authorize_diary(child["chat_id"])
        return self.diary.week(monday(day)) or ()

    def plan_source_date(self, child, value):
        today = self.now().date()
        if value:
            return plan_date(value)
        if self.diary.live:
            return today
        example = self.diary.example_day(child["grade"])
        if not example:
            raise ValueError("В демодневнике нет заданий для этого класса. В нём есть примеры для 5 и 6 классов.")
        return example

    def plan_content(self, child, study_day, available_at=None):
        lessons = self.read_week(child, study_day)
        homework = day_homework(lessons, study_day, pending_only=self.diary.live)
        heading = f"Разгрузи день · {child['first_name']} · {study_day:%d.%m.%Y} · {self.diary.label}"
        now = self.now()
        not_before = now.replace(second=0, microsecond=0).time() if self.diary.live and study_day == now.date() else None
        lines = study_plan(lessons, study_day, homework, available_at, not_before)
        return heading, lines or ["На эту дату в дневнике нет домашних заданий."], bool(homework)

    def send_plan(self, child, study_day, recipient):
        heading, lines, has_homework = self.plan_content(child, study_day)
        if has_homework:
            lines.append("Время примерное. Между блоками заложено по 5 минут на перерыв.")
        sent = self.deliver_diary(recipient, diary_messages(heading, lines))
        return has_homework and sent

    def request_parent_plan(self, child, study_day, day):
        if self.send_plan(child, study_day, child["parent_id"]):
            plan = self.data.ensure_plan(child["chat_id"], day.isoformat(), study_day.isoformat())
            if plan["mode"] == "pending":
                self.store.enqueue(child["parent_id"], (
                    "Сможете позаниматься вместе? Отправьте /with_child 18:30 со своим временем. "
                    "Если сегодня удобнее помощь Уруя, выберите /ai_help."
                ))

    def day(self, profile, argument):
        child, argument = self.child(profile, argument)
        study_day = self.plan_source_date(child, argument)
        if profile["role"] == "child":
            self.send_plan(child, study_day, child["chat_id"])
        self.request_parent_plan(child, study_day, self.now().date())

    def daily(self, profile, argument):
        child, argument = self.child(profile, argument)
        if argument.casefold() in {"off", "выкл"}:
            self.data.daily(child["chat_id"], None)
            self.store.enqueue(profile["chat_id"], "Ежедневный план отключён.")
        else:
            clock = clock_time(argument).strftime("%H:%M")
            self.data.daily(child["chat_id"], clock)
            self.store.enqueue(profile["chat_id"], f"Буду проверять домашние задания каждый день в {clock} по Якутску.")

    def current_plan(self, child):
        result = self.data.plan(child["chat_id"], self.now().date().isoformat())
        if not result:
            raise ValueError("План ещё не составлен. Отправьте /day.")
        return result

    def with_child(self, profile, argument):
        child, argument = self.child(profile, argument)
        available_at = clock_time(argument).strftime("%H:%M")
        plan = self.current_plan(child)
        study_day = date.fromisoformat(plan["study_day"])
        heading, lines, _ = self.plan_content(child, study_day, available_at)
        self.data.choose_plan(child["chat_id"], plan["day"], "joint", available_at)
        self.store.enqueue(child["chat_id"], f"Родитель сможет помочь с домашкой с {available_at}. Сверься с новым планом.")
        for recipient in (child["parent_id"], child["chat_id"]):
            self.deliver_diary(recipient, diary_messages(heading, lines))

    def ai_help(self, profile, argument):
        child, _ = self.child(profile, argument)
        plan = self.current_plan(child)
        self.data.choose_plan(child["chat_id"], plan["day"], "ai", None)
        self.store.enqueue(profile["chat_id"], "Предложил ребёнку разобрать домашку с Уруем. После учебной проверки придёт отчёт.")
        self.store.enqueue(child["chat_id"], "Сегодня можем вместе разобраться с домашкой. Когда будешь готов, нажми /help_today.")

    def help_today(self, profile, argument):
        plan = self.current_plan(profile)
        day = date.fromisoformat(plan["study_day"])
        homework = day_homework(self.read_week(profile, day), day, pending_only=self.diary.live)
        if not homework:
            raise ValueError("В плане нет домашних заданий. Можно написать /homework и добавить название темы.")
        if not argument:
            subjects = "\n".join(f"{index}. {subject}" for index, (subject, _) in enumerate(homework, 1))
            self.store.enqueue(profile["chat_id"], f"С какой домашкой помочь?\n{subjects}\nНапиши /help_today 1 или другой номер.")
            return
        index = positive_id(argument, "/help_today 1")
        if index > len(homework):
            raise ValueError("Такого номера в сегодняшнем плане нет.")
        subject, text = homework[index - 1]
        topic = self.match_topic(profile["grade"], subject, text)
        if not topic:
            self.store.enqueue(profile["chat_id"], f"Назови тему по предмету «{subject}», чтобы разобрать похожий пример. Напиши /homework и добавь название темы.")
            return
        self.start_check(profile, topic, None, False, subject=subject)

    def curriculum_topics(self, grade):
        return topics_in_catalog(self.curriculum, grade)

    def match_topic(self, grade, subject, text):
        return match_catalog_topic(self.curriculum_topics(grade), subject, text)

    def topics_for(self, child):
        if not self.diary.live:
            return self.diary.school_topics(child["grade"], self.now().date())[:16]
        today = self.now().date()
        weeks = (self.read_week(child, today), self.read_week(child, today - timedelta(days=7)))
        return topics_from_past_weeks(tuple(self.curriculum_topics(child["grade"])), weeks, today)

    def show_topics(self, profile, argument):
        child, _ = self.child(profile, argument)
        topics = self.topics_for(child)
        if topics:
            text = "\n".join(f"{index}. {topic} · {subject}" for index, (topic, subject) in enumerate(topics, 1))
            self.store.enqueue(profile["chat_id"], f"Темы из прошлых заданий · {child['grade']}-й класс · {self.diary.label}\n{text}")
        else:
            self.store.enqueue(profile["chat_id"], "Не нашёл в дневнике названий пройденных тем. Родитель может указать тему, которую уже разобрали в школе.")

    def selected_topic(self, child, value):
        if value.isdecimal():
            options = self.topics_for(child)
            index = positive_id(value, "2")
            if index > len(options):
                raise ValueError("Такого номера темы нет. Откройте /topics.")
            return options[index - 1][0]
        if not 3 <= len(value) <= 100 or len(topic_key(value)) < 3:
            raise ValueError("Укажите номер из /topics или название темы, уже пройденной в школе.")
        return value

    def test_plan(self, profile, argument):
        child, argument = self.child(profile, argument)
        if not argument:
            tomorrow = self.now().date() + timedelta(days=1)
            later = tomorrow + timedelta(days=2)
            self.store.enqueue(profile["chat_id"], (
                f"Для короткой проверки предлагаю {tomorrow:%d.%m} в 18:30 или {later:%d.%m} в 17:30 по Якутску. "
                "Выберите удобный вариант или своё время и откройте /topics.\n"
                f"Пример — /test_plan {tomorrow.isoformat()} 18:30 | 2. Добавьте | ии, если ребёнок будет заниматься с Уруем."
            ))
            return
        parts = [part.strip() for part in argument.split("|")]
        if not 2 <= len(parts) <= 3 or len(parts[0].split()) != 2:
            raise ValueError("Пример записи — /test_plan ГГГГ-ММ-ДД 18:30 | 2. Вместо номера можно указать пройденную тему. Добавьте | ии, если помощь родителя не нужна.")
        day, clock = parts[0].split()
        starts_at = datetime.combine(plan_date(day), clock_time(clock), SCHOOL_TZ)
        if starts_at <= self.now():
            raise ValueError("Выберите будущее время по Якутску.")
        mode = "ai" if len(parts) == 3 and parts[2].casefold() == "ии" else "joint"
        if len(parts) == 3 and mode != "ai" and parts[2].casefold() != "вместе":
            raise ValueError("Укажите режим «вместе» или «ии».")
        topic = self.selected_topic(child, parts[1])
        check_id = self.data.schedule(child["chat_id"], topic, starts_at.isoformat(), mode)
        kind = "с родителем" if mode == "joint" else "самостоятельно с Уруем"
        msg = f"Проверка №{check_id} · {topic} · {at_text(starts_at.isoformat())} по Якутску · {kind}."
        self.store.enqueue(profile["chat_id"], msg + f"\nПри смене планов используйте /test_cancel {check_id}.")
        self.store.enqueue(child["chat_id"], msg + f"\nВ назначенное время нажми /take_test {check_id}.")

    def tests(self, profile, argument):
        child, _ = self.child(profile, argument)
        rows = self.data.upcoming(child["chat_id"])
        text = "\n".join(f"№{row['id']} · {at_text(row['starts_at'])} · {row['topic']}" for row in rows)
        self.store.enqueue(profile["chat_id"], text or "Запланированных проверок пока нет.")

    def test_cancel(self, profile, argument):
        check_id = positive_id(argument, "/test_cancel 1")
        row = self.data.cancel_check(profile["chat_id"], check_id)
        if not row:
            raise ValueError("Запланированная проверка с таким номером не найдена.")
        active = self.store.lesson(row["child_id"])
        if active and active.get("appointment_id") == check_id:
            self.store.clear_lesson(row["child_id"])
        for recipient in (profile["chat_id"], row["child_id"]):
            self.store.enqueue(recipient, f"Проверка №{check_id} по теме «{row['topic']}» отменена.")

    def take_test(self, profile, argument):
        check_id = positive_id(argument, "/take_test 1")
        row = self.data.check(profile["chat_id"], check_id)
        if not row or row["status"] != "scheduled":
            raise ValueError("Такой активной проверки нет. Открой /tests.")
        if datetime.fromisoformat(row["starts_at"]) > self.now():
            raise ValueError(f"Проверка начнётся {at_text(row['starts_at'])} по Якутску.")
        self.start_check(profile, row["topic"], check_id, True)

    def give_task(self, profile, argument):
        child, title = self.child(profile, argument)
        if not 3 <= len(title) <= 160:
            raise ValueError("Напишите поручение, например /give_task Собрать портфель.")
        self.add_task(profile, child, title)

    def assign(self, profile, argument):
        children = sorted(self.data.children(profile["chat_id"]), key=lambda child: (child["first_name"], child["chat_id"]))
        if len(children) > 1 and not argument.startswith("#"):
            number, _, title = argument.partition(" ")
            if not re.fullmatch(r"[1-9][0-9]{0,3}", number) or int(number) > len(children):
                choices = "\n".join(f"{i}. {child['first_name']}" for i, child in enumerate(children, 1))
                raise ValueError("Укажите /assign НОМЕР текст поручения.\n" + choices)
            child = children[int(number) - 1]
        else:
            child, title = self.child(profile, argument)
        title = title.strip()
        if not 1 <= len(title) <= 300:
            raise ValueError("Напишите поручение до 300 символов, например /assign Собрать портфель.")
        self.add_task(profile, child, title, self.now().date().isoformat())

    def add_task(self, profile, child, title, due_day=None):
        task_id = self.data.create_task(child["chat_id"], title, due_day)
        self.notify_new_task(child["chat_id"], task_id, title)
        self.store.enqueue(profile["chat_id"], f"Поручение №{task_id} отправлено.")

    def notify_new_task(self, child_id, task_id, title, due=None):
        lines = [f"📌 Новое поручение от родителя №{task_id} — {title}"]
        if due is not None:
            lines.append(f"Срок — {due:%d.%m.%Y} в {due:%H:%M} по Якутску.")
        lines.append(f"Как закончишь, нажми /done {task_id}.")
        self.store.enqueue(child_id, "\n".join(lines))

    def tasks(self, profile, argument):
        day = self.now().date().isoformat()
        if profile["role"] == "parent" and not argument:
            children = self.data.children(profile["chat_id"])
            if len(children) > 1:
                lines = []
                for child in children:
                    if body := self.task_list(child, day):
                        lines.append(f"{child['first_name']}\n{body}")
                self.store.enqueue(profile["chat_id"], "\n\n".join(lines) or "Поручений пока нет.")
                return
        child, _ = self.child(profile, argument)
        self.store.enqueue(profile["chat_id"], self.task_list(child, day) or "Поручений пока нет.")

    def task_list(self, child, day):
        rows = self.data.tasks(child["chat_id"], day)
        marks = {"open": "в работе", "submitted": "выполнено", "confirmed": "выполнено"}
        return "\n".join(f"№{task['id']} · {task['title']} · {marks[task['status']]}" for task in rows)

    def done(self, profile, argument):
        child = profile["chat_id"]
        now = self.now()
        today = now.date().isoformat()
        if re.fullmatch(r"[0-9]{1,19}", argument):
            task_id = positive_id(argument, "/done 1")
        else:
            rows = self.data.tasks(child, today, only_open=True)
            key = task_match_key(argument)
            exact = [row for row in rows if task_match_key(row["title"]) == key]
            matches = exact or [row for row in rows if key and key in task_match_key(row["title"])]
            if len(matches) != 1:
                self.ask_done(matches or rows)
            task_id = matches[0]["id"]
        row = self.data.submit_task(child, task_id, now.isoformat(), today)
        if not row:
            self.ask_done(self.data.tasks(child, today, only_open=True))
        parent = profile["parent_id"]
        self.store.enqueue(child, f"Готово, «{row['title']}» отмечено выполненным. Уведомлю родителя.")
        self.store.enqueue(parent, (
            f"{profile['first_name']} отметил выполнение поручения №{task_id} — {row['title']}. "
            f"Время {now:%H:%M}. Можно оставить комментарий через /comment_task {task_id} текст."
        ), family_id=parent)

    @staticmethod
    def ask_done(rows):
        choices = "\n".join(f"/done {row['id']} · {row['title']}" for row in rows[:10])
        if len(rows) > 10:
            choices += "\nОстальные поручения — в /tasks."
        raise ValueError("Какое поручение выполнено?\n" + (choices or "Открытых поручений нет."))

    def comment_task(self, profile, argument):
        if not argument.partition(" ")[2].strip():
            raise ValueError("Напишите комментарий, например /comment_task 1 Спасибо!")
        self.review_task(profile, argument)

    def review_task(self, profile, argument):
        number, _, note = argument.partition(" ")
        task_id = positive_id(number, "/comment_task 1 Спасибо!")
        note = note.strip()
        if len(note) > 300:
            raise ValueError("Сократите комментарий до 300 символов.")
        parent = profile["chat_id"]
        row = self.data.review_task(parent, task_id, int(self.now().timestamp()), note)
        if not row:
            raise ValueError("Новое подтверждение или комментарий к этому поручению сохранить не удалось.")
        if note:
            self.store.enqueue(parent, f"Комментарий к поручению №{task_id} отправлен.")
            message = f"Родитель прокомментировал поручение «{row['title']}».\nКомментарий: {note}"
        else:
            self.store.enqueue(parent, f"Поручение №{task_id} подтверждено.")
            message = f"Родитель подтвердил выполнение поручения «{row['title']}»."
        self.store.enqueue(row["child_id"], message, family_id=parent)

    def goal_scope(self, child, value):
        normalized = value.casefold()
        course = "курс" in normalized or normalized in {"математика", "русский", "математика и русский"}
        if not course:
            names = [part.strip() for part in value.split(";")]
            return [(self.selected_topic(child, name), 1) for name in names]

        match = re.search(r"\b(\d{1,2})\s*(?:-?й\s*)?класс", normalized)
        grade = int(match[1]) if match else child["grade"]
        if not 1 <= grade <= child["grade"]:
            raise ValueError("Выберите текущий класс ребёнка или ранее пройденный.")
        wanted = set()
        if "математик" in normalized:
            wanted.add("Математика")
        if "русск" in normalized:
            wanted.add("Русский язык")
        labels = [label for label, subject in self.curriculum_topics(grade) if subject in wanted]
        if not labels:
            raise ValueError("Для курса этого класса нет набора тем. Укажите знакомые школьные темы через точку с запятой.")
        if self.diary.live:
            known = self.topics_for(child) if grade == child["grade"] else ()
        else:
            known = self.diary.school_topics(grade, self.now().date())
        passed = {topic_key(topic) for topic, _subject in known}
        return [(label, int(topic_key(label) in passed)) for label in labels]

    def show_gift_offer(self, viewer, offer):
        options = json.loads(offer["choices"])
        author = viewer == offer["author"]
        if author:
            text = "Ребёнок получил список и может выбрать один подарок."
            markup = None
        else:
            text = "Родитель предложил подарки. Выбери один."
            markup = keyboard(*[
                [{"text": label, "callback_data": f"gift:{offer['id']}:{position}"}]
                for position, label in enumerate(options, 1)
            ])
        lines = [text, *(f"{position}. {label}" for position, label in enumerate(options, 1))]
        self.store.enqueue(viewer, "\n".join(lines), reply_markup=markup)

    def gifts(self, profile, argument):
        child, value = self.child(profile, argument)
        sender, child_id = profile["chat_id"], child["chat_id"]
        if not value:
            if offer := self.data.pending_gifts(child_id):
                self.show_gift_offer(sender, offer)
                return
            agreed = self.data.agreed_gift(child_id)
            goal = self.data.goal(child_id)
            prize = agreed["selected"] if agreed else goal["prize"] if goal else None
            prefix = f"Выбранный приз — {prize}.\n" if prize else ""
            if profile["role"] == "parent":
                draft = self.data.gift_draft(child_id)
                text, markup = self.gift_draft_card(child, draft)
                self.store.enqueue(sender, prefix + text, reply_markup=markup)
            else:
                self.store.enqueue(sender, prefix + "Когда родитель предложит подарки, здесь можно будет выбрать один.")
            return
        if profile["role"] != "parent":
            raise ValueError("Варианты предлагает родитель. Открой /gifts, чтобы посмотреть список.")
        parts = [part.strip() for part in re.split(r"[;\n]+", value) if part.strip()]
        if len(parts) > 1:
            self.publish_gift_draft(child_id, sender, parts)
        else:
            draft = self.data.gift_draft(child_id)
            self.append_gift(child, draft, value)

    def gift_draft_card(self, child, draft):
        choices = json.loads(draft["choices"])
        scope = f"{child['chat_id']}:{draft['revision']}"
        rows = []
        if len(choices) < 6:
            rows.append([{"text": "Добавить подарок", "callback_data": f"gift-draft:add:{scope}"}])
        if choices:
            rows.append([{"text": "Убрать последний", "callback_data": f"gift-draft:undo:{scope}"}])
        if len(choices) >= 2:
            rows.append([{"text": "Отправить ребёнку", "callback_data": f"gift-draft:send:{scope}"}])
        lines = [f"Список подарков · {child['first_name']}"]
        lines.extend(f"{position}. {value}" for position, value in enumerate(choices, 1))
        if len(choices) < 2:
            lines.append("Для выбора добавьте хотя бы два подарка.")
        return "\n".join(lines), keyboard(*rows)

    def gift_draft_action(self, profile, operation, child_id, revision):
        if profile["role"] != "parent":
            raise ValueError("Список составляет родитель.")
        child, _ = self.child(profile, f"#{child_id}")
        draft = self.data.gift_draft(child_id)
        if draft["revision"] != revision:
            raise ValueError("Список уже изменился. Откройте /gifts.")
        if self.data.pending_gifts(child_id):
            raise ValueError("Список уже отправлен. Откройте /gifts, чтобы посмотреть его.")
        choices = json.loads(draft["choices"])
        if operation == "add":
            if len(choices) >= 6:
                raise ValueError("В списке уже шесть подарков.")
            self.data.start_gift_entry(profile["chat_id"], child_id, int(self.now().timestamp()) + 300)
            self.store.enqueue(profile["chat_id"], "Напишите название одного подарка, например «Книга». Отмена ввода — /cancel.")
            return None
        if operation == "undo":
            self.data.save_gift_draft(child_id, choices[:-1])
            return self.gift_draft_card(child, self.data.gift_draft(child_id))
        self.publish_gift_draft(child_id, profile["chat_id"], choices, notify_parent=False)
        return "Список отправлен ребёнку.", {"inline_keyboard": []}

    def receive_gift_entry(self, profile, text):
        if profile["role"] != "parent":
            return False
        parent_id = profile["chat_id"]
        draft = self.data.gift_entry(parent_id, int(self.now().timestamp()))
        if not draft:
            return False
        child = self.store.profile(draft["child_id"])
        try:
            self.append_gift(child, draft, text)
        except ValueError as error:
            self.store.enqueue(parent_id, str(error))
        return True

    def append_gift(self, child, draft, title):
        if self.data.pending_gifts(child["chat_id"]):
            raise ValueError("Ребёнок уже выбирает подарок из отправленного списка.")
        title = " ".join(title.split())
        if not 1 <= len(title) <= 60:
            raise ValueError("Напишите название одного подарка длиной до 60 символов.")
        choices = json.loads(draft["choices"])
        if len(choices) >= 6:
            raise ValueError("В списке уже шесть подарков.")
        if any(title.casefold() == choice.casefold() for choice in choices):
            raise ValueError("Этот подарок уже в списке. Напишите другое название.")
        self.data.save_gift_draft(child["chat_id"], [*choices, title])
        text, markup = self.gift_draft_card(child, self.data.gift_draft(child["chat_id"]))
        self.store.enqueue(child["parent_id"], text, reply_markup=markup)

    def publish_gift_draft(self, child_id, parent_id, choices, *, notify_parent=True):
        if not 2 <= len(choices) <= 6 or any(len(choice) > 60 for choice in choices):
            raise ValueError("Добавьте от двух до шести подарков, до 60 символов каждый.")
        if len({choice.casefold() for choice in choices}) != len(choices):
            raise ValueError("Варианты подарков должны отличаться.")
        offer = self.data.offer_gifts(child_id, parent_id, choices)
        if offer is None:
            raise ValueError("Один список уже ждёт выбора. Открой /gifts или закрой его через /gifts_cancel.")
        self.data.save_gift_draft(child_id, [])
        self.show_gift_offer(child_id, offer)
        if notify_parent:
            self.show_gift_offer(parent_id, offer)

    def gifts_cancel(self, profile, argument):
        child, value = self.child(profile, argument)
        if value or not self.data.cancel_gifts(child["chat_id"]):
            raise ValueError("Открытый список подарков не найден. Используйте /gifts.")
        for chat_id in (child["chat_id"], child["parent_id"]):
            self.store.enqueue(chat_id, "Список вариантов закрыт. Можно предложить новый через /gifts.")

    def gift_choose(self, profile, argument):
        child, value = self.child(profile, argument)
        position = positive_id(value, "/gift_choose 1")
        offer = self.data.pending_gifts(child["chat_id"])
        if not offer:
            raise ValueError("Список уже закрыт или подарок выбран. Открой /gifts.")
        self.apply_gift(profile, offer["id"], position, reply=True)

    def apply_gift(self, profile, offer_id, position, *, reply=False):
        if profile["role"] != "child":
            raise ValueError("Подарок из списка выбирает ребёнок.")
        if not 1 <= position <= 6:
            raise ValueError("Выберите номер из списка подарков.")
        sender = profile["chat_id"]
        offer = self.data.choose_gift(offer_id, sender, position - 1)
        if not offer:
            raise ValueError("Выбрать подарок может получатель актуального списка. Открой /gifts.")
        child = self.store.profile(offer["child_id"])
        result = f"🎁 Выбран подарок — {offer['selected']}."
        if offer["goal_id"] is None:
            result += "\nРодитель может указать выбранный подарок в цели командой /goal | ТЕМЫ."
        else:
            result += "\nПриз на шкале обновлён. Открой /progress."
        self.store.enqueue(offer["author"], result.replace("Выбран подарок", "Ребёнок выбрал подарок", 1))
        if reply:
            self.store.enqueue(sender, result)
        return result

    def goal(self, profile, argument):
        child, argument = self.child(profile, argument)
        prize, separator, value = (part.strip() for part in argument.partition("|"))
        agreed = None
        if separator and not prize:
            agreed = self.data.agreed_gift(child["chat_id"])
            if agreed is None:
                raise ValueError("Сначала согласуйте подарок через /gifts или укажите приз в /goal перед знаком |.")
            prize = agreed["selected"]
        if not separator or (not agreed and not 3 <= len(prize) <= 100) or not value or len(value) > 750:
            raise ValueError("Пример — /goal Настольная игра | 1; 2; 3. Можно указать пройденные темы или «курс по математике и русскому за 5 класс».")
        topics = {topic_key(name): (name, ready) for name, ready in self.goal_scope(child, value)}
        if not 1 <= len(topics) <= 20:
            raise ValueError("Выберите от одной до двадцати тем для одной цели.")
        goal = self.data.create_goal(child["chat_id"], prize, [(key, *entry) for key, entry in topics.items()])
        if goal is None:
            raise ValueError("У ребёнка уже есть цель. Откройте /progress или завершите её через /goal_cancel.")
        if agreed:
            self.store.db.execute("UPDATE gift_offers SET goal_id=? WHERE id=?", (goal["id"], agreed["id"]))
        self.send_scale(profile["chat_id"], goal, parent=True, intro=f"Учебная цель для {child['first_name']}")
        self.send_scale(child["chat_id"], goal, parent=False)

    def goal_suggest(self, profile, argument):
        child, _ = self.child(profile, argument)
        weak = [row[0] for row in self.data.weak_topics(child["chat_id"])]
        based_on = "По последним проверкам полезно повторить" if weak else "Для первой цели можно взять знакомые темы"
        topics = weak or [label for label, _subject in self.topics_for(child)[:3]]
        if not topics:
            topics = [label for label, _subject in list(self.curriculum_topics(child["grade"]))[:3]]
        if not topics:
            raise ValueError("Выберите несколько уже пройденных школьных тем и укажите их в /goal через точку с запятой.")
        selection = "; ".join(topics)
        self.store.enqueue(profile["chat_id"], (
            f"{based_on} — {selection}. Выберите приз и проверьте, что темы уже прошли в школе.\n"
            f"Пример — /goal Настольная игра | {selection}"
        ))

    def send_scale(self, chat_id, goal, *, parent, intro="", page=0):
        text, markup = scale_card(goal, self.data.goal_topics(goal["id"]), parent, page)
        self.store.enqueue(chat_id, f"{intro}\n\n{text}" if intro else text, reply_markup=markup)

    def progress(self, profile, argument):
        child, _ = self.child(profile, argument)
        goal = self.data.goal(child["chat_id"], history=True)
        if goal:
            self.send_scale(profile["chat_id"], goal, parent=profile["role"] == "parent")
        else:
            self.store.enqueue(profile["chat_id"], "Учебная цель ещё не выбрана.")

    def reward_action(self, profile, action, goal_id, index):
        goal = self.data.visible_goal(goal_id, profile["chat_id"])
        if goal is None:
            raise ValueError("Эта шкала недоступна. Открой /progress.")
        parent = profile["role"] == "parent"
        topics = self.data.goal_topics(goal_id)
        if action == "page" and index * PAGE_SIZE < len(topics):
            return scale_card(goal, topics, parent, index)
        if action in {"prize", "grant"} and parent and goal["status"] == "granted":
            return scale_card(goal, topics, parent)
        if action in {"prize", "grant"} and parent and goal["status"] == "ready":
            if action == "prize":
                return prize_card(goal)
            granted = self.grant_goal(goal["child_id"], goal_id)
            return scale_card(granted, topics, parent)
        if action in {"topic", "open", "start"} and 1 <= index <= len(topics):
            topic = topics[index - 1]
            if action == "topic":
                return topic_card(goal, topic, parent)
            if goal["status"] == "active" and topic["passed_report_id"] is None:
                if action == "open" and parent:
                    self.open_goal_topic(goal, index)
                    return topic_card(goal, self.data.goal_topics(goal_id)[index - 1], parent)
                if action == "start" and not parent and topic["school_ready"]:
                    self.start_check(profile, topic["topic"], None, True, reward_goal_id=goal_id)
                    return None
        raise ValueError("Это действие уже недоступно. Открой /progress.")

    def practice(self, profile, argument):
        index = positive_id(argument, "/practice 1")
        goal = self.data.goal(profile["chat_id"])
        if goal:
            topics = self.data.goal_topics(goal["id"])
            if index > len(topics):
                raise ValueError("Такой темы в цели нет. Открой /progress.")
            target = topics[index - 1]
            if not target["school_ready"]:
                raise ValueError("Эта тема ждёт урока. После урока родитель сможет открыть проверку.")
            topic = target["topic"]
        else:
            topic = self.selected_topic(profile, argument)
        self.start_check(profile, topic, None, True, reward_goal_id=goal["id"] if goal else None)

    def topic_ready(self, profile, argument):
        child, argument = self.child(profile, argument)
        position = positive_id(argument, "/topic_ready 1")
        goal = self.data.goal(child["chat_id"])
        if not goal or not self.open_goal_topic(goal, position):
            raise ValueError("Тема в активной цели не найдена. Откройте /progress.")
        self.send_scale(profile["chat_id"], goal, parent=True)

    def open_goal_topic(self, goal, position):
        opened = self.data.allow_topic(goal["id"], position)
        if opened:
            self.send_scale(
                goal["child_id"], goal, parent=False, intro=f"Тема «{opened['topic']}» открыта!",
                page=(position - 1) // PAGE_SIZE,
            )
        return opened

    def rewarded(self, profile, argument):
        child, _ = self.child(profile, argument)
        goal = self.grant_goal(child["chat_id"])
        self.send_scale(profile["chat_id"], goal, parent=True)

    def grant_goal(self, child_id, goal_id=None):
        pending = self.data.pending_gifts(child_id)
        goal = self.data.goal(child_id)
        if pending and goal and pending["goal_id"] == goal["id"] and goal["status"] == "ready":
            raise ValueError("Сначала выберите подарок или закройте список через /gifts_cancel.")
        goal = self.data.close_goal(child_id, grant=True, goal_id=goal_id)
        if not goal:
            raise ValueError("Пока нет цели, готовой к вручению приза.")
        self.send_scale(child_id, goal, parent=False, intro="Родитель подтвердил вручение приза. Все темы цели освоены!")
        return goal

    def goal_cancel(self, profile, argument):
        child, _ = self.child(profile, argument)
        goal = self.data.close_goal(child["chat_id"], grant=False)
        if not goal:
            raise ValueError("Открытой цели пока нет.")
        self.store.enqueue(profile["chat_id"], "Цель закрыта. Учебные отчёты сохранены.")
        self.store.enqueue(child["chat_id"], f"Родитель закрыл цель с призом «{goal['prize']}».")

    def record_result(self, child, lesson, report, report_id):
        if check_id := lesson.get("appointment_id"):
            self.data.complete_check(child["chat_id"], check_id, report_id)
        if lesson.get("school_topic") and report.get("first_score", report["score"]) >= 2:
            goal = self.data.pass_topic(
                child["chat_id"], topic_key(lesson["school_topic"]), report_id, goal_id=lesson.get("reward_goal_id"),
            )
            if goal:
                self.send_scale(child["chat_id"], goal, parent=False)
                if goal["status"] == "ready":
                    self.send_scale(
                        child["parent_id"], goal, parent=True, intro=f"{child['first_name']} освоил все темы цели!",
                    )

    def tick(self):
        now = self.now()
        day = now.date().isoformat()
        with self.store.db:
            for check in self.data.due_checks(now.isoformat()):
                if not self.data.mark_notified(check["id"]):
                    continue
                self.store.enqueue(check["child_id"], f"Проверка «{check['topic']}» уже доступна. Начни через /take_test {check['id']}.")
                if check["mode"] == "joint":
                    self.store.enqueue(check["parent_id"], f"Напоминание о совместной проверке · {check['topic']} · {at_text(check['starts_at'])} по Якутску.")
            for child in self.data.due_daily(day, now.strftime("%H:%M")):
                child_id = child["chat_id"]
                if not self.data.mark_daily(child_id, day):
                    continue
                try:
                    if not self.data.plan(child_id, day):
                        self.request_parent_plan(child, self.plan_source_date(child, ""), now.date())
                except (ValueError, DiaryError) as error:
                    self.store.enqueue(child["parent_id"], f"Не получилось составить план. {error}")
