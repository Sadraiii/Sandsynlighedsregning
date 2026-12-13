# Developer guide

## Architecture

```
Tauri window (React UI)  --HTTP 127.0.0.1:8765-->  FastAPI backend  -->  SQLite (+FTS5)
                                                         |
                                                         +--> store/<sha256>.<ext> (read-only originals)
```

The Tauri shell (`app/src-tauri/src/lib.rs`) spawns the backend on start
(`python -m dtu02405 serve` in development, the bundled PyInstaller build in the
installed app; see [PACKAGING.md](PACKAGING.md)) and kills it on exit. The backend binds to loopback only and installs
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
   page). Pages under 40 characters count as empty and are OCR'd when
   Tesseract is available (see "OCR" below). `text_status` (`full`, `partial`,
   `none`) reflects the text after OCR; partial/none raise a `review` issue
   asking for OCR.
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

### OCR (`ocr.py`, `reocr.py`)

Scanned PDF pages are OCR'd offline with the Tesseract executable (no Python
OCR dependency). PyMuPDF renders each empty page to a 300 dpi grayscale PNG on
the calling thread; a `ThreadPoolExecutor` (`cpu_count - 1` workers, min 1)
pipes the PNGs to `tesseract stdin stdout -l dan+eng --psm 1|3 tsv`
(`OMP_THREAD_LIMIT=1`, `CREATE_NO_WINDOW` on Windows). The TSV gives the words
and a mean word confidence per page. PyMuPDF's `get_textpage_ocr` fails with
PyMuPDF 1.25.x here, which is why the subprocess is used.

- Locating Tesseract: `DTU02405_TESSERACT` (exe or folder; authoritative, a
  wrong path means unavailable), then the bundled
  `<dir of sys.executable>/tesseract/` or `<sys._MEIPASS>/tesseract/`, then
  `PATH`, then `C:\Program Files\Tesseract-OCR\tesseract.exe`. Language data:
  `DTU02405_TESSDATA`, else `tessdata/` next to the exe, else Tesseract's
  default. `ocr.ocr_available()` returns `(ok, {path, version, languages, ...})`.
- **Bundling contract** for the installer: ship `<backend exe dir>/tesseract/`
  containing `tesseract.exe` + DLLs and `tessdata/` with `eng`, `dan` and
  `osd` traineddata (`osd` enables orientation detection via `--psm 1`).
- `DTU02405_OCR=0` disables OCR at import (the test suite sets this by
  default; `test_ocr.py` enables it). Without Tesseract, import behaves as
  before: empty pages are flagged "needs OCR", nothing crashes.
