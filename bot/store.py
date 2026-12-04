import json
import secrets
import sqlite3
import time
from pathlib import Path

from .dialogue import SCHEMA as DIALOGUE_SCHEMA
from .family_store import FamilyStore


SCHEMA = """
CREATE TABLE IF NOT EXISTS profiles (
    chat_id INTEGER PRIMARY KEY,
    role TEXT NOT NULL CHECK (role IN ('parent', 'child')),
    first_name TEXT NOT NULL,
    parent_id INTEGER REFERENCES profiles(chat_id),
    grade INTEGER CHECK (grade BETWEEN 1 AND 11),
    CHECK (
        (role = 'parent' AND parent_id IS NULL AND grade IS NULL) OR
        (role = 'child' AND parent_id IS NOT NULL AND grade IS NOT NULL)
    )
);
CREATE TABLE IF NOT EXISTS invites (
    code TEXT PRIMARY KEY,
    parent_id INTEGER UNIQUE NOT NULL REFERENCES profiles(chat_id),
    expires_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS diary_binding (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    child_id INTEGER NOT NULL REFERENCES profiles(chat_id),
    sgo_student_id INTEGER
);
CREATE TABLE IF NOT EXISTS pending_child_invites (
    chat_id INTEGER PRIMARY KEY,
    code TEXT NOT NULL REFERENCES invites(code) ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS lessons (
    child_id INTEGER PRIMARY KEY REFERENCES profiles(chat_id),
    content TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS reports (
    id INTEGER PRIMARY KEY,
    child_id INTEGER NOT NULL REFERENCES profiles(chat_id),
    created_at INTEGER NOT NULL,
    content TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS reports_child ON reports(child_id, id);
CREATE TABLE IF NOT EXISTS homework_sessions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    child_id INTEGER NOT NULL REFERENCES profiles(chat_id),
    grade INTEGER NOT NULL CHECK (grade BETWEEN 1 AND 11),
    topic TEXT NOT NULL,
    subject TEXT,
    started_at INTEGER NOT NULL,
    ended_at INTEGER,
    status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active','completed','cancelled')),
    content TEXT NOT NULL,
    report_id INTEGER UNIQUE REFERENCES reports(id),
    report_queued_at INTEGER,
    CHECK ((status = 'active') = (ended_at IS NULL)),
    CHECK ((status = 'completed') = (report_id IS NOT NULL))
);
CREATE UNIQUE INDEX IF NOT EXISTS one_active_homework_session ON homework_sessions(child_id) WHERE status = 'active';
CREATE TABLE IF NOT EXISTS school_notices (
    child_id INTEGER NOT NULL REFERENCES profiles(chat_id),
    period_start TEXT NOT NULL,
    PRIMARY KEY (child_id, period_start)
);
CREATE TABLE IF NOT EXISTS outbox (
    id INTEGER PRIMARY KEY,
    chat_id INTEGER NOT NULL,
    text TEXT NOT NULL,
    attempts INTEGER NOT NULL DEFAULT 0,
    due_at INTEGER NOT NULL DEFAULT 0,
    failed INTEGER NOT NULL DEFAULT 0,
    reply_markup TEXT,
    notification_id INTEGER
);
CREATE INDEX IF NOT EXISTS outbox_chat ON outbox(chat_id, id);
CREATE TABLE IF NOT EXISTS family_notifications (
    id INTEGER PRIMARY KEY,
    family_id INTEGER NOT NULL,
    recipient_role TEXT NOT NULL CHECK (recipient_role IN ('parent','child')),
    text TEXT NOT NULL,
    queued_at INTEGER NOT NULL,
    sent_at INTEGER,
    failed_at INTEGER
);
CREATE INDEX IF NOT EXISTS family_notifications_scope ON family_notifications(family_id, id DESC);
CREATE TABLE IF NOT EXISTS polling (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    next_update_id INTEGER NOT NULL
);
INSERT OR IGNORE INTO polling VALUES (1, 0);
"""


