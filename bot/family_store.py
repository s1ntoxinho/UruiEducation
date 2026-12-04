import json


TASK_SCHEMA = """
CREATE TABLE IF NOT EXISTS family_tasks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    child_id INTEGER NOT NULL REFERENCES profiles(chat_id),
    title TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open','submitted','confirmed')),
    completed_at TEXT,
    due_day TEXT,
    reviewed_at INTEGER,
    comment TEXT
)
"""

FAMILY_SCHEMA = """
CREATE INDEX IF NOT EXISTS family_tasks_child ON family_tasks(child_id, status, id);

CREATE TABLE IF NOT EXISTS occurrences (
    series INTEGER NOT NULL,
    day TEXT NOT NULL,
    task INTEGER UNIQUE,
    notified INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (series, day)
);

CREATE TABLE IF NOT EXISTS family_day_plans (
    child_id INTEGER NOT NULL REFERENCES profiles(chat_id),
    day TEXT NOT NULL,
    study_day TEXT NOT NULL,
    mode TEXT NOT NULL CHECK (mode IN ('pending','joint','ai')),
    available_at TEXT,
    PRIMARY KEY (child_id, day)
);
CREATE TABLE IF NOT EXISTS family_daily (
    child_id INTEGER PRIMARY KEY REFERENCES profiles(chat_id),
    send_at TEXT NOT NULL,
    last_day TEXT
);

CREATE TABLE IF NOT EXISTS family_checks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    child_id INTEGER NOT NULL REFERENCES profiles(chat_id),
    topic TEXT NOT NULL,
    starts_at TEXT NOT NULL,
    mode TEXT NOT NULL CHECK (mode IN ('joint','ai')),
    status TEXT NOT NULL DEFAULT 'scheduled' CHECK (status IN ('scheduled','completed','cancelled')),
    notified INTEGER NOT NULL DEFAULT 0 CHECK (notified IN (0,1)),
    report_id INTEGER REFERENCES reports(id)
);
CREATE INDEX IF NOT EXISTS family_checks_due ON family_checks(status, notified, starts_at);

CREATE TABLE IF NOT EXISTS reward_goals (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    child_id INTEGER NOT NULL REFERENCES profiles(chat_id),
    prize TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active','ready','granted','cancelled'))
);
CREATE UNIQUE INDEX IF NOT EXISTS one_open_goal
    ON reward_goals(child_id) WHERE status IN ('active','ready');
CREATE TABLE IF NOT EXISTS reward_topics (
    goal_id INTEGER NOT NULL REFERENCES reward_goals(id),
    position INTEGER NOT NULL,
    topic TEXT NOT NULL,
    topic_key TEXT NOT NULL,
    school_ready INTEGER NOT NULL DEFAULT 1 CHECK (school_ready IN (0,1)),
    passed_report_id INTEGER REFERENCES reports(id),
    PRIMARY KEY (goal_id, position),
    UNIQUE (goal_id, topic_key)
);

CREATE TABLE IF NOT EXISTS gift_offers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    child_id INTEGER NOT NULL REFERENCES profiles(chat_id),
    author INTEGER NOT NULL REFERENCES profiles(chat_id),
    goal_id INTEGER REFERENCES reward_goals(id),
    choices TEXT NOT NULL,
    selected TEXT,
    cancelled INTEGER NOT NULL DEFAULT 0 CHECK (cancelled IN (0,1))
);
CREATE UNIQUE INDEX IF NOT EXISTS one_pending_gift_offer
    ON gift_offers(child_id) WHERE selected IS NULL AND cancelled=0;
CREATE INDEX IF NOT EXISTS gift_choice_history ON gift_offers(child_id, id DESC);

CREATE TABLE IF NOT EXISTS gift_drafts (
    child_id INTEGER PRIMARY KEY REFERENCES profiles(chat_id),
    choices TEXT NOT NULL DEFAULT '[]',
    revision INTEGER NOT NULL DEFAULT 0,
    input_until INTEGER NOT NULL DEFAULT 0
);
"""


