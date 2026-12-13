# DTU 02405 Sandsynlighedsregning: offline study app

A desktop app for DTU course 02405 (Probability, autumn 2026) that works with no
internet connection. Its main job is exam use: paste a question, and the app
finds the matching question in the past-exam archive, shows the official
answer, and opens the official worked solution page that shows **how to get
there**, with a citation to the document and page for everything it shows.

It is not a chatbot. It never invents an answer: if no official answer has been
imported for a question, it says so.

## What works now (Phase 1)

- **Search**: paste a question straight from an exam PDF (accent and fraction
  artefacts such as `p˚a` and `1 5` are handled) or type keywords. Results show
  matching exam questions with their official answer, plus matching pages in
  every document (slides, newsletters, exercise solutions ...). Filters for
  source type, language and year.
- **Question view**: the question verbatim with its options, the official answer
  highlighted, every official source for it (answer key, worked solution), and
  the worked solution page text, with a link to the original PDF page.
- **Exam archive**: 20 sittings (2003 to 2025 plus two practice exams), 720
  questions in Danish and English, official answers for 689 of them.
- **Library**: every imported document with category, Pitman section, language,
  page count, text status (full / partial / needs OCR) and source priority.
- **Import**: import a folder; identical files are skipped; an indexing report
  lists every file that needs attention (scanned pages without text, questions
  whose layout could not be parsed, missing or conflicting answers).
- **Offline guard**: the backend refuses any outbound connection; the status
  bar shows the self-check on every screen.
- **Pre-exam readiness**: a header badge (green / amber / red) on every screen
  and a Readiness page that checks the guard, database, search index, every
  original file (optionally by SHA-256), answer coverage, OCR and the math
  engine, and saves a printable report (`python -m dtu02405 readiness --full`).

See [docs/ROADMAP.md](docs/ROADMAP.md) for what comes next (problem solver,
formula reference, learning mode, OCR, semantic search).

## Quick start: double-click `run.bat`

With Python 3.11+ and Node.js installed, double-click `run.bat` in the repository
folder. The first run (needs internet) creates `backend\.venv`, installs the
Python and npm packages, imports the course files from
`Documents\DTU-02405\sources`, downloads the search model and builds the index.
Every later run just starts the backend and opens the app in your browser at
http://127.0.0.1:5173, fully offline.

Options: `run.bat -Desktop` (Tauri window, needs Rust), `run.bat -Sources <folder>`
(other import folder), `run.bat -Reimport` (import new files again).

## Install (Windows, no Python needed)

Download the installer from GitHub Actions: **Actions > Windows installer >**
latest green run > artifact **dtu02405-windows-installer** (a zip with
`DTU 02405_<version>_x64-setup.exe`). Run it; it installs for your user only (no
admin rights) and contains everything: the backend, Tesseract OCR with English
and Danish, and the WebView2 runtime, so it also works on a machine with no
internet. SmartScreen may warn because it is not code-signed (**More info > Run
anyway**). Then import your course folder from the Import page.

Build it yourself, data/log locations and the offline check after install:
[docs/PACKAGING.md](docs/PACKAGING.md).

## Development quick start (Windows)

Requirements: Python 3.11+, Node 20+, and for the desktop window the
[Tauri prerequisites](https://tauri.app/start/prerequisites/) (Rust, WebView2).

```powershell
# 1. Backend
cd backend
python -m venv .venv
.venv\Scripts\activate
pip install -e ".[dev]"

# 2. Import the course files you downloaded (see "Getting the course files")
python -m dtu02405 import C:\Users\<you>\Documents\DTU-02405\sources
python -m dtu02405 model fetch    # once, with internet: semantic search model (~470 MB)
python -m dtu02405 index          # embed the archive (import does this too)
python -m dtu02405 check          # self-check, prints JSON

# 3. Desktop app (starts the backend itself)
cd ..\app
npm install
$env:DTU02405_PYTHON = "$PWD\..\backend\.venv\Scripts\python.exe"
npm run tauri dev
```

Without Rust you can run the same UI in a browser: start the backend with
`python -m dtu02405 serve` and the UI with `npm run dev`, then open
http://127.0.0.1:5173.

Data lives in `%APPDATA%\dtu02405` (override with `DTU02405_DATA` or
`--data-dir`): `library.sqlite3` plus a read-only copy of every imported file.

## Getting the course files

The course material is copyrighted by DTU and the authors, so it is **not** in
this repository. Download it from the course site while you have internet
(www2.imm.dtu.dk/courses/02405/), then import the folder.
`docs/research/source_inventory.csv` lists every known file and URL, and
`docs/research/manual_import_tasks.csv` lists files that are not publicly
reachable (old exams behind 403, the Pitman textbook) and what to do about them.

## Repository layout

| Path | What |
| --- | --- |
| `backend/dtu02405/` | Python backend: import, parsing, SQLite + FTS5 search, FastAPI |
| `backend/tests/` | pytest suite (synthetic PDFs, no course material) |
| `app/src/` | React + TypeScript + Tailwind UI |
| `app/src-tauri/` | Tauri desktop shell that starts the backend |
| `docs/` | Developer guide, roadmap, research inventory |

Developer details: [docs/DEVELOPER.md](docs/DEVELOPER.md). Open work: [TODO.md](TODO.md).
