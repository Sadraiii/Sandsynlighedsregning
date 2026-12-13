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
v1 databases migrate in place.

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

## Conventions

- Python: type hints everywhere, standard library + the pinned dependencies only.
- TypeScript: `strict` and `noUncheckedIndexedAccess`.
- No UI element without a working backend behind it.
