-- Schema version 2: taxonomy tags and rule-based classification.
-- topic keeps the Pitman tree (chapter > section > problem_type); tag holds the
-- cross-cutting labels (distribution, method, answer_form, trap).

CREATE TABLE IF NOT EXISTS tag (
    id        INTEGER PRIMARY KEY,
    kind      TEXT NOT NULL,              -- distribution / method / answer_form / trap
    code      TEXT NOT NULL,              -- "exponential", "complement", ...
    name_en   TEXT NOT NULL,
    name_da   TEXT,
    note      TEXT,                       -- parameterisation notes, e.g. exponential uses rate λ
    UNIQUE (kind, code)
);

CREATE TABLE IF NOT EXISTS question_tag (
    id           INTEGER PRIMARY KEY,
    question_id  INTEGER NOT NULL REFERENCES question(id) ON DELETE CASCADE,
    tag_id       INTEGER NOT NULL REFERENCES tag(id) ON DELETE CASCADE,
    method       TEXT NOT NULL,           -- manual / rule
    confidence   REAL,
    evidence     TEXT,                    -- JSON list of matched phrases
    reviewed     INTEGER NOT NULL DEFAULT 0,
    UNIQUE (question_id, tag_id)
);

-- One row per classifier run over a question: overall confidence and the review flag.
CREATE TABLE IF NOT EXISTS classification_run (
    id                 INTEGER PRIMARY KEY,
    question_id        INTEGER NOT NULL UNIQUE REFERENCES question(id) ON DELETE CASCADE,
    classifier_version TEXT NOT NULL,
    confidence         REAL NOT NULL,     -- 0..1 for the primary section
    needs_review       INTEGER NOT NULL,  -- 1 when confidence is low, topics tie or nothing matched
    review_reason      TEXT,
    created_at         TEXT NOT NULL
);

ALTER TABLE classification ADD COLUMN evidence TEXT;       -- JSON list of matched phrases
ALTER TABLE classification ADD COLUMN needs_review INTEGER NOT NULL DEFAULT 0;

CREATE INDEX IF NOT EXISTS idx_class_target ON classification(target_type, target_id);
CREATE INDEX IF NOT EXISTS idx_class_topic ON classification(topic_id);
CREATE INDEX IF NOT EXISTS idx_qtag_question ON question_tag(question_id);
