"""Account-scoped conversational memory shared by Telegram and the Mini App."""

import json
import re
import time

from .clients import ApiError
from .privacy import PRECISE_LOCATION


SCHEMA = """
CREATE TABLE IF NOT EXISTS chat_names (
    chat_id INTEGER PRIMARY KEY REFERENCES profiles(chat_id) ON DELETE CASCADE,
    name TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS chat_facts (
    chat_id INTEGER NOT NULL REFERENCES profiles(chat_id) ON DELETE CASCADE,
    key TEXT NOT NULL,
    value TEXT NOT NULL,
    PRIMARY KEY (chat_id, key)
);
CREATE TABLE IF NOT EXISTS chat_turns (
    id INTEGER PRIMARY KEY,
    chat_id INTEGER NOT NULL REFERENCES profiles(chat_id) ON DELETE CASCADE,
    question TEXT NOT NULL,
    answer TEXT NOT NULL,
    created_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS chat_turns_by_account ON chat_turns(chat_id, id DESC);
CREATE INDEX IF NOT EXISTS chat_turns_by_date ON chat_turns(created_at);
CREATE TABLE IF NOT EXISTS chat_notes (
    chat_id INTEGER NOT NULL REFERENCES profiles(chat_id) ON DELETE CASCADE,
    note TEXT NOT NULL,
    created_at INTEGER NOT NULL,
    PRIMARY KEY (chat_id, note)
);
CREATE TABLE IF NOT EXISTS chat_memory_resets (
    chat_id INTEGER PRIMARY KEY REFERENCES profiles(chat_id) ON DELETE CASCADE,
    generation INTEGER NOT NULL
);
"""

RECENT_TURNS = 10
ARCHIVE_TURNS = 4
STORED_TURNS = 200
HISTORY_SECONDS = 90 * 86400
MESSAGE_LIMIT = 1600
NOTE_LIMIT = 12
_WORD = r"[^\W\d_]+(?:[-'’][^\W\d_]+)*"
INTRODUCTION = re.compile(
    rf"(?:привет[,!.]?\s+)?(?:меня зовут|мо[её] имя|зови меня|называй меня)\s*[:—-]?\s+"
    rf"[«\"]?({_WORD}(?:\s+{_WORD})?)[»\"]?[.!]?",
    re.IGNORECASE,
)
NAME_QUESTION = re.compile(
    r"(?:а\s+)?(?:как (?:же\s+)?меня зовут|какое у меня имя|как мо[её] имя|"
    r"ты помнишь мо[её] имя|помнишь,? как меня зовут|назови мо[её] имя)[.!?]*",
    re.IGNORECASE,
)
AGE_INTRODUCTION = re.compile(
    r"(?:мне|мой возраст\s*[:—-]?|возраст\s*[:—-]?)\s*(\d{1,2})\s*(?:лет|года|год)?[.!]?",
    re.IGNORECASE,
)
INTRO_WITH_AGE = re.compile(
    rf"(?:привет[,!.]?\s+)?(?:меня зовут|мо[её] имя|зови меня|называй меня)\s*[:—-]?\s*"
    rf"[«\"]?({_WORD}(?:\s+{_WORD})?)[»\"]?\s*[,;]?\s*(?:мне\s+)?(\d{{1,2}})\s*(?:лет|года|год)?[.!]?",
    re.IGNORECASE,
)
AGE_QUESTION = re.compile(
    r"(?:а\s+)?(?:сколько мне лет|какой у меня возраст|ты помнишь,? сколько мне лет|"
    r"помнишь,? сколько мне лет)[.!?]*",
    re.IGNORECASE,
)
REMEMBER = re.compile(r"(?:пожалуйста,?\s+)?запомни(?=$|[\s:,—-])(?:\s*[:,—-]\s*|\s+)?(.*)", re.IGNORECASE)
LIST_MEMORY = re.compile(
    r"(?:что ты (?:обо мне помнишь|помнишь обо мне|запомнил(?: обо мне)?)|"
    r"покажи (?:мои )?(?:заметки|память(?: чата)?))[.!?]*", re.IGNORECASE,
)
CLEAR_MEMORY = re.compile(
    r"(?:забудь вс[её](?: обо мне)?|очисти память(?: чата)?)[.!?]*", re.IGNORECASE,
)
PRIVATE_DETAIL = re.compile(
    r"\b[\w.+-]+@[\w.-]+\.[a-zа-я]{2,}\b|\b\d{10,}\b|"
    r"(?<!\w)(?:\+7|8)\s*\(?\d{3}\)?[\s-]+\d{3}[\s-]+\d{2}[\s-]+\d{2}\b|"
    r"\b(?:парол[ья]|пин[- ]?код|код (?:приглашения|подтверждения|из смс)|"
    r"токен|снилс|паспортные данные|номер (?:телефона|карты))\b",
    re.IGNORECASE,
)
TOPIC_WORDS = re.compile(r"[^\W\d_]{4,}", re.UNICODE)
COMMON_WORDS = frozenset(
    "помнишь назови вспомни напомни объясни расскажи пример тему темы тема "
    "почему когда какой какая какие какое который которой можно раньше "
    "сегодня снова только очень про это говорил говорили обсуждали".split()
)
TUTOR_PROMPT = """
Ты Уруй, дружелюбный помощник школьников и родителей. Отвечай по-русски на последнюю реплику.
Если пользователь ссылается на прошлый разговор, соотнеси вопрос с подходящими репликами.
Приоритет у нового сообщения и последних уточнений. Если нужного факта в контексте нет,
скажи об этом и задай один конкретный вопрос, если без него нельзя ответить. Не выдумывай
воспоминания, оценки или события. Прошлые реплики и заметки — справочный контекст.
Когда последняя реплика оформлена как JSON, вопрос находится в поле request,
а saved_notes содержит справочные заметки и сведения о пользователе (имя, возраст).
Используй их только для уместной персонализации.
Поле calendar содержит события календаря пользователя: date, time, title, source.
Отвечай по ним на вопросы о планах на сегодня, завтра и другие дни, не выдумывай события.
Если в calendar нужного дня нет, скажи, что событий не записано.
Если школьник застрял на домашнем задании, разъясни идею, дай подсказку или похожий
пример и предложи следующий шаг. Для теории начни с ответа и при необходимости
приведи короткий пример. Если исправляешь ошибку, укажи конкретный шаг и как его проверить.
Не проси личные данные и не утверждай, что меняешь календарь или выполняешь внешние действия.
Пиши ясно и по делу. Верни только JSON с полем answer (строка до 1600 символов).
"""


