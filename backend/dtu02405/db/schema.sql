-- DTU 02405 study app: SQLite schema, version 2.
-- Original PDFs are never stored here; they live read-only in the content store
-- (store/<sha256>.pdf). Every derived row points back to a document and page.

PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS schema_version (version INTEGER NOT NULL);

-- One row per imported file version. Re-importing changed bytes adds a row.
CREATE TABLE IF NOT EXISTS source_document (
    id               INTEGER PRIMARY KEY,
    sha256           TEXT NOT NULL UNIQUE,
    original_filename TEXT NOT NULL,
    url              TEXT,
    category         TEXT NOT NULL,      -- see ingest/metadata.py CATEGORIES
    kind             TEXT NOT NULL,      -- exam, exam_solution, answer_key, exercise_solution, slides, ...
    language         TEXT,               -- da / en / NULL when unknown
    academic_year    INTEGER,
    exam_date        TEXT,               -- ISO date for exam papers and their solutions
    identifier       TEXT,               -- e.g. "Exam 17/12/2020", "Pitman 4.2.9", "Lecture 6"
    pitman_ref       TEXT,               -- exercise or section reference
    week             INTEGER,
    source_priority  INTEGER NOT NULL,   -- 1 = highest (official DTU), 7 = external reference
    is_official      INTEGER NOT NULL DEFAULT 1,
    page_count       INTEGER NOT NULL DEFAULT 0,
    text_status      TEXT NOT NULL,      -- full / partial / none
    imported_at      TEXT NOT NULL,
    superseded_by    INTEGER REFERENCES source_document(id)
);

CREATE TABLE IF NOT EXISTS page (
    id           INTEGER PRIMARY KEY,
    document_id  INTEGER NOT NULL REFERENCES source_document(id) ON DELETE CASCADE,
    page_no      INTEGER NOT NULL,        -- original page number, 1-based
    text         TEXT NOT NULL,
    text_method  TEXT NOT NULL,           -- pymupdf / ocr / manual
    char_count   INTEGER NOT NULL,
    UNIQUE (document_id, page_no)
);

CREATE TABLE IF NOT EXISTS exam (
    id          INTEGER PRIMARY KEY,
    exam_date   TEXT NOT NULL UNIQUE,     -- ISO date, or 'practice-1' / 'practice-2'
    label       TEXT NOT NULL,            -- "17 Dec 2020"
    sitting     TEXT NOT NULL             -- december / may / august / practice
);

CREATE TABLE IF NOT EXISTS question (
    id             INTEGER PRIMARY KEY,
    exam_id        INTEGER NOT NULL REFERENCES exam(id) ON DELETE CASCADE,
    document_id    INTEGER NOT NULL REFERENCES source_document(id) ON DELETE CASCADE,
    language       TEXT NOT NULL,
    question_no    INTEGER NOT NULL,      -- "Spørgsmål" number, 1..30
    problem_no     INTEGER,               -- "Opgave" number; can differ from question_no
    problem_text   TEXT NOT NULL,
    stem_text      TEXT NOT NULL,
    page_start     INTEGER NOT NULL,
    page_end       INTEGER NOT NULL,
    parse_ok       INTEGER NOT NULL DEFAULT 1,
    UNIQUE (exam_id, language, question_no)
);

CREATE TABLE IF NOT EXISTS answer_option (
    id           INTEGER PRIMARY KEY,
    question_id  INTEGER NOT NULL REFERENCES question(id) ON DELETE CASCADE,
    option_no    INTEGER NOT NULL,        -- 1..6, 6 = "Ved ikke"
    text         TEXT NOT NULL,
    UNIQUE (question_id, option_no)
);

-- Official answers. Several sources may answer the same question; all are kept
-- so disagreements surface in the indexing report instead of being hidden.
CREATE TABLE IF NOT EXISTS official_answer (
    id             INTEGER PRIMARY KEY,
    exam_id        INTEGER NOT NULL REFERENCES exam(id) ON DELETE CASCADE,
    question_no    INTEGER NOT NULL,
    option_no      INTEGER NOT NULL,
    pct_correct    INTEGER,               -- share of students answering correctly, when published
    document_id    INTEGER NOT NULL REFERENCES source_document(id) ON DELETE CASCADE,
    page_no        INTEGER NOT NULL,
    excerpt        TEXT NOT NULL,
    provenance     TEXT NOT NULL,         -- official_answer_key / official_exam_solution
    UNIQUE (exam_id, question_no, document_id)
);

-- Taxonomy tree: chapter > Pitman section > problem type.
CREATE TABLE IF NOT EXISTS topic (
    id             INTEGER PRIMARY KEY,
    parent_id      INTEGER REFERENCES topic(id),
    level          TEXT NOT NULL,         -- chapter / section / problem_type
    code           TEXT NOT NULL UNIQUE,  -- "4", "4.2", "4.2.memoryless"
    name_en        TEXT NOT NULL,
    name_da        TEXT,
    pitman_pages   TEXT
);

CREATE TABLE IF NOT EXISTS classification (
    id           INTEGER PRIMARY KEY,
    target_type  TEXT NOT NULL,           -- question / document
    target_id    INTEGER NOT NULL,
    topic_id     INTEGER NOT NULL REFERENCES topic(id),
    role         TEXT NOT NULL DEFAULT 'primary',
    method       TEXT NOT NULL,           -- manual / rule / model
    confidence   REAL,
    reviewed     INTEGER NOT NULL DEFAULT 0,
    UNIQUE (target_type, target_id, topic_id)
);

