# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for the DTU 02405 backend (one-folder build).

Build from the repository root or from packaging/:

    pyinstaller --noconfirm --clean packaging/dtu02405-backend.spec

Output: packaging/dist/dtu02405-backend/dtu02405-backend(.exe) plus _internal/.
The Tauri release overlay (app/src-tauri/tauri.bundle.conf.json) ships that
folder as the resource directory ``backend/``. See docs/PACKAGING.md.
"""
import importlib.util
from pathlib import Path

from PyInstaller.utils.hooks import collect_all, collect_data_files, collect_submodules

HERE = Path(SPECPATH).resolve()          # packaging/
ROOT = HERE.parent
BACKEND = ROOT / "backend"
PKG = BACKEND / "dtu02405"

# Package data, taken straight from the source tree so the build works with an
# editable install too. Any *.sql / *.json under the package is included, so new
# seed files added by other modules are picked up automatically.
datas = []
for pattern in ("**/*.sql", "**/*.json"):
    for f in PKG.glob(pattern):
        if "__pycache__" in f.parts:
            continue
        datas.append((str(f), str(Path("dtu02405") / f.parent.relative_to(PKG))))

# All backend modules (routers are imported lazily in places), uvicorn's
# string-imported loop/protocol implementations, and the test client used by
# `check` (needs httpx).
hiddenimports = collect_submodules("dtu02405")
hiddenimports += collect_submodules("uvicorn")
hiddenimports += ["fastapi.testclient", "httpx", "anyio._backends._asyncio"]

binaries = []


def _optional(name: str) -> None:
    """Collect a whole package if it is installed; skip silently otherwise."""
    if importlib.util.find_spec(name) is None:
        print(f"[dtu02405-backend.spec] optional package {name!r} not installed, skipped")
        return
    d, b, h = collect_all(name)
    datas.extend(d)
    binaries.extend(b)
    hiddenimports.extend(h)
    print(f"[dtu02405-backend.spec] bundled optional package {name!r}")


# PyMuPDF ships native libraries; collect everything (both import names).
for required in ("pymupdf", "fitz"):
    if importlib.util.find_spec(required) is not None:
        d, b, h = collect_all(required)
        datas.extend(d)
        binaries.extend(b)
        hiddenimports.extend(h)

# Solver / numeric stack: added by other teams, may be absent.
for optional in ("numpy", "scipy", "sympy", "mpmath"):
    _optional(optional)

a = Analysis(
    [str(HERE / "backend_entry.py")],
    pathex=[str(BACKEND)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    # Never needed at runtime; keeps the folder small.
    excludes=["tkinter", "pytest", "_pytest", "IPython", "matplotlib"],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,               # one-folder build
    name="dtu02405-backend",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,                           # UPX slows startup and trips antivirus
    console=True,                        # Tauri hides the window (CREATE_NO_WINDOW)
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="dtu02405-backend",
)