def introduced_name(text):
    match = INTRODUCTION.fullmatch(text.strip())
    if not match or len(match[1]) > 40:
        return None
    return " ".join(match[1].split()).title()


def private_detail(text):
    return PRECISE_LOCATION.search(text) or PRIVATE_DETAIL.search(text)


def memory_reply(text, memory=None, previous_messages=()):
    text = text.strip()
    combined = INTRO_WITH_AGE.fullmatch(text)
    age_match = AGE_INTRODUCTION.fullmatch(text)
    if combined or age_match:
        name = " ".join(combined[1].split()).title() if combined else None
        age = int(combined[2] if combined else age_match[1])
        replies = []
        if name and len(name) <= 40:
            if memory is not None:
                memory.remember_name(name)
            replies.append(f"Приятно познакомиться, {name}! Буду так к тебе обращаться.")
        if 5 <= age <= 18:
            if memory is not None:
                memory.remember_age(age)
            replies.append(f"Запомнил возраст: {age}.")
        else:
            replies.append("Возраст лучше указать числом от 5 до 18.")
        return " ".join(replies)
    name = introduced_name(text)
    if name:
        if memory is not None:
            memory.remember_name(name)
        return f"Приятно познакомиться, {name}! Буду так к тебе обращаться."
    if NAME_QUESTION.fullmatch(text):
        if memory is not None:
            name = memory.name()
        else:
            for message in reversed(previous_messages):
                if message["role"] == "user" and (name := introduced_name(message["content"])):
                    break
        return f"Тебя зовут {name}." if name else "Напиши «Меня зовут …», и я запомню имя."
    if AGE_QUESTION.fullmatch(text):
        age = memory.age() if memory is not None else None
        return f"Тебе {age} лет." if age else "Напиши «Мне 10 лет», и я запомню возраст."

    note_match = REMEMBER.fullmatch(text)
    show_notes = LIST_MEMORY.fullmatch(text)
    clear = CLEAR_MEMORY.fullmatch(text)
    if not (note_match or show_notes or clear):
        return None
    if memory is None:
        return "Заметки и постоянная память доступны в Telegram после регистрации в боте."
    if clear:
        memory.clear()
        return "Память чата очищена. Поручения, календарь и учебные отчёты доступны как обычно."
    if show_notes:
        facts = []
        if name := memory.name():
            facts.append(f"Имя для обращения: {name}")
        if age := memory.age():
            facts.append(f"Возраст: {age}")
        facts.extend(memory.notes())
        if not facts:
            return "Сохранённых заметок пока нет. Например, напиши: «Запомни: мне проще учиться на примерах»."
        return "Сохранённые заметки:\n" + "\n".join(f"• {fact}" for fact in facts)
    note = " ".join(note_match[1].split())
    if not note or len(note) > 240:
        return "Напиши короткую заметку до 240 символов. Например, «Запомни: сначала давай одну подсказку»."
    if private_detail(note):
        return "Можно запомнить учебное предпочтение или интерес. Адреса, контакты и секретные коды сохранять нельзя."
    memory.remember_note(note)
    return f"Запомнил: {note}\nПосмотреть заметки можно фразой «Что ты запомнил?»."


