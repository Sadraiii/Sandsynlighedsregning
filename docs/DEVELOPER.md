# Developer guide

## Architecture

```
Tauri window (React UI)  --HTTP 127.0.0.1:8765-->  FastAPI backend  -->  SQLite (+FTS5)
                                                         |
                                                         +--> store/<sha256>.<ext> (read-only originals)
```

The Tauri shell (`app/src-tauri/src/lib.rs`) spawns `python -m dtu02405 serve`
on start and kills it on exit. The backend binds to loopback only and installs
an offline guard (`dtu02405/offline.py`) that makes any non-loopback socket
connection raise `NetworkBlocked`.

## Import pipeline (`backend/dtu02405/ingest/`)

1. `metadata.classify(filename)`: recognises the course naming scheme
   (`eks17_12_20.pdf`, `kort17_12_24.pdf`, `losn18_8_16.pdf`, `pit4_2_9.pdf`,
   `slide6.pdf`, `uge3.laesevejledning.html` ...) and assigns kind, language,
   exam key (ISO date or `practice-N`), Pitman reference, week and source
   priority (1 = DTU website ... 7 = external, per the project brief).
2. `store.put`: copies the file to `store/<sha256><ext>`, read-only.
   Re-importing identical bytes is a no-op.
3. `extract.extract`: per-page text with PyMuPDF (HTML and text files are one
   page). Pages under 40 characters count as empty; `text_status` is `full`,
   `partial` or `none`, and partial/none raise an import issue asking for OCR.
4. Pages are stored with `fix_pdf_artifacts` applied and indexed in `page_fts`
   with `for_search` applied.
5. Exam papers go through `exams.split_exam`: `Opgave N` / `Problem N` starts a
   problem (shared context), `Spørgsmål M` / `Question M` a question, and
   `k 2` lines are option markers (the check box glyph extracts as "2").
   Options must appear in order 1, 2, 3 ... so stacked fractions are not
   mistaken for markers. `validate` reports anything odd; those questions get
   `parse_ok = 0` and the UI tells the user to check the original page.
6. Answer keys and solutions go through `answers.extract_answers`, which tries
   three formats (short key grid, 2003-2004 "Spørgsmål N) A P%", worked
   solutions with phrases such as "Answer 5 is correct") and keeps the one with
   the most answers. Answers are stored per source in `official_answer`; when
   two sources disagree, the import report lists it and the UI shows
   "Official sources disagree" instead of picking one.

### Text artefacts handled by `textnorm.py`

- LaTeX ring accent: `p˚a` / `pa˚` -> `på`. Must run **before** NFKC, which
  splits U+02DA into a space and a combining ring.
- Ligatures (`ﬁ`, `ﬂ`) and hyphenated line breaks.
- Queries pasted by the user go through the same `for_search`, so pasted text
  and indexed text match.

## Search (`backend/dtu02405/search/fts.py`)

SQLite FTS5 with `unicode61 remove_diacritics 2`, ranked by BM25. Queries of up
to 4 words require every word (AND); longer pasted text becomes an OR over its
distinctive words (common Danish/English words and single digits dropped).
Question ranking weights the question stem above shared problem text and
options.

## Database

`backend/dtu02405/db/schema.sql`. Key tables: `source_document`, `page`,
`exam`, `question`, `answer_option`, `official_answer`, `topic` (Pitman
chapter/section tree from `seed/taxonomy.json`), `classification` (empty until
Phase 2), `import_issue`. The FTS tables are contentless; their rowids are
`page.id` and `question.id`.

