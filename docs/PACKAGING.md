# Packaging: the Windows installer

The goal is one `.exe` installer that needs nothing else: no Python, no
Tesseract, no internet (not even for WebView2). The installer contains:

```
<install dir>\
  DTU 02405.exe                       Tauri shell (React UI)
  backend\                            PyInstaller one-folder build (Tauri resource)
    dtu02405-backend.exe              = `python -m dtu02405` (import | serve | check)
    _internal\                        Python runtime, FastAPI, PyMuPDF, schema.sql, seed\*.json
    tesseract\tesseract.exe (+ DLLs)  OCR engine
    tesseract\tessdata\{eng,dan,osd}.traineddata
```

## How the pieces fit

| File | Role |
| --- | --- |
| `packaging/backend_entry.py` | Frozen entry point; calls `dtu02405.cli:main`, so every subcommand and option works. |
| `packaging/dtu02405-backend.spec` | PyInstaller spec (one-folder). Bundles all `dtu02405` submodules, `*.sql`/`*.json` package data, uvicorn's string-imported modules, PyMuPDF native libs, `fastapi.testclient` + `httpx` for `check`. `numpy`, `scipy`, `sympy`, `mpmath` are collected *if installed* and skipped otherwise. |
| `packaging/fetch-tesseract.ps1` | Downloads the pinned Tesseract + tessdata and stages them into `backend\tesseract\`. |
| `packaging/smoke-test.ps1` | Runs the frozen backend: `--data-dir <tmp> check`, then `serve` + `GET /health`, then `tesseract --version`. |
| `packaging/build-windows.ps1` | Does all steps locally (below). |
| `app/src-tauri/tauri.conf.json` | Base config: NSIS options, WebView2 mode, CSP. No backend resource. |
| `app/src-tauri/tauri.bundle.conf.json` | Release-only overlay: `targets: ["nsis"]` and the `backend/` resource. |
| `.github/workflows/windows-installer.yml` | Builds the installer on `windows-latest`. |
| `.github/workflows/ci.yml` | pytest, frontend checks, `cargo check`, and a Linux PyInstaller smoke test on every push/PR. |

### Why one-folder and not one-file

A PyInstaller one-file exe unpacks the whole Python runtime (about 100 MB with
PyMuPDF) to a temp folder on **every start**, which costs several seconds
before `/health` answers and leaves temp folders behind if the process is
killed (which the shell does on exit). It also trips antivirus heuristics more
often. One-folder starts in well under a second (measured on Linux: `check`
0.6 s, `/health` answers after under 1 s), and the installer compresses the
folder anyway. Shipping it as a Tauri **resource** (instead of `externalBin`
sidecar) is what one-folder needs: `externalBin` only copies a single binary,
while `bundle.resources` copies a whole directory tree. The shell then starts
it with `std::process::Command`, so no shell plugin and no extra capability is
needed.

### Why the overlay config

`bundle.resources` paths must exist at build time. Putting the backend folder
in `tauri.conf.json` would make every `tauri dev`, `tauri build` and
`cargo check` fail until PyInstaller has run. The overlay is merged only for
the installer build:

```
npm run tauri build -- --config src-tauri/tauri.bundle.conf.json
```

(Tauri merges `--config` files as a JSON merge patch over `tauri.conf.json`.)
Development and CI's `cargo check` use the base config and need no built backend.

### Which backend the shell starts (`app/src-tauri/src/lib.rs`)

1. `DTU02405_NO_BACKEND` set: none (you run it yourself).
2. `DTU02405_PYTHON` set: `<that python> -m dtu02405 serve --port 8765`.
3. `<resource dir>\backend\dtu02405-backend.exe` exists (installed app): that, with `serve --port 8765`.
4. Otherwise `python -m dtu02405 serve --port 8765` (dev default).

Before spawning, the shell probes `127.0.0.1:8765/health` with a raw
`std::net::TcpStream` request. If a backend already answers (a leftover from a
crash, or one you started by hand) it is reused: a second one could not bind
the port, would exit at once, and the UI would talk to the first one anyway.
A reused backend is not owned by the shell, so it is not killed on exit.

The spawned backend runs with `CREATE_NO_WINDOW` (no console flashes up), its
stdout/stderr go to `backend.log` in the app log dir (rotated at 5 MB to
`backend.log.1`), and on exit it is killed with `taskkill /T /F` so child
processes (e.g. a running `tesseract.exe`) go too. `main.rs` sets
`windows_subsystem = "windows"` in release builds so the shell itself has no
console window either.

### NSIS settings

- `installMode: currentUser`: installs to `%LOCALAPPDATA%\DTU 02405`, no admin
  rights needed (DTU-managed laptops often deny them).
- Languages English and Danish, with a language selector.
- `webviewInstallMode: offlineInstaller`: the full WebView2 runtime installer
  (about 130 MB) is embedded. `embedBootstrapper` is smaller but the
  bootstrapper *downloads* WebView2, so it fails on a machine without internet.
  WebView2 ships with Windows 11 and current Windows 10, so in most cases the
  embedded installer is not even run; it is there for the machine where it is
  missing and there is no network. This is an exam app, so offline wins over
  size.
- The CSP in `tauri.conf.json` is unchanged: the UI may only talk to
  `http://127.0.0.1:8765`.

## Tesseract contract

The OCR code looks for the engine next to the frozen backend:

