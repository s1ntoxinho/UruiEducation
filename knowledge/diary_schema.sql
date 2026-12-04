PRAGMA foreign_keys = ON;

CREATE TABLE metadata (
    name TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE school_years (
    year_id INTEGER PRIMARY KEY,
    student_id INTEGER NOT NULL,
    student_name TEXT NOT NULL,
    grade INTEGER NOT NULL CHECK (grade BETWEEN 1 AND 11),
    class_name TEXT NOT NULL,
    name TEXT NOT NULL,
    starts_on TEXT NOT NULL,
    ends_on TEXT NOT NULL
);

CREATE TABLE subjects (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE,
    program_url TEXT NOT NULL
);

CREATE TABLE diary_weeks (
    year_id INTEGER NOT NULL REFERENCES school_years(year_id),
    week_start TEXT NOT NULL,
    quarter INTEGER NOT NULL CHECK (quarter BETWEEN 1 AND 4),
    payload TEXT NOT NULL CHECK (json_valid(payload)),
    PRIMARY KEY (year_id, week_start),
    UNIQUE (week_start)
);

CREATE TABLE assignment_cards (
    id INTEGER PRIMARY KEY,
    year_id INTEGER NOT NULL,
    week_start TEXT NOT NULL,
    subject_id INTEGER NOT NULL REFERENCES subjects(id),
    topic TEXT NOT NULL,
    assigned_on TEXT NOT NULL,
    submitted_on TEXT,
    payload TEXT NOT NULL CHECK (json_valid(payload)),
    FOREIGN KEY (year_id, week_start) REFERENCES diary_weeks(year_id, week_start)
);

CREATE TABLE attachment_files (
    id INTEGER PRIMARY KEY,
    assignment_id INTEGER NOT NULL REFERENCES assignment_cards(id),
    filename TEXT NOT NULL,
    content TEXT NOT NULL
);

CREATE TABLE api_documents (
    path TEXT NOT NULL,
    document_key TEXT NOT NULL,
    payload TEXT NOT NULL CHECK (json_valid(payload)),
    PRIMARY KEY (path, document_key)
);

-- The regional API format of period totals is not verified. These are local results.
CREATE TABLE period_marks (
    year_id INTEGER NOT NULL REFERENCES school_years(year_id),
    subject_id INTEGER NOT NULL REFERENCES subjects(id),
    quarter INTEGER NOT NULL CHECK (quarter BETWEEN 0 AND 4),
    mark INTEGER NOT NULL CHECK (mark BETWEEN 2 AND 5),
    PRIMARY KEY (year_id, subject_id, quarter)
);

CREATE VIEW diary_entries AS
SELECT w.year_id, y.name AS school_year, y.student_id, y.student_name, y.grade,
       w.week_start, w.quarter, c.subject_id, s.name AS subject, c.topic,
       c.id AS assignment_id, json_extract(a.value, '$.typeId') AS type_id,
       json_extract(a.value, '$.assignmentName') AS assignment,
       c.assigned_on, substr(json_extract(a.value, '$.dueDate'), 1, 10) AS due_on,
       c.submitted_on, json_extract(a.value, '$.mark.mark') AS mark,
       coalesce(json_extract(a.value, '$.mark.dutyMark'), 0) AS is_duty,
       json_extract(a.value, '$.weight') AS weight,
       json_extract(a.value, '$.markComment.name') AS comment
FROM diary_weeks AS w
JOIN school_years AS y ON y.year_id = w.year_id
JOIN json_each(w.payload, '$.weekDays') AS d
JOIN json_each(d.value, '$.lessons') AS l
JOIN json_each(l.value, '$.assignments') AS a
JOIN assignment_cards AS c ON c.id = json_extract(a.value, '$.id')
JOIN subjects AS s ON s.id = c.subject_id;

CREATE VIEW homework AS SELECT * FROM diary_entries WHERE type_id = 3;

CREATE VIEW gradebook AS SELECT * FROM diary_entries WHERE mark IS NOT NULL;
