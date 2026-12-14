# DTU 02405 Probability: offline study app

This is a study app for the DTU course 02405 Probability (Sandsynlighedsregning).
It runs on your own computer and works without internet, so you can use it
during the exam.

**What it is for:** during the exam, you paste or type a question and the app
finds the same kind of question in old exams and course material. It shows the
official answer and, more importantly, **how to get there**: the worked
solution page, the method, and a reference (document and page) for everything
it shows.

It is not a chatbot and never makes up an answer. If there is no official
answer for a question, it tells you so.

## How to start it (Windows)

You need two free programs installed once:

- **Python 3.11 or newer** from https://www.python.org/downloads/ (tick
  "Add python.exe to PATH" during install)
- **Node.js (LTS)** from https://nodejs.org/

Then:

1. Get the latest version of this repository (`git pull` on the `main` branch,
   or download it as a zip from GitHub).
2. Put the course PDFs in `Documents\DTU-02405\sources` (see
   [Getting the course files](#getting-the-course-files)).
3. **Double-click `run.bat`** in the repository folder.

The app opens in your browser at http://127.0.0.1:5173.

**The first start needs internet** and takes a few minutes. It installs what
the app needs, imports your course files and downloads the search model
(about 470 MB). **Every start after that works fully offline** and is quick.

Two small windows open in the background (the backend and the user
interface). Leave them open while you use the app; close them to stop it.

### Before the exam

Open the **Readiness** page (click the coloured badge in the header, or
http://127.0.0.1:5173/#/readiness). Green means everything works offline.
Do this at home, with internet off, so there are no surprises on exam day.

### Options for run.bat

| Command | What it does |
| --- | --- |
| `run.bat -Reimport` | Import the sources folder again after you add new files (duplicates are skipped) |
| `run.bat -Sources D:\pdfs` | Import from another folder instead of `Documents\DTU-02405\sources` |
| `run.bat -Desktop` | Open it as a desktop window instead of in the browser (needs Rust; first build is slow) |

## What you can do in the app

| Page | What it does |
| --- | --- |
| **Search** | Paste a question straight from an exam PDF, or type keywords. Finds similar exam questions with their official answers, plus matching pages in slides, newsletters and exercise solutions. Filter by source, language and year. |
| **Problem solver** | Recognises the type of problem, lists the method step by step with references, and computes the result. |
| **Exam archive** | All past exams (2003 to 2025 plus practice exams, about 720 questions in Danish and English) with official answers. |
| **Formulas** | Distribution and formula reference using the course book's (Pitman's) notation. |
| **Practice** | Practise exam questions by topic and difficulty, with hints before the solution. |
| **Flashcards** | Definitions, formulas and distributions with spaced repetition. |
| **Exam simulator** | 30 questions, options 1 to 6 (6 = "ved ikke"), +5/-1 scoring, timer and explanations. |
| **Progress** | Your weak topics and what to practise next. |
| **Library** | Every imported document and whether its text could be read. |
| **Import** | Add more course files and see which files need attention. |
| **Readiness** | Checks that everything works offline before the exam. |

## Getting the course files

The course material is copyrighted by DTU and the authors, so it is **not** in
this repository. Download it from the course website
(www2.imm.dtu.dk/courses/02405/) while you have internet, and put it in
`Documents\DTU-02405\sources`.

- `docs/research/source_inventory.csv` lists every known file and its URL.
- `docs/research/manual_import_tasks.csv` lists files you cannot download
  directly (some old exams, the Pitman textbook) and what to do about them.

## Troubleshooting

- **"Python is not installed" or "Node.js is not installed"**: install it
  (links above), then double-click `run.bat` again.
- **"pip install failed" or "npm ci failed"**: you are probably offline. The
  first start needs internet.
- **Search model download failed**: search still works with a simpler
  fallback. Run `run.bat` again when you are online.
- **Search finds nothing**: no course files were imported. Put them in
  `Documents\DTU-02405\sources` and run `run.bat -Reimport`, or use the
  Import page.

Your data is stored in `%APPDATA%\dtu02405` (the database plus a read-only
copy of every imported file).

---

## For developers: manual setup

You only need this if you do not want to use `run.bat`.

Requirements: Python 3.11+, Node 20+, and for the desktop window the
[Tauri prerequisites](https://tauri.app/start/prerequisites/) (Rust, WebView2).

```powershell
# 1. Backend
cd backend
python -m venv .venv
.venv\Scripts\activate
pip install -e ".[dev]"

# 2. Import the course files and set up search
python -m dtu02405 import C:\Users\<you>\Documents\DTU-02405\sources
python -m dtu02405 model fetch    # once, with internet: search model (~470 MB)
python -m dtu02405 index          # build the search index (import does this too)
python -m dtu02405 check          # offline self-check, prints JSON

# 3a. Browser version: start the backend (port 8765) and the UI
python -m dtu02405 serve          # in one terminal, from backend\
npm install; npm run dev          # in another terminal, from app\
# then open http://127.0.0.1:5173

# 3b. Or the desktop window (starts the backend itself)
cd ..\app
npm install
$env:DTU02405_PYTHON = "$PWD\..\backend\.venv\Scripts\python.exe"
npm run tauri dev
```

Other commands: `python -m dtu02405 readiness --full` (printable pre-exam
report), `ocr --all-missing` (read scanned pages), `classify`, `stats`, `bench`.
Run `python -m dtu02405 --help` for the full list.

The data folder can be changed with the `DTU02405_DATA` environment variable
or `--data-dir`.

### Windows installer

A Windows installer (no Python or Node needed, includes OCR) is built by
GitHub Actions: **Actions > Windows installer >** latest green run > artifact
**dtu02405-windows-installer**. It is not code-signed, so SmartScreen may warn
(**More info > Run anyway**). Building it yourself:
[docs/PACKAGING.md](docs/PACKAGING.md).

### Repository layout

| Path | What |
| --- | --- |
| `run.bat`, `run.ps1` | One-click setup and start on Windows |
| `backend/dtu02405/` | Python backend: import, parsing, search, problem solver, API |
| `backend/tests/` | pytest suite (synthetic PDFs, no course material) |
| `app/src/` | React + TypeScript user interface |
| `app/src-tauri/` | Tauri desktop shell that starts the backend |
| `docs/` | Developer guide, roadmap, solver notes, research inventory |

More: [docs/DEVELOPER.md](docs/DEVELOPER.md), [docs/ROADMAP.md](docs/ROADMAP.md),
[docs/SOLVER.md](docs/SOLVER.md), [TODO.md](TODO.md).
