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