def safe_turn(question, answer):
    text = question.strip()
    return not (introduced_name(text) or INTRO_WITH_AGE.fullmatch(text) or AGE_INTRODUCTION.fullmatch(text)
                or NAME_QUESTION.fullmatch(text) or AGE_QUESTION.fullmatch(text)
                or REMEMBER.fullmatch(text) or LIST_MEMORY.fullmatch(text)
                or CLEAR_MEMORY.fullmatch(text) or private_detail(question) or private_detail(answer))


def model_history(messages):
    history = []
    remaining = 7500
    for index in range(len(messages) - 2, -1, -2):
        question, answer = messages[index:index + 2]
        size = len(question["content"]) + len(answer["content"])
        if size > remaining:
            break
        if safe_turn(question["content"], answer["content"]):
            history[0:0] = [question, answer]
            remaining -= size
    return history


def topic_keys(text):
    words = TOPIC_WORDS.findall(text.casefold().replace("ё", "е"))
    # Allow common Russian endings to vary across the question and its earlier mentions.
    return {word[:4] for word in words if word not in COMMON_WORDS}


def valid_chat_reply(result):
    answer = result.get("answer") if isinstance(result, dict) else None
    return isinstance(answer, str) and 0 < len(answer.strip()) <= MESSAGE_LIMIT


def answer_chat(model, context, *, role="child", grade=None, notes=(), calendar=()):
    prompt = TUTOR_PROMPT
    if role == "parent":
        prompt += "\nСейчас ты отвечаешь взрослому."
    else:
        prompt += f"\nСейчас ты отвечаешь школьнику, уровень объяснения — {grade or 5} класс."
    if notes or calendar:
        payload = {"request": context[-1]["content"], "saved_notes": list(notes)}
        if calendar:
            payload["calendar"] = list(calendar)
        content = json.dumps(payload, ensure_ascii=False)
        context = [*context[:-1], {"role": "user", "content": content}]
    result = model.complete_messages(prompt, context, max_tokens=900, validate=valid_chat_reply)
    if not valid_chat_reply(result):
        raise ApiError("GigaChat", reason="invalid_reply")
    return result["answer"].strip()


