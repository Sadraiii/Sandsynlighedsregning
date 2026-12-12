# Roadmap

Each phase ends with a check against the real course material before the next starts.

## Phase 1: foundation (this branch)
- [x] Import pipeline with provenance, read-only store and indexing report
- [x] Exam splitter (problem vs question numbering, options 1-6) for 2003-2025 papers
- [x] Official answers from answer keys, worked solutions and 2003-2004 solutions; disagreement report
- [x] Keyword search over questions and pages, tolerant of pasted PDF text
- [x] Local API, offline guard, self-check
- [x] Desktop shell: Search, Question, Exam archive, Library, Import

## Phase 2: exam-time search quality
- Classify every exam question by Pitman section (rule-based first, reviewed by hand) and filter by topic
- Link each question to its worked-solution section precisely (not just the page)
- Local embedding model for semantic search ("same kind of problem", not just same words), fully offline
- OCR for scanned solutions (Tesseract, bundled) with a per-page "OCR" marker
- Manual answer entry for questions with no machine-readable answer, marked as such

## Phase 3: formula and distribution reference
- Pitman-parameterised distribution sheet (exponential as rate λ), with the 02402 differences called out
- KaTeX rendering; every formula links to its Pitman page and lecture slide

## Phase 4: problem solver
- Sections A-G from the spec: recognise the problem type, list the method with references,
  compute with SymPy/SciPy, and keep official, independently derived and generated content visibly apart

## Learning mode and statistics (built early, on top of Phase 1)
- [x] Practice by topic and difficulty from the exam archive, hints before the solution, +5/-1 scoring
- [x] Flashcards: definitions, formulas, distributions, recognition patterns, spaced repetition
- [x] Weakness tracking per Pitman section with recommendations
- [x] Exam simulator: 30 questions, options 1-6 (6 = ved ikke), +5/-1, timer, results with explanations
- [ ] Switch topic filters from keyword guesses to reviewed Phase 2 classification
