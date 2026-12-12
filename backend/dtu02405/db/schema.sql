-- DTU 02405 study app: SQLite schema, version 1.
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