class Store:
    def __init__(self, path):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA foreign_keys = ON")
        self.db.executescript(SCHEMA + DIALOGUE_SCHEMA)
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            columns = {row["name"] for row in self.db.execute("PRAGMA table_info(outbox)")}
            if "reply_markup" not in columns:
                self.db.execute("ALTER TABLE outbox ADD COLUMN reply_markup TEXT")
            if "notification_id" not in columns:
                self.db.execute("ALTER TABLE outbox ADD COLUMN notification_id INTEGER")
            self.migrate_homework_sessions()
        self.family = FamilyStore(self.db)

    def offset(self):
        return self.db.execute("SELECT next_update_id FROM polling").fetchone()[0]

    def advance(self, update_id):
        self.db.execute("UPDATE polling SET next_update_id = ? WHERE id = 1", (update_id + 1,))

    def profile(self, chat_id):
        return self.db.execute("SELECT * FROM profiles WHERE chat_id = ?", (chat_id,)).fetchone()

    def child_profiles(self):
        return self.db.execute("SELECT * FROM profiles WHERE role='child'").fetchall()

    def recent_study_reports(self, child_id, since_timestamp, end_timestamp):
        rows = self.db.execute(
            "SELECT content FROM reports WHERE child_id=? AND created_at>=? AND created_at<? ORDER BY id DESC LIMIT 50",
            (child_id, since_timestamp, end_timestamp),
        )
        return [json.loads(row["content"]) for row in rows]

    def reserve_school_notice(self, child_id, period_start):
        return self.db.execute(
            "INSERT OR IGNORE INTO school_notices VALUES (?, ?)", (child_id, period_start),
        ).rowcount == 1

    def prepare_diary_binding(self):
        with self.db:
            self.db.execute("""
                WITH families AS (
                    SELECT c.chat_id FROM profiles c JOIN profiles p ON p.chat_id = c.parent_id
                    WHERE c.role = 'child' AND p.role = 'parent'
                )
                INSERT INTO diary_binding (id, child_id)
                SELECT 1, chat_id FROM families WHERE (SELECT count(*) FROM families) = 1
                ON CONFLICT (id) DO NOTHING
            """)

    def diary_binding(self, chat_id):
        return self.db.execute("""
            SELECT b.child_id, b.sgo_student_id
            FROM diary_binding b JOIN profiles c ON c.chat_id = b.child_id
            JOIN profiles p ON p.chat_id = c.parent_id
            WHERE c.role = 'child' AND p.role = 'parent' AND ? IN (c.chat_id, p.chat_id)
        """, (chat_id,)).fetchone()

    def bind_diary_student(self, student_id):
        return self.db.execute("""
            UPDATE diary_binding SET sgo_student_id = ?
            WHERE id = 1 AND (sgo_student_id IS NULL OR sgo_student_id = ?)
            RETURNING id
        """, (student_id, student_id)).fetchone() is not None

    def create_parent(self, chat_id, first_name):
        self.db.execute(
            "INSERT INTO profiles (chat_id, role, first_name) VALUES (?, 'parent', ?)", (chat_id, first_name)
        )

    def invite(self, chat_id):
        code = secrets.token_hex(6).upper()
        now = int(time.time())
        self.db.execute("DELETE FROM invites WHERE expires_at <= ? OR parent_id = ?", (now, chat_id))
        self.db.execute(
            "INSERT INTO invites VALUES (?, ?, ?)",
            (code, chat_id, now + 24 * 60 * 60),
        )
        return code

    def start_child_invite(self, chat_id, code):
        cursor = self.db.execute(
            """INSERT INTO pending_child_invites (chat_id, code)
               SELECT ?, code FROM invites
               WHERE code = ? AND expires_at > ?
               ON CONFLICT(chat_id) DO UPDATE SET code=excluded.code""",
            (chat_id, code, int(time.time())),
        )
        return cursor.rowcount == 1

    def pending_child_invite(self, chat_id):
        row = self.db.execute(
            """SELECT pending.code FROM pending_child_invites pending JOIN invites USING (code)
               WHERE pending.chat_id = ? AND expires_at > ?""",
            (chat_id, int(time.time())),
        ).fetchone()
        return row["code"] if row else None

    def link_child(self, chat_id, first_name, code, grade):
        invite = self.db.execute(
            "DELETE FROM invites WHERE code = ? AND expires_at > ? RETURNING parent_id",
            (code, int(time.time())),
        ).fetchone()
        if invite is None:
            return None
        parent_id = invite["parent_id"]
        self.db.execute(
            "INSERT INTO profiles VALUES (?, 'child', ?, ?, ?)", (chat_id, first_name, parent_id, grade)
        )
        return parent_id

    def migrate_homework_sessions(self):
        # Preserve in-progress lessons and previously issued report numbers across upgrades.
        self.db.execute("""
            INSERT OR IGNORE INTO homework_sessions (child_id, grade, topic, subject, started_at, content)
            SELECT l.child_id, p.grade, coalesce(json_extract(l.content, '$.topic'), 'Учебная тема'),
                   json_extract(l.content, '$.subject'), ?, l.content
            FROM lessons l JOIN profiles p ON p.chat_id = l.child_id
            WHERE p.role = 'child' AND json_valid(l.content)
        """, (int(time.time()),))
        self.db.execute("""
            DELETE FROM lessons WHERE EXISTS (
                SELECT 1 FROM homework_sessions s WHERE s.child_id = lessons.child_id AND s.status = 'active'
            )
        """)

    @staticmethod
    def homework_content(row):
        return {**json.loads(row["content"]), "session_id": row["id"], "grade": row["grade"]}

    def homework_session(self, session_id):
        return self.db.execute("SELECT * FROM homework_sessions WHERE id = ?", (session_id,)).fetchone()

    def lesson(self, chat_id):
        row = self.db.execute("""
            SELECT * FROM homework_sessions WHERE child_id = ? AND status = 'active'
        """, (chat_id,)).fetchone()
        return self.homework_content(row) if row else None

    def save_lesson(self, chat_id, lesson):
        content = json.dumps({key: value for key, value in lesson.items() if key != "session_id"}, ensure_ascii=False)
        if session_id := lesson.get("session_id"):
            result = self.db.execute("""
                UPDATE homework_sessions SET content = ? WHERE id = ? AND child_id = ? AND status = 'active'
            """, (content, session_id, chat_id))
            if not result.rowcount:
                raise RuntimeError("Учебная сессия уже закрыта.")
        else:
            row = self.db.execute("""
                INSERT INTO homework_sessions (child_id, grade, topic, subject, started_at, content)
                SELECT chat_id, grade, ?, ?, ?, ? FROM profiles WHERE chat_id = ? AND role = 'child'
                RETURNING id
            """, (lesson["topic"], lesson.get("subject"), int(time.time()), content, chat_id)).fetchone()
            if row is None:
                raise RuntimeError("Учебная сессия доступна только школьнику.")
            lesson["session_id"] = row["id"]

    def clear_lesson(self, chat_id):
        self.db.execute("""
            UPDATE homework_sessions SET status = 'cancelled', ended_at = ?
            WHERE child_id = ? AND status = 'active'
        """, (int(time.time()), chat_id))

    def save_report(self, chat_id, session_id, report):
        session = self.homework_session(session_id)
        if not session or session["child_id"] != chat_id or session["status"] != "active":
            raise RuntimeError("Для отчёта нужна активная учебная сессия школьника.")
        created_at = int(time.time())
        cursor = self.db.execute(
            "INSERT INTO reports (child_id, created_at, content) VALUES (?, ?, ?)",
            (chat_id, created_at, json.dumps(report, ensure_ascii=False)),
        )
        self.db.execute("""
            UPDATE homework_sessions SET status = 'completed', ended_at = ?, report_id = ?
            WHERE id = ? AND status = 'active'
        """, (created_at, cursor.lastrowid, session_id))
        return cursor.lastrowid

    def report_for_delivery(self, session_id):
        return self.db.execute("""
            SELECT r.id, r.created_at, r.content, c.first_name, p.chat_id AS parent_id
            FROM homework_sessions s JOIN reports r ON r.id = s.report_id
            JOIN profiles c ON c.chat_id = s.child_id AND c.role = 'child'
            JOIN profiles p ON p.chat_id = c.parent_id AND p.role = 'parent'
            WHERE s.id = ? AND s.status = 'completed' AND s.report_queued_at IS NULL
        """, (session_id,)).fetchone()

    def reserve_report_delivery(self, session_id):
        return self.db.execute("""
            UPDATE homework_sessions SET report_queued_at = ?
            WHERE id = ? AND status = 'completed' AND report_queued_at IS NULL
        """, (int(time.time()), session_id)).rowcount == 1

    def reports(self, parent_id):
        return self.db.execute(
            """SELECT r.id, r.created_at, r.content, p.first_name
               FROM reports r JOIN profiles p ON p.chat_id = r.child_id
               WHERE p.parent_id = ? ORDER BY r.id DESC LIMIT 5""",
            (parent_id,),
        ).fetchall()

    def report(self, parent_id, report_id):
        return self.db.execute(
            """SELECT r.id, r.created_at, r.content, p.first_name
               FROM reports r JOIN profiles p ON p.chat_id = r.child_id
               WHERE p.parent_id = ? AND r.id = ?""",
            (parent_id, report_id),
        ).fetchone()

    def enqueue(self, chat_id, text, *, reply_markup=None, family_id=None):
        # Even strings consisting entirely of supplementary Unicode fit in Telegram's limit.
        while len(text) > 1950:
            split = text.rfind("\n", 0, 1950)
            if split <= 0:
                split = 1950
            self.enqueue_message(chat_id, text[:split], None, family_id)
            text = text[split:].lstrip("\n")
        if text:
            self.enqueue_message(chat_id, text, reply_markup, family_id)

    def enqueue_message(self, chat_id, text, reply_markup, family_id):
        notification = None
        if family_id is not None:
            role = "parent" if chat_id == family_id else "child"
            notification = self.db.execute("""
                INSERT INTO family_notifications (family_id, recipient_role, text, queued_at)
                VALUES (?,?,?,?) RETURNING id
            """, (family_id, role, text, int(time.time()))).fetchone()[0]
        markup = json.dumps(reply_markup, ensure_ascii=False) if reply_markup is not None else None
        self.db.execute("""
            INSERT INTO outbox (chat_id, text, reply_markup, notification_id) VALUES (?,?,?,?)
        """, (chat_id, text, markup, notification))

    def family_notices(self, family_id, page_size, skip):
        return self.db.execute("""
            SELECT * FROM family_notifications WHERE family_id=? ORDER BY id DESC LIMIT ? OFFSET ?
        """, (family_id, page_size, skip)).fetchall()

    def next_delivery(self):
        return self.db.execute(
            """SELECT o.* FROM outbox o
               WHERE o.failed = 0 AND o.due_at <= ? AND NOT EXISTS (
                   SELECT 1 FROM outbox prior
                   WHERE prior.chat_id = o.chat_id AND prior.id < o.id AND prior.failed = 0
               ) ORDER BY o.id LIMIT 1""",
            (int(time.time()),),
        ).fetchone()

    def deliver_after(self, delivery_id, delay):
        self.db.execute("UPDATE outbox SET attempts = attempts + 1, due_at = ? WHERE id = ?", (
            int(time.time()) + delay, delivery_id,
        ))

    def fail_delivery(self, delivery_id):
        self.db.execute("""
            UPDATE family_notifications SET failed_at=?
            WHERE id=(SELECT notification_id FROM outbox WHERE id=?)
        """, (int(time.time()), delivery_id))
        self.db.execute("UPDATE outbox SET failed = 1 WHERE id = ?", (delivery_id,))

    def delete_delivery(self, delivery_id):
        self.db.execute("""
            UPDATE family_notifications SET sent_at=?
            WHERE id=(SELECT notification_id FROM outbox WHERE id=?)
        """, (int(time.time()), delivery_id))
        self.db.execute("DELETE FROM outbox WHERE id = ?", (delivery_id,))