```
<backend exe dir>\tesseract\tesseract.exe      (+ the DLLs it needs)
<backend exe dir>\tesseract\tessdata\eng.traineddata
<backend exe dir>\tesseract\tessdata\dan.traineddata
<backend exe dir>\tesseract\tessdata\osd.traineddata
```

`fetch-tesseract.ps1` pins:

- Tesseract **5.4.0.20240606**, the UB-Mannheim Windows build
  (`tesseract-ocr-w64-setup-5.4.0.20240606.exe`). It is an NSIS installer and
  is run silently (`/S /D=<packaging\cache\tesseract-...>`) into the cache
  folder, never into Program Files; then only `tesseract.exe`, its `*.dll` and
  `tessdata\configs` are copied.
- Language data from `tesseract-ocr/tessdata_fast` at tag **4.1.0**
  (`eng`, `dan`, `osd`). `fast` models are about 4x smaller than `tessdata`
  and accurate enough for printed exam text.

Downloads are cached in `packaging\cache\` and their SHA-256 is printed. Set
`$TesseractSha256` / `$TessdataSha256` in the script to enforce the hashes
once you have seen them in a trusted build.

**Licensing.** Tesseract and the tessdata models are licensed under the
Apache License 2.0, which allows redistribution in a bundled app. The script
copies the licence files next to the binaries (`TESSERACT-*`,
`tessdata\LICENSE`) and writes `VERSIONS.txt` with the exact source URLs. The
UB-Mannheim build bundles Leptonica and image libraries (libpng, libjpeg,
libtiff, zlib, ...) under BSD-style/permissive licences. Keep these files in
the installer.

## Building locally on Windows

Requirements: Python 3.12 (`py -3.12` must work, or pass `-Python`), Node 22,
Rust stable with the MSVC toolchain (Tauri prerequisites), internet for the
first run.

```powershell
powershell -ExecutionPolicy Bypass -File packaging\build-windows.ps1
```

It:

1. creates `packaging\cache\venv` and installs the backend, PyInstaller and httpx;
2. builds `packaging\dist\dtu02405-backend\` with PyInstaller;
3. stages Tesseract + eng/dan/osd into `...\dtu02405-backend\tesseract\`;
4. smoke-tests the frozen backend (`check`, `serve` + `/health`, `tesseract --version`);
5. runs `npm ci` and `npm run tauri build -- --config src-tauri/tauri.bundle.conf.json`.

The installer is written to
`app\src-tauri\target\release\bundle\nsis\DTU 02405_0.1.0_x64-setup.exe`.

Options: `-SkipTesseract` (no OCR engine bundled), `-SkipInstaller` (only the
backend), `-Python C:\path\to\python.exe`.

On Linux/macOS you can still build and test the frozen backend:

```bash
python -m venv /tmp/venv-pyi && /tmp/venv-pyi/bin/pip install ./backend pyinstaller httpx
/tmp/venv-pyi/bin/python -m PyInstaller --noconfirm --clean \
  --distpath packaging/dist --workpath packaging/build packaging/dtu02405-backend.spec
packaging/dist/dtu02405-backend/dtu02405-backend --data-dir /tmp/x check
```

Note that `--data-dir` is a global option and goes *before* the subcommand.

## Getting the installer from GitHub Actions

1. GitHub > **Actions** > **Windows installer** > **Run workflow** (or push a
   tag `v*`, e.g. `git tag v0.1.0 && git push origin v0.1.0`).
2. When the run is green, download the artifact
   **dtu02405-windows-installer** at the bottom of the run page. It is a zip
   containing `DTU 02405_<version>_x64-setup.exe`.
3. Run the setup exe. Windows SmartScreen may warn because the installer is
   not code-signed: **More info > Run anyway**.

## After install: where things live

| What | Where |
| --- | --- |
| Program | `%LOCALAPPDATA%\DTU 02405\` (backend in `backend\`) |
| Library data (SQLite + copies of imported files) | `%APPDATA%\dtu02405\` (override with `DTU02405_DATA`) |
| Backend log | `%LOCALAPPDATA%\dk.sadraiii.dtu02405\logs\backend.log` |
| WebView data | `%LOCALAPPDATA%\dk.sadraiii.dtu02405\EBWebView\` |

Uninstalling removes the program folder (and, if you tick "delete application
data", the log/WebView folder). Your library in `%APPDATA%\dtu02405` is always
kept, so a reinstall or update keeps all imports.

## Verifying offline readiness after install

Do this once at home, before the exam:

1. Import your course folder in the app (Import page) and wait for the report.
2. Turn off Wi-Fi / unplug the network (or enable flight mode).
3. Quit and restart the app. The status bar must show the self-check as OK.
4. Search for a question you know and open its worked solution page.
5. From a terminal, the same check without the UI:

   ```powershell
   & "$env:LOCALAPPDATA\DTU 02405\backend\dtu02405-backend.exe" check
   & "$env:LOCALAPPDATA\DTU 02405\backend\tesseract\tesseract.exe" --tessdata-dir "$env:LOCALAPPDATA\DTU 02405\backend\tesseract\tessdata" --list-langs
   ```

   `check` must print `"ok": true`; `--list-langs` must list `dan`, `eng`, `osd`.

If the window stays empty or the status bar says the backend is unreachable,
look at `backend.log` (path above). A common cause is another program on port
8765.