CREATE TABLE IF NOT EXISTS import_issue (
    id           INTEGER PRIMARY KEY,
    document_id  INTEGER REFERENCES source_document(id) ON DELETE CASCADE,
    filename     TEXT NOT NULL,
    severity     TEXT NOT NULL,           -- error / review / info
    message      TEXT NOT NULL,
    created_at   TEXT NOT NULL,
    resolved     INTEGER NOT NULL DEFAULT 0
);

-- Full-text index over pages and over exam questions. unicode61 with
-- remove_diacritics keeps Danish search tolerant of accent artefacts.
CREATE VIRTUAL TABLE IF NOT EXISTS page_fts USING fts5(
    text, content='', contentless_delete=1,
    tokenize = 'unicode61 remove_diacritics 2'
);

CREATE VIRTUAL TABLE IF NOT EXISTS question_fts USING fts5(
    problem_text, stem_text, options_text, content='', contentless_delete=1,
    tokenize = 'unicode61 remove_diacritics 2'
);

CREATE INDEX IF NOT EXISTS idx_page_doc ON page(document_id);
CREATE INDEX IF NOT EXISTS idx_question_exam ON question(exam_id);
CREATE INDEX IF NOT EXISTS idx_answer_exam ON official_answer(exam_id, question_no);
CREATE INDEX IF NOT EXISTS idx_doc_kind ON source_document(kind, exam_date);

-- ---------------------------------------------------------------------------
-- Version 2: learning mode (practice, flashcards, weakness tracking, exam
-- simulator). Everything the student does is stored locally here; nothing is
-- sent anywhere. Statements are idempotent so v1 databases migrate in place.
-- ---------------------------------------------------------------------------

-- One row per answered question, from practice mode or the exam simulator.
CREATE TABLE IF NOT EXISTS attempt (
    id               INTEGER PRIMARY KEY,
    question_id      INTEGER NOT NULL REFERENCES question(id) ON DELETE CASCADE,
    mode             TEXT NOT NULL,          -- practice / exam
    exam_session_id  INTEGER REFERENCES exam_session(id) ON DELETE CASCADE,
    chosen_option    INTEGER NOT NULL,       -- 1..6, 6 = "Ved ikke"
    correct_option   INTEGER,                -- agreed official answer, NULL if none/disagreeing
    is_correct       INTEGER,                -- 1 / 0, NULL when no agreed answer
    score            INTEGER NOT NULL,       -- +5 / -1 / 0 (see learning/scoring.py)
    hints_used       INTEGER NOT NULL DEFAULT 0,
    time_ms          INTEGER,
    answered_at      TEXT NOT NULL
);

-- Flashcards: seeded from seed/flashcards.json (source = 'seed') or added by the user.
CREATE TABLE IF NOT EXISTS flashcard (
    id           INTEGER PRIMARY KEY,
    slug         TEXT NOT NULL UNIQUE,       -- stable id from the seed file
    deck         TEXT NOT NULL,              -- definition / formula / distribution / recognition
    topic_code   TEXT,                       -- topic.code, e.g. "4.2"
    front        TEXT NOT NULL,
    back         TEXT NOT NULL,
    reference    TEXT,                       -- e.g. "Pitman 4.2, p. 278"
    source       TEXT NOT NULL DEFAULT 'seed'
);

-- Spaced-repetition state per card (SM-2 style).
CREATE TABLE IF NOT EXISTS flashcard_review (
    card_id          INTEGER PRIMARY KEY REFERENCES flashcard(id) ON DELETE CASCADE,
    ease             REAL NOT NULL DEFAULT 2.5,
    interval_days    REAL NOT NULL DEFAULT 0,
    reps             INTEGER NOT NULL DEFAULT 0,
    lapses           INTEGER NOT NULL DEFAULT 0,
    due_at           TEXT NOT NULL,
    last_reviewed_at TEXT,
    last_grade       INTEGER
);

-- Exam simulator sessions: 30 questions, timer, +5/-1 scoring.
CREATE TABLE IF NOT EXISTS exam_session (
    id            INTEGER PRIMARY KEY,
    source        TEXT NOT NULL,              -- 'exam:<exam_id>' or 'mixed'
    language      TEXT,
    duration_s    INTEGER NOT NULL,
    started_at    TEXT NOT NULL,
    finished_at   TEXT,
    score         INTEGER,
    max_score     INTEGER,
    settings_json TEXT NOT NULL DEFAULT '{}'
);

CREATE TABLE IF NOT EXISTS exam_session_question (
    session_id     INTEGER NOT NULL REFERENCES exam_session(id) ON DELETE CASCADE,
    position       INTEGER NOT NULL,          -- 1..30
    question_id    INTEGER NOT NULL REFERENCES question(id) ON DELETE CASCADE,
    chosen_option  INTEGER,                   -- NULL = not answered yet (scored as 6 on submit)
    flagged        INTEGER NOT NULL DEFAULT 0,
    answered_at    TEXT,
    PRIMARY KEY (session_id, position)
);

CREATE INDEX IF NOT EXISTS idx_attempt_question ON attempt(question_id);
CREATE INDEX IF NOT EXISTS idx_attempt_session ON attempt(exam_session_id);
CREATE INDEX IF NOT EXISTS idx_classification_target ON classification(target_type, target_id);