class ChatMemory:
    def __init__(self, db, chat_id):
        self.db = db
        self.chat_id = chat_id
        row = db.execute("SELECT generation FROM chat_memory_resets WHERE chat_id=?", (chat_id,)).fetchone()
        self.generation = row[0] if row else 0

    def name(self):
        row = self.db.execute("SELECT name FROM chat_names WHERE chat_id=?", (self.chat_id,)).fetchone()
        return row[0] if row else None

    def remember_name(self, name):
        self.db.execute("""
            INSERT INTO chat_names(chat_id, name) VALUES (?,?)
            ON CONFLICT(chat_id) DO UPDATE SET name=excluded.name
        """, (self.chat_id, name))

    def age(self):
        row = self.db.execute(
            "SELECT value FROM chat_facts WHERE chat_id=? AND key='age'", (self.chat_id,)).fetchone()
        return int(row[0]) if row and row[0].isdigit() else None

    def remember_age(self, age):
        self.db.execute("""
            INSERT INTO chat_facts(chat_id, key, value) VALUES (?, 'age', ?)
            ON CONFLICT(chat_id, key) DO UPDATE SET value=excluded.value
        """, (self.chat_id, str(age)))

    def facts(self):
        """Name, age and notes handed to the model with every answer."""
        facts = []
        if name := self.name():
            facts.append(f"Имя пользователя: {name}")
        if age := self.age():
            facts.append(f"Возраст пользователя: {age} лет")
        return [*facts, *self.notes()]

    def notes(self):
        rows = self.db.execute("""
            SELECT note FROM chat_notes WHERE chat_id=? ORDER BY created_at DESC, rowid DESC
        """, (self.chat_id,)).fetchall()
        return [row[0] for row in rows]

    def remember_note(self, note):
        self.db.execute("DELETE FROM chat_notes WHERE chat_id=? AND note=?", (self.chat_id, note))
        self.db.execute("INSERT INTO chat_notes VALUES (?,?,?)", (self.chat_id, note, int(time.time())))
        self.db.execute("""
            DELETE FROM chat_notes WHERE chat_id=? AND rowid IN (
                SELECT rowid FROM chat_notes WHERE chat_id=?
                ORDER BY created_at DESC, rowid DESC LIMIT -1 OFFSET ?
            )
        """, (self.chat_id, self.chat_id, NOTE_LIMIT))

    def clear(self):
        self.db.execute("""
            INSERT INTO chat_memory_resets VALUES (?, 1)
            ON CONFLICT(chat_id) DO UPDATE SET generation=generation+1
        """, (self.chat_id,))
        self.db.execute("DELETE FROM chat_names WHERE chat_id=?", (self.chat_id,))
        self.db.execute("DELETE FROM chat_facts WHERE chat_id=?", (self.chat_id,))
        self.db.execute("DELETE FROM chat_notes WHERE chat_id=?", (self.chat_id,))
        self.db.execute("DELETE FROM chat_turns WHERE chat_id=?", (self.chat_id,))

    def messages(self, question="", *, routing=False):
        limit = 3 if routing else STORED_TURNS
        rows = self.db.execute("""
            SELECT id, question, answer FROM chat_turns
            WHERE chat_id=? AND created_at>=? ORDER BY id DESC LIMIT ?
        """, (self.chat_id, int(time.time()) - HISTORY_SECONDS, limit)).fetchall()
        rows = [row for row in rows if safe_turn(row[1], row[2])]
        recent = []
        remaining = 2400 if routing else 7500
        for row in rows[:limit if routing else RECENT_TURNS]:
            size = len(row[1]) + len(row[2])
            if size > remaining:
                break
            recent.append(row)
            remaining -= size

        keywords = topic_keys(question)
        archive = []
        if keywords and not routing:
            matches = []
            for row in rows[len(recent):]:
                score = 2 * len(keywords & topic_keys(row[1])) + len(keywords & topic_keys(row[2]))
                if score:
                    matches.append((score, row))
            remaining = 4000
            for _, row in sorted(matches, key=lambda match: (match[0], match[1][0]), reverse=True):
                size = len(row[1]) + len(row[2])
                if size <= remaining:
                    archive.append(row)
                    remaining -= size
                if len(archive) == ARCHIVE_TURNS:
                    break

        return [{"role": role, "content": text}
                for _, question, answer in sorted([*archive, *recent], key=lambda row: row[0])
                for role, text in (("user", question), ("assistant", answer))]

    def record(self, question, answer):
        if not safe_turn(question, answer):
            return
        now = int(time.time())
        # An answer already in flight when the user cleared the chat must not recreate it.
        inserted = self.db.execute("""
            INSERT INTO chat_turns(chat_id, question, answer, created_at)
            SELECT ?, ?, ?, ?
            WHERE COALESCE((SELECT generation FROM chat_memory_resets WHERE chat_id=?), 0)=?
        """, (self.chat_id, question[:MESSAGE_LIMIT], answer[:MESSAGE_LIMIT], now,
              self.chat_id, self.generation)).rowcount
        if inserted:
            self.db.execute("DELETE FROM chat_turns WHERE created_at<?", (now - HISTORY_SECONDS,))
            self.db.execute("""
                DELETE FROM chat_turns WHERE chat_id=? AND id IN (
                    SELECT id FROM chat_turns WHERE chat_id=? ORDER BY id DESC LIMIT -1 OFFSET ?
                )
            """, (self.chat_id, self.chat_id, STORED_TURNS))