class FamilyStore:
    def __init__(self, db):
        self.db = db
        self.prepare_tasks()
        self.db.executescript(FAMILY_SCHEMA)
        # Retire old child-authored lists that were still awaiting a choice.
        with self.db:
            self.db.execute("UPDATE gift_offers SET cancelled=1 WHERE author=child_id AND selected IS NULL AND cancelled=0")

    def prepare_tasks(self):
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            fields = {row["name"] for row in self.db.execute("PRAGMA table_info(family_tasks)")}
            if "state" in fields:
                self.db.execute("ALTER TABLE family_tasks RENAME TO family_tasks_legacy")
                self.db.execute(TASK_SCHEMA)
                self.db.execute("""
                    INSERT INTO family_tasks (id, child_id, title, status, completed_at, due_day, reviewed_at, comment)
                    SELECT id, child_id, title, state, strftime('%Y-%m-%dT%H:%M:%SZ', submitted_at, 'unixepoch'),
                           due_day, reviewed_at, comment FROM family_tasks_legacy
                """)
                self.db.execute("DROP TABLE family_tasks_legacy")
            elif not fields:
                self.db.execute(TASK_SCHEMA)
            else:
                for name, datatype in (("due_day", "TEXT"), ("reviewed_at", "INTEGER"), ("comment", "TEXT")):
                    if name not in fields:
                        self.db.execute(f"ALTER TABLE family_tasks ADD COLUMN {name} {datatype}")

    def children(self, parent_id):
        return self.db.execute("SELECT * FROM profiles WHERE parent_id = ? AND role = 'child' ORDER BY chat_id", (parent_id,)).fetchall()

    def create_task(self, child_id, title, due_day=None):
        return self.db.execute(
            "INSERT INTO family_tasks (child_id,title,due_day) VALUES (?,?,?) RETURNING id",
            (child_id, title, due_day),
        ).fetchone()[0]

    def tasks(self, child_id, day=None, *, only_open=False):
        return self.db.execute("""
            SELECT t.* FROM family_tasks AS t
            LEFT JOIN occurrences AS o ON o.task=t.id
            WHERE t.child_id=? AND (
                t.status='open' OR (NOT ? AND (t.due_day=? OR substr(t.completed_at,1,10)=?))
            )
                AND (o.task IS NULL OR o.day=?)
            ORDER BY t.id
        """, (child_id, only_open, day, day, day)).fetchall()

    def submit_task(self, child_id, task_id, completed_at, today):
        return self.db.execute("""
            UPDATE family_tasks SET status='submitted', completed_at=?
            WHERE id=? AND child_id=? AND status='open'
                AND NOT EXISTS (SELECT 1 FROM occurrences WHERE task=family_tasks.id AND day!=?)
            RETURNING *
        """, (completed_at, task_id, child_id, today)).fetchone()

    def review_task(self, parent_id, task_id, reviewed_at, note):
        return self.db.execute("""
            UPDATE family_tasks SET status='confirmed', reviewed_at=?, comment=?
            WHERE id=? AND status IN ('submitted','confirmed')
                AND child_id IN (SELECT chat_id FROM profiles WHERE parent_id=? AND role='child')
                AND (reviewed_at IS NULL OR (? != '' AND COALESCE(comment, '') != ?))
            RETURNING *
        """, (reviewed_at, note, task_id, parent_id, note, note)).fetchone()

    def ensure_plan(self, child_id, day, study_day):
        self.db.execute("""
            INSERT INTO family_day_plans VALUES (?,?,?,'pending',NULL)
            ON CONFLICT (child_id,day) DO UPDATE SET study_day=excluded.study_day, mode='pending', available_at=NULL
            WHERE family_day_plans.study_day!=excluded.study_day
        """, (child_id, day, study_day))
        return self.plan(child_id, day)

    def plan(self, child_id, day):
        return self.db.execute("SELECT * FROM family_day_plans WHERE child_id=? AND day=?", (child_id, day)).fetchone()

    def choose_plan(self, child_id, day, mode, available_at):
        return self.db.execute("""
            UPDATE family_day_plans SET mode=?, available_at=? WHERE child_id=? AND day=? RETURNING *
        """, (mode, available_at, child_id, day)).fetchone()

    def daily(self, child_id, send_at):
        if send_at is None:
            self.db.execute("DELETE FROM family_daily WHERE child_id=?", (child_id,))
        else:
            self.db.execute("""
                INSERT INTO family_daily (child_id,send_at) VALUES (?,?)
                ON CONFLICT (child_id) DO UPDATE SET send_at=excluded.send_at
            """, (child_id, send_at))

    def due_daily(self, day, clock):
        return self.db.execute("""
            SELECT p.* FROM family_daily d JOIN profiles p ON p.chat_id=d.child_id
            WHERE send_at <= ? AND (last_day IS NULL OR last_day != ?) ORDER BY send_at LIMIT 20
        """, (clock, day)).fetchall()

    def mark_daily(self, child_id, day):
        return self.db.execute("""
            UPDATE family_daily SET last_day=? WHERE child_id=? AND (last_day IS NULL OR last_day!=?) RETURNING child_id
        """, (day, child_id, day)).fetchone() is not None

    def schedule(self, child_id, topic, starts_at, mode):
        return self.db.execute("""
            INSERT INTO family_checks (child_id,topic,starts_at,mode) VALUES (?,?,?,?) RETURNING id
        """, (child_id, topic, starts_at, mode)).fetchone()[0]

    def check(self, child_id, check_id):
        return self.db.execute("SELECT * FROM family_checks WHERE child_id=? AND id=?", (child_id, check_id)).fetchone()

    def upcoming(self, child_id):
        return self.db.execute("""
            SELECT * FROM family_checks WHERE child_id=? AND status='scheduled' ORDER BY starts_at,id LIMIT 12
        """, (child_id,)).fetchall()

    def due_checks(self, instant):
        return self.db.execute("""
            SELECT s.*, p.parent_id FROM family_checks s JOIN profiles p ON p.chat_id=s.child_id
            WHERE s.status='scheduled' AND s.notified=0 AND s.starts_at<=? ORDER BY s.starts_at LIMIT 30
        """, (instant,)).fetchall()

    def mark_notified(self, check_id):
        return self.db.execute("""
            UPDATE family_checks SET notified=1 WHERE id=? AND notified=0 AND status='scheduled' RETURNING id
        """, (check_id,)).fetchone() is not None

    def cancel_check(self, parent_id, check_id):
        return self.db.execute("""
            UPDATE family_checks SET status='cancelled' WHERE id=? AND status='scheduled'
            AND child_id IN (SELECT chat_id FROM profiles WHERE parent_id=?) RETURNING *
        """, (check_id, parent_id)).fetchone()

    def complete_check(self, child_id, check_id, report_id):
        self.db.execute("""
            UPDATE family_checks SET status='completed', report_id=?
            WHERE id=? AND child_id=? AND status='scheduled'
        """, (report_id, check_id, child_id))

    def gift_draft(self, child_id):
        self.db.execute("INSERT OR IGNORE INTO gift_drafts(child_id) VALUES (?)", (child_id,))
        return self.db.execute("SELECT * FROM gift_drafts WHERE child_id=?", (child_id,)).fetchone()

    def save_gift_draft(self, child_id, choices):
        self.db.execute("""
            UPDATE gift_drafts SET choices=?,revision=revision+1,input_until=0 WHERE child_id=?
        """, (json.dumps(choices, ensure_ascii=False), child_id))

    def stop_gift_entry(self, parent_id):
        return self.db.execute("""
            UPDATE gift_drafts SET input_until=0 WHERE input_until!=0
                AND child_id IN (SELECT chat_id FROM profiles WHERE parent_id=? AND role='child')
        """, (parent_id,)).rowcount > 0

    def start_gift_entry(self, parent_id, child_id, expires):
        self.stop_gift_entry(parent_id)
        self.db.execute("UPDATE gift_drafts SET input_until=? WHERE child_id=?", (expires, child_id))

    def gift_entry(self, parent_id, now):
        return self.db.execute("""
            SELECT d.* FROM gift_drafts d JOIN profiles p ON p.chat_id=d.child_id
            WHERE p.parent_id=? AND p.role='child' AND d.input_until>?
        """, (parent_id, now)).fetchone()

    def pending_gifts(self, child_id):
        return self.db.execute("""
            SELECT * FROM gift_offers WHERE child_id=? AND selected IS NULL AND cancelled=0
        """, (child_id,)).fetchone()

    def agreed_gift(self, child_id):
        return self.db.execute("""
            SELECT id, selected FROM (
                SELECT id, selected, goal_id FROM gift_offers WHERE child_id=? AND selected IS NOT NULL
                ORDER BY id DESC LIMIT 1
            ) WHERE goal_id IS NULL
        """, (child_id,)).fetchone()

    def offer_gifts(self, child_id, author, choices):
        return self.db.execute("""
            INSERT INTO gift_offers(child_id, author, choices, goal_id)
            SELECT p.chat_id, p.parent_id, ?, (SELECT id FROM reward_goals
                WHERE child_id=p.chat_id AND status IN ('active','ready'))
            FROM profiles p WHERE p.chat_id=? AND p.parent_id=? AND p.role='child'
            ON CONFLICT(child_id) WHERE selected IS NULL AND cancelled=0 DO NOTHING RETURNING *
        """, (json.dumps(choices, ensure_ascii=False), child_id, author)).fetchone()

    def cancel_gifts(self, child_id):
        return self.db.execute("""
            UPDATE gift_offers SET cancelled=1 WHERE child_id=? AND selected IS NULL AND cancelled=0
            RETURNING *
        """, (child_id,)).fetchone()

    def choose_gift(self, offer_id, chooser, position):
        offer = self.db.execute("""
            UPDATE gift_offers AS o SET selected=json_extract(choices, '$[' || ? || ']')
            WHERE id=? AND selected IS NULL AND cancelled=0
                AND ? >= 0 AND ? < json_array_length(choices)
                AND o.child_id=?
                AND EXISTS (SELECT 1 FROM profiles p WHERE p.chat_id=o.child_id AND p.role='child'
                    AND o.author=p.parent_id)
                AND (goal_id IS NULL OR EXISTS (SELECT 1 FROM reward_goals g WHERE g.id=o.goal_id
                    AND g.child_id=o.child_id AND g.status IN ('active','ready')))
            RETURNING *
        """, (position, offer_id, position, position, chooser)).fetchone()
        if offer and offer["goal_id"] is not None:
            self.db.execute("UPDATE reward_goals SET prize=? WHERE id=?", (offer["selected"], offer["goal_id"]))
        return offer

    def goal(self, child_id, *, history=False):
        return self.db.execute("""
            SELECT * FROM reward_goals
            WHERE child_id=? AND (? OR status IN ('active','ready')) ORDER BY id DESC LIMIT 1
        """, (child_id, history)).fetchone()

    def visible_goal(self, goal_id, viewer_id):
        return self.db.execute("""
            SELECT g.*, p.parent_id FROM reward_goals g JOIN profiles p ON p.chat_id=g.child_id
            WHERE g.id=? AND p.role='child' AND ? IN (g.child_id,p.parent_id)
        """, (goal_id, viewer_id)).fetchone()

    def create_goal(self, child_id, prize, topics):
        row = self.db.execute("""
            INSERT OR IGNORE INTO reward_goals (child_id,prize) VALUES (?,?) RETURNING id
        """, (child_id, prize)).fetchone()
        if row is None:
            return None
        self.db.executemany("INSERT INTO reward_topics (goal_id,position,topic,topic_key,school_ready) VALUES (?,?,?,?,?)", [
            (row[0], position, label, key, ready) for position, (key, label, ready) in enumerate(topics, 1)
        ])
        return self.goal(child_id)

    def goal_topics(self, goal_id):
        return self.db.execute("SELECT * FROM reward_topics WHERE goal_id=? ORDER BY position", (goal_id,)).fetchall()

    def allow_topic(self, goal_id, position):
        return self.db.execute("""
            UPDATE reward_topics SET school_ready=1 WHERE goal_id=? AND position=? AND school_ready=0
            AND goal_id IN (SELECT id FROM reward_goals WHERE status='active') RETURNING topic
        """, (goal_id, position)).fetchone()

    def pass_topic(self, child_id, topic_key, report_id, *, goal_id=None):
        target = self.db.execute("""
            UPDATE reward_topics SET passed_report_id=? WHERE topic_key=? AND passed_report_id IS NULL AND school_ready=1
            AND goal_id IN (SELECT id FROM reward_goals WHERE child_id=? AND status='active' AND (? IS NULL OR id=?))
            RETURNING goal_id
        """, (report_id, topic_key, child_id, goal_id, goal_id)).fetchone()
        if target is None:
            return None
        self.db.execute("""
            UPDATE reward_goals SET status='ready' WHERE id=? AND NOT EXISTS
            (SELECT 1 FROM reward_topics WHERE goal_id=reward_goals.id AND passed_report_id IS NULL)
        """, (target[0],))
        return self.goal(child_id)

    def close_goal(self, child_id, grant, *, goal_id=None):
        status = 'granted' if grant else 'cancelled'
        row = self.db.execute("""
            UPDATE reward_goals SET status=? WHERE child_id=? AND (? IS NULL OR id=?) AND
            (status='ready' OR (?=0 AND status='active'))
            AND (?=0 OR NOT EXISTS (SELECT 1 FROM gift_offers o
                WHERE o.goal_id=reward_goals.id AND o.selected IS NULL AND o.cancelled=0))
            RETURNING *
        """, (status, child_id, goal_id, goal_id, int(grant), int(grant))).fetchone()
        if row:
            self.db.execute("UPDATE gift_offers SET cancelled=1 WHERE goal_id=? AND selected IS NULL", (row["id"],))
        return row

    def weak_topics(self, child_id):
        return self.db.execute("""
            WITH results AS (
                SELECT json_extract(content,'$.school_topic') AS topic,
                       coalesce(json_extract(content,'$.first_score'), json_extract(content,'$.score')) AS score,
                       row_number() OVER (PARTITION BY json_extract(content,'$.school_topic') ORDER BY id DESC) AS recent,
                       id
                FROM reports WHERE child_id=? AND json_extract(content,'$.school_topic') IS NOT NULL
            )
            SELECT topic FROM results WHERE recent=1 AND score<2 ORDER BY id DESC LIMIT 4
        """, (child_id,)).fetchall()
