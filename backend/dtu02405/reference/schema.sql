-- Formula and distribution reference (Phase 3). Kept apart from the main schema
-- so the reference can be reseeded from the bundled JSON without a migration.
CREATE TABLE IF NOT EXISTS reference_meta (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS reference_entry (
    id            INTEGER PRIMARY KEY,
    slug          TEXT NOT NULL UNIQUE,      -- "exponential", "bayes-rule"
    kind          TEXT NOT NULL,             -- distribution / formula
    family        TEXT,                      -- discrete / continuous / joint (distributions), topic group (formulas)
    name_en       TEXT NOT NULL,
    name_da       TEXT,
    pitman_section TEXT NOT NULL,            -- primary Pitman section, e.g. "4.2"
    sort_order    INTEGER NOT NULL,
    body          TEXT NOT NULL              -- full entry as JSON
);

-- Related entries, resolved to ids at load time so broken links fail the load.
CREATE TABLE IF NOT EXISTS reference_link (
    from_id  INTEGER NOT NULL REFERENCES reference_entry(id) ON DELETE CASCADE,
    to_id    INTEGER NOT NULL REFERENCES reference_entry(id) ON DELETE CASCADE,
    PRIMARY KEY (from_id, to_id)
);

CREATE VIRTUAL TABLE IF NOT EXISTS reference_fts USING fts5(
    names, body_text, content='', contentless_delete=1,
    tokenize = 'unicode61 remove_diacritics 2'
);