## API

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/health` | liveness |
| GET | `/self-check` | offline guard, DB, FTS, originals present, counts |
| GET | `/search?q=&kinds=&language=&year_from=&year_to=&limit=` | questions + pages |
| GET | `/questions/{id}` | question, options, official answers, solution pages |
| GET | `/exams`, `/exams/{id}/questions` | exam archive |
| GET | `/documents`, `/documents/{id}` | library |
| GET | `/documents/{id}/pages/{n}` | indexed text of one page |
| GET | `/documents/{id}/file` | the original file |
| POST | `/import` `{"paths": [...]}` | import files/folders |
| GET | `/import/issues` | indexing report |
| GET | `/topics` | Pitman taxonomy |

## Tests

```bash
cd backend && pytest          # parsers, import, search, API, offline guard
cd app && npm run typecheck && npm test && npm run build
cd app/src-tauri && cargo check
```

Backend tests build small synthetic PDFs with PyMuPDF. Never add course PDFs to
the repository: it is public and the material is copyrighted.

Against the real 2026 course download (455 files) the importer currently
produces 450 documents, 5,181 pages, 20 exams, 720 questions and 689 official
answers in about 8 seconds, with these known review items:

- `eks18_8_16.pdf` question 28: options are typeset as a formula layout, only 4 parsed.
- `exam18_12_19.pdf` question 27: no extractable question text.
- `losn30_5_16.pdf`: answer to question 24 not recognised (29/30).
- `losn16_12_04.pdf` and many old `pit*.pdf` solutions: scanned, need OCR.

Where both a short key and a worked solution exist (15/12/2023, 16/12/2022,
18/12/2019, 18/8/2016) they agree on all 30 answers.

## Performance tests and `bench`

Perf tests are opt-in (`addopts = -m "not perf"` in `pyproject.toml`, so a plain
`pytest` skips them). They build a deterministic synthetic collection shaped like
the real one (`tests/perf/corpus.py`: 21 sittings x da/en with 30 questions each,
answer keys, worked solutions, 280 `pit*.pdf`, 30 slide decks, lessons, HTML
guides; 460 documents, 5,205 pages, ~13 s to generate), import it once per session
and check the budgets in `tests/perf/test_perf.py`:

| Budget | Limit |
| --- | --- |
| full import | < 60 s |
| keyword search p95 (direct and via `/search`) | < 100 ms |
| pasted / filtered search p95 | < 300 ms |
| `/questions/{id}` p95 | < 50 ms |
| `/self-check` (and `/readiness` if present) | < 2 s |
| pasting a question finds it in the top 3 | >= 95 % |

```bash
cd backend && pytest -m perf -s     # -s prints the full report; ~45 s
DTU02405_PERF_CACHE=/tmp/perfcache pytest -m perf   # keep the generated PDFs between runs
```

`python -m dtu02405 bench` runs the same measurements against any library.
Query sets are drawn from the library itself: 60 short keyword queries (1-4
words), 60 pasted questions (problem + stem + options run through `paste_ify`:
`p˚a`, `ﬁ` ligatures, `1 5` fractions, hard line breaks, cut to 300-1500 chars)
and 60 filtered queries (kinds / language / year range).

On Windows against the real library (PowerShell, from `backend\`):

```powershell
# Read-only: benchmarks the library the app uses (default data dir) or the one given.
python -m dtu02405 bench --data-dir "$env:APPDATA\dtu02405" --json bench.json
# Import a folder into a fresh temporary data dir (never the real one), then benchmark it.
python -m dtu02405 bench --import C:\path\to\02405-download --json bench-import.json
```

`--data-dir` only reads (the bench opens SQLite in read-only mode where possible;
the API it drives only runs SELECTs). Peak RSS is read with `resource` on
Linux/macOS and `GetProcessMemoryInfo` on Windows. Self-retrieval reports rank 1,
top 3 and top 10 for the exact question, and also counts the same exam and
question number in the other language as a hit.

Numbers on the synthetic collection (Linux container, 4 cores, Python 3.13):

| Measure | Result |
| --- | --- |
| cold import / re-import (all duplicates) | 7.3 s / 0.02 s |
| `create_app` / fresh process to app | 10 ms / 0.37 s |
| `/self-check` | 163 ms (first call 224 ms) |
| keyword search p50 / p95 (API) | 14.9 / 19.9 ms |
| pasted search p50 / p95 (API) | 69.5 / 114 ms |
| filtered search p50 / p95 (API) | 17.4 / 73 ms |
| `/questions/{id}` p95 | 5.0 ms |
| `/documents` p95 | 14 ms |
| self-retrieval rank 1 / top 3 | 98.3 % / 100 % |
| DB / file store / peak RSS | 16.8 MiB / 6.3 MiB / 108 MiB |

Pasted-query time is dominated by the page search (`search_pages` ~52 ms p50,
~89 ms p95 versus ~8 / 12 ms for `search_questions`): a long paste becomes an OR
of up to 64 terms and FTS5 scores every page that matches any of them.

## Conventions

- Python: type hints everywhere, standard library + the pinned dependencies only.
- TypeScript: `strict` and `noUncheckedIndexedAccess`.
- No UI element without a working backend behind it.