- OCR'd pages are stored with `text_method = 'ocr'` and indexed like any other
  page, so exam splitting and answer extraction run on OCR text. Pages with
  mean confidence below 70 get an `info` issue ("check the text against the
  original"); no "needs OCR" issue is raised when OCR filled the page.
- Re-OCR an existing library: `python -m dtu02405 ocr --all-missing` (every
  document whose `text_status` is not `full`), `--doc ID ...`, `--force`
  (redo pages OCR'd before). `reocr.ocr_documents(conn, settings, doc_ids,
  force, progress)` replaces the `page` row and its `page_fts` entry
  (contentless FTS5 with `contentless_delete=1`, so delete by rowid works),
  recomputes `text_status`, marks old "needs OCR" / low-confidence issues
  `resolved = 1`, and re-runs answer extraction (keys/solutions without
  answers) or exam splitting (exams without questions). It prints one line per
  document with seconds/page. A failing document is reported and skipped.
- Speed (4-core Linux container, dense A4 text page): about 3.6 s/page with
  one worker, 1.5 s/page with 3 workers. No schema change.

### Text artefacts handled by `textnorm.py`

- LaTeX ring accent: `p˚a` / `pa˚` -> `på`. Must run **before** NFKC, which
  splits U+02DA into a space and a combining ring.
- Ligatures (`ﬁ`, `ﬂ`) and hyphenated line breaks.
- Queries pasted by the user go through the same `for_search`, so pasted text
  and indexed text match.

## Search (`backend/dtu02405/search/`)

Three engines rank candidates separately, then weighted reciprocal-rank fusion
(`hybrid.py`, k = 60) combines them:

| Engine | Module | What it catches |
| --- | --- | --- |
| keyword | `fts.py` | FTS5 `unicode61 remove_diacritics 2`, BM25. Up to 4 words: AND (falls back to OR if nothing matches); longer pasted text: OR over distinctive words. Stem weighted above problem text and options. |
| semantic | `embedding.py`, `vectors.py` | `intfloat/multilingual-e5-small` (384 dims, Danish + English) on ONNX Runtime, no torch. Exact dot product in NumPy over float32 vectors stored in SQLite: a few ms for the whole archive. |
| math | `mathterms.py`, `vectors.py` | Canonical concept tokens (`dist:exponential`, `op:conditional_expectation`, `concept:memoryless`, `sym:phi`, ...) from Danish/English words, symbols (`E(X|Y)`, `Cov`, `Φ`) and typical exam phrasing ("har allerede kørt ... mere"), ranked by BM25 over a small FTS5 table. |

After fusion, a method-aware term adds `METHOD_BONUS × weighted Jaccard` of the
query's and candidate's concepts, so a question that only shares words with the
query sinks below one solved the same way. Pages from official sources get a
small priority boost. Danish and English versions of one question collapse into
one result with `also_in`.

Filters: `language`, `year_from`/`year_to`, `exam_id`, `topics` (taxonomy code
prefix through `classification`, so `4` matches `4.2`), `concepts` (all must be
present), `kinds` (pages). Every result carries `match` with each engine's rank,
the shared concepts and their labels.

**Similar questions** (`similar_questions`, `similar_to_text`) reuse the
engines, leave out the source question's own sitting, and attach a
`method_check`: `same_method`, `related` or `different_method`, labelled "same
keywords, different method" when the keyword engine ranked it high anyway.
Topic tags decide when both questions have them; otherwise core concepts must
overlap and named techniques must agree.

**Index** (`vectors.py`): tables `search_chunk`, `search_embedding`,
`math_fts`, `search_meta`, created by the search module (not `schema.sql`) so
they can be dropped and rebuilt. Units are questions (problem + stem) and
1,000-character page windows with 200 overlap. Incremental by text hash and per
model id: installing the real model re-embeds everything once, re-importing a
changed page re-embeds that page. `python -m dtu02405 import` and `POST
/import` update it; `python -m dtu02405 index` does it on demand.

**Model files** live in `<data_dir>/models/multilingual-e5-small/`
(`model.onnx`, `tokenizer.json`, `manifest.json` with sha256), or in
`$DTU02405_MODEL_DIR`, or in `models/` next to a frozen executable. Install them
once with internet (`python -m dtu02405 model fetch`) or from a folder or USB
stick (`model import <folder>`). The fetch is refused while the offline guard is
active, so the running app never downloads anything. Without a model, a
deterministic character n-gram embedder stands in and `/search/status` reports
`semantic_model: false`.

**Evaluation**: `tests/fixtures/exam_corpus.py` holds 75 original Danish/English
questions in 26 method clusters with decoys, and 42 eval queries (pasted with PDF
artefacts, paraphrased, cross-language, short, decoy). `python -m
tests.search_eval [data_dir]` prints recall@5 for keyword only, keyword + math
and hybrid with whichever embedder is installed.

## Classification (`backend/dtu02405/classify/`)

- `seed/taxonomy.json` holds the Pitman tree (6 chapters, 33 sections incl. 1.A counting,
  72 problem types) and the tag vocabulary (distribution, method, answer_form, trap). It is
  upserted by code on every start, so ids stay stable. The exponential and gamma tags note
  that the course uses rate λ.
- `engine.py` scores weighted regexes from `rules.json` over the normalised stem (weight 1.0),
  problem text (0.6), options (0.25) and the official worked solution (0.6). Rules with
  `"scope": "all"` match problem and stem joined, for set-ups that need both. Solution
  citations of sections, exercises ("opgave 4.3.4") and pages (`pitman_pages.json`) add strong
  votes. Every score keeps the phrases that produced it.
- `store.py` writes `classification` (primary, secondary, problem_type), `question_tag` and
  `classification_run` (confidence, `needs_review`, reason). Manual or reviewed labels are
  never replaced; `set_manual` records one.
- `stats.py` builds the exam statistics: one count per question (DA and EN together), per
  year, with flagged and unclassified rows. Descriptive only.
- CLI: `python -m dtu02405 classify`, `python -m dtu02405 stats --level chapter --csv out.csv`.
  `import` also reclassifies at the end.
- Validation numbers and method: `docs/research/classifier_validation.md`.

## Database

`backend/dtu02405/db/schema.sql`. Key tables: `source_document`, `page`,
`exam`, `question`, `answer_option`, `official_answer`, `topic` (Pitman
chapter/section tree from `seed/taxonomy.json`), `classification`, `import_issue`. The FTS tables are contentless; their rowids are
`page.id` and `question.id`.

## Formula and distribution reference (`backend/dtu02405/reference/`)

`data/distributions.json` and `data/formulas.json` are the source of truth. On
startup `ensure_loaded` hashes them and reseeds the `reference_*` tables
(own `schema.sql`, no main-schema migration) when they change. The loader
rejects entries missing a field, without a Pitman citation, or with a broken
`related` link. Parameterisation follows Pitman (exponential rate λ,
gamma(r, λ), Normal(μ, σ²), Poisson(μ)); entries that differ from the 02402
sheet carry `other_conventions` warnings shown in the UI. Citations are Pitman
sections only until page numbers are checked against the book.

Each distribution has a `sympy` block (not served) from which
`tests/test_reference_sympy.py` re-derives total mass, mean and variance.

## API

Classification endpoints: `GET /classify/stats`, `GET /classify/review-queue`, `GET /classify/tags`,
`POST /classify/run`, `GET`/`POST /questions/{id}/classification`.


| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/health` | liveness |
| GET | `/self-check` | offline guard, DB, FTS, originals present, counts |
| GET | `/search?q=&kinds=&language=&year_from=&year_to=&exam_id=&topics=&concepts=&mode=hybrid\|keyword&limit=` | questions + pages, with match explanation |
| GET | `/questions/{id}/similar` | questions from other exams, each with a method check |
| POST | `/search/similar` `{"text": ...}` | similar questions for a pasted new question |
| GET | `/search/status` | embedding model and index coverage |
| POST | `/search/index` | build or update the search index |
| GET | `/questions/{id}` | question, options, official answers, solution pages |
| GET | `/exams`, `/exams/{id}/questions` | exam archive |
| GET | `/documents`, `/documents/{id}` | library |
| GET | `/documents/{id}/pages/{n}` | indexed text of one page |
| GET | `/documents/{id}/file` | the original file |
| POST | `/import` `{"paths": [...]}` | import files/folders |
| GET | `/import/issues` | indexing report |
| POST | `/import/preview` `{"paths": [...]}` | dry run: per file size, supported, already imported (sha256), classification |
| POST | `/import/jobs` `{"paths": [...]}` | start a background import (202; 409 if one is running) |
| GET | `/import/jobs/{id}`, `/import/jobs/latest` | job progress: state, total, done, current file, results, summary, disagreements |
| GET | `/import/summary` | library totals, files needing OCR, open issues by severity, disagreements, last job |
| POST | `/import/issues/{id}/resolve` | mark an import issue resolved |
| GET | `/import/report.csv?include_resolved=` | open issues as CSV (UTF-8 with BOM for Excel) |
| GET | `/topics` | Pitman taxonomy |
| GET | `/practice/questions`, `/practice/next` | practice questions filtered by `topic`, `difficulty`, `exam_id`, `language`, `only_wrong`, `only_unanswered` (answer hidden) |
| GET | `/practice/questions/{id}/hints?level=1..3` | hints: topic, method/recognition pattern, official solution page |
| POST | `/practice/answer` | record an answer, reveal official answer, score +5/−1/0 |
| GET | `/flashcards`, `/flashcards/due`, `/flashcards/stats` | cards (filter `deck`, `topic`, `q`), due queue, per-deck counts |
| POST | `/flashcards/{id}/review` `{grade 0..3}` | SM-2 scheduling |
| POST/DELETE | `/flashcards`, `/flashcards/{id}` | user cards |
| GET | `/progress/summary`, `/progress/topics`, `/progress/recommendations`, `/progress/missed` | weakness tracking |
| DELETE | `/progress?confirm=true` | reset attempts and flashcard state |
| GET | `/exam-sim/sources` | past papers and "mixed" |
| POST/GET | `/exam-sim/sessions`, `/exam-sim/sessions/{id}` | start / resume a 30-question simulation (answers hidden while running) |
| PUT | `/exam-sim/sessions/{id}/answers/{pos}` | save an answer or flag |
| POST/GET | `/exam-sim/sessions/{id}/finish`, `/results` | submit, score and explanations |
| GET | `/readiness?full=false` | pre-exam readiness report (see below) |
| GET | `/readiness/report.md?full=false` | the same report as printable Markdown (download) |
| GET | `/offline` | offline guard state, env vars set, blocked network attempts |
| POST | `/solve` `{"text", "question_id"?, "template_id"?}` | Problem Solver, sections A to G (docs/SOLVER.md); 404 for unknown ids |
| GET | `/solver/templates` | method templates for the manual type picker |
| GET | `/reference?kind=&full=` | formula and distribution reference (full bodies for the UI cache) |
| GET | `/reference/search?q=&kind=` | prefix FTS over the reference (names weigh 10x) |
| GET | `/reference/{slug}` | one entry with resolved related entries |

## Learning mode (`backend/dtu02405/learning/`)

- `scoring.py`: +5 correct, −1 wrong, 0 for "ved ikke" (option 6), unanswered or no agreed official answer.
- `questions.py`: loads a question with its agreed official answer and a difficulty from the published
  share of students answering correctly (≥70% easy, 40-69% medium, <40% hard). Topics come from the
  `classification` table; until Phase 2 fills it, `topic_guess.py` keyword rules are used and labelled "guess".
- `attempts.py`: every answered question (practice or exam) is one `attempt` row; `stats.py` reads them.
- `hints.py`: level 1 topic and Pitman section, level 2 recognition pattern (flashcards), level 3 the official
  worked-solution page, verbatim. Generated hints are marked `generated: true`.
- `flashcards.py` + `seed/flashcards.json`: 156 cards in four decks (definitions, formulas, distributions,
  recognition patterns), SM-2 scheduling. Exponential uses rate λ as in Pitman; the 02402 β = mean form is called out.
- `stats.py`: mastery per section = recency-weighted, Laplace-smoothed accuracy; recommendations rank
  (1 − mastery) × exam frequency.
- `exam_sim.py`: a past paper in order, or "mixed" (30 questions, whole problems kept together, spread over topics).
  The deadline is enforced server side; unanswered questions count as "ved ikke".

Schema version 2 adds `attempt`, `flashcard`, `flashcard_review`, `exam_session` and `exam_session_question`;
v1 databases migrate in place. Version 4 re-applies them for libraries that reached version 3 (classification) without them.

## Offline guard and readiness (`offline.py`, `readiness.py`, `api/readiness.py`)

`offline.install()` (called by every CLI command before anything else) patches
`socket.socket.connect`/`connect_ex`/`sendto`, `socket.create_connection`,
`socket.getaddrinfo` and `gethostbyname(_ex)` so that only loopback targets
(`localhost`, `127.x`, `::1`) work; anything else raises `NetworkBlocked`. It
also sets `HF_HUB_OFFLINE`, `TRANSFORMERS_OFFLINE`, `HF_DATASETS_OFFLINE`,
`HF_HUB_DISABLE_TELEMETRY`, `DO_NOT_TRACK` and adds loopback to `NO_PROXY`.
Blocked attempts are counted with the last 10 targets (`offline.status()`).
`uninstall()` restores the socket functions and the environment.

`run_readiness(settings, full=False)` returns `{status, ok, full, generated_at,
app_version, data_dir, summary, counts, network, checks[]}`; each check has `id`,
`label`, `status` (ok/warn/fail), `message`, `details`. Checks: offline guard,
database + schema version, FTS (MATCH probe and row counts equal `page`/`question`),
original files in the store (fast: exists and non-empty; full: SHA-256), exam
archive coverage (unanswered questions by exam), open import issues, pages
needing OCR, math engine (sympy/scipy/numpy versions), OCR engine
(`dtu02405.ingest.ocr.ocr_available()` if present), free disk space, app
version. Overall status is the worst check. `create_app` runs the fast check once
at startup and logs a summary (never blocks). CLI:
`python -m dtu02405 readiness [--full] [--markdown out.md] [--json]` exits 1 on fail.
In the UI the header indicator (`OfflineIndicator.tsx`) polls `/readiness` every
30 s; `/readiness` page (`ReadinessPage.tsx`) shows every check, runs the full
check and saves the Markdown report.

## Import manager (`api/imports.py`, `app/src/components/import/`)

The Import page stages paths (Tauri drag and drop via `getCurrentWebview().onDragDropEvent`,
`@tauri-apps/plugin-dialog` folder/file pickers, or a typed path; in a plain browser
only the typed path works, because HTML5 drops carry no file paths), previews them with
`/import/preview`, then runs `/import/jobs`. The job thread has its own SQLite connection,
calls `importer.import_file` per file and `find_disagreements` at the end; the UI polls
every 500 ms. Only the latest job is kept in memory. Pure UI helpers (path dedupe, issue
grouping, status filtering) live in `src/importHelpers.ts` and are unit tested.
The dialog plugin needs the Rust plugin and the `dialog:default` capability in `src-tauri`.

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
- `losn16_12_04.pdf` and many old `pit*.pdf` solutions: scanned; OCR'd when
  Tesseract is installed (otherwise run `python -m dtu02405 ocr --all-missing` later).

Where both a short key and a worked solution exist (15/12/2023, 16/12/2022,
18/12/2019, 18/8/2016) they agree on all 30 answers.

## Packaging and CI

The Windows installer (PyInstaller one-folder backend + Tesseract as a Tauri
resource, NSIS) and both GitHub workflows are described in
[PACKAGING.md](PACKAGING.md). Rules that affect other modules:

- New package data (`*.sql`, `*.json` under `backend/dtu02405/`) is picked up by
  the spec automatically; other file types need a line in
  `packaging/dtu02405-backend.spec`.
- Modules imported only by string (plugins, `importlib`) are covered because
  the spec collects all `dtu02405` submodules; third-party packages imported
  that way need a `hiddenimports` entry.
- New heavy dependencies (numpy, scipy, sympy) are collected if installed.
- CI's `packaging` job builds the frozen backend on Linux and runs `check` and
  `/health`, so a missing module shows up on every push.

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
