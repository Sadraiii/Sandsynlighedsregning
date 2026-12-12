"""Offline OCR for scanned PDF pages, using the Tesseract executable.

Bundling contract (for the Windows installer)
---------------------------------------------
The installer places Tesseract next to the backend executable::

    <dir of the backend exe>/tesseract/tesseract.exe      (plus its DLLs)
    <dir of the backend exe>/tesseract/tessdata/eng.traineddata
    <dir of the backend exe>/tesseract/tessdata/dan.traineddata
    <dir of the backend exe>/tesseract/tessdata/osd.traineddata  (optional, enables --psm 1)

PyInstaller one-file builds may instead unpack the same ``tesseract/`` folder
under ``sys._MEIPASS``. Nothing is downloaded at run time.

Lookup order for the executable:

1. ``DTU02405_TESSERACT`` (path to the exe, or to the folder holding it). When
   set it is authoritative: a wrong path means "OCR unavailable", not a silent
   fallback to some other Tesseract.
2. ``<dir of sys.executable>/tesseract/`` and ``<sys._MEIPASS>/tesseract/``.
3. ``PATH`` (``shutil.which``).
4. ``C:\\Program Files\\Tesseract-OCR\\tesseract.exe`` (default Windows install).

Language data: ``DTU02405_TESSDATA`` if set, else a ``tessdata`` folder next to
the found executable, else Tesseract's own default (``TESSDATA_PREFIX``).

``DTU02405_OCR=0`` disables OCR during import. When Tesseract is missing, import
works exactly as without OCR: empty pages are flagged as needing OCR.

PyMuPDF's built-in ``get_textpage_ocr`` was tried first but fails with the
installed PyMuPDF 1.25.x ("weakly-referenced object no longer exists"), so pages
are rendered to PNG with PyMuPDF and passed to the tesseract process on stdin;
TSV output gives the words plus per-word confidences.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import fitz  # PyMuPDF

OCR_DPI = 300
# Mean word confidence (0-100) below which an OCR'd page gets an info issue.
LOW_CONFIDENCE = 70.0
PAGE_TIMEOUT_S = 180
WANTED_LANGS = ("dan", "eng")

_EXE_NAME = "tesseract.exe" if os.name == "nt" else "tesseract"
_WINDOWS_DEFAULT = Path(r"C:\Program Files\Tesseract-OCR\tesseract.exe")


@dataclass(frozen=True)
class OcrPage:
    text: str
    confidence: float | None  # mean word confidence 0-100, None when no words


def ocr_enabled() -> bool:
    """False when ``DTU02405_OCR`` is set to 0/false/no/off."""
    return os.environ.get("DTU02405_OCR", "1").strip().lower() not in ("0", "false", "no", "off")


def _bundle_dirs() -> list[Path]:
    dirs = [Path(sys.executable).resolve().parent / "tesseract"]
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        dirs.append(Path(meipass) / "tesseract")
    return dirs


def _exe_in(path: Path) -> Path | None:
    if path.is_dir():
        path = path / _EXE_NAME
    return path if path.is_file() else None


def find_tesseract() -> tuple[Path | None, Path | None, str]:
    """Return (executable, tessdata dir or None, where it was found / why not)."""
    env_exe = os.environ.get("DTU02405_TESSERACT", "").strip()
    exe: Path | None = None
    source = ""
    if env_exe:
        exe = _exe_in(Path(env_exe))
        if exe is None:
            return None, None, f"DTU02405_TESSERACT={env_exe} is not a tesseract executable"
        source = "env"
    if exe is None:
        for d in _bundle_dirs():
            if (found := _exe_in(d)) is not None:
                exe, source = found, "bundled"
                break
    if exe is None and (which := shutil.which("tesseract")):
        exe, source = Path(which), "path"
    if exe is None and os.name == "nt" and _WINDOWS_DEFAULT.is_file():
        exe, source = _WINDOWS_DEFAULT, "windows-default"
    if exe is None:
        return None, None, "tesseract not found"
    env_data = os.environ.get("DTU02405_TESSDATA", "").strip()
    tessdata: Path | None = None
    if env_data:
        tessdata = Path(env_data)
    elif (exe.parent / "tessdata").is_dir():
        tessdata = exe.parent / "tessdata"
    return exe, tessdata, source


def _popen_kwargs() -> dict[str, Any]:
    kw: dict[str, Any] = {}
    if os.name == "nt":
        kw["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
    env = dict(os.environ)
    # Pages already run in parallel; Tesseract's own OpenMP threads only contend.
    env["OMP_THREAD_LIMIT"] = "1"
    kw["env"] = env
    return kw


def _base_cmd(exe: Path, tessdata: Path | None) -> list[str]:
    cmd = [str(exe)]
    if tessdata is not None:
        cmd += ["--tessdata-dir", str(tessdata)]
    return cmd


@dataclass(frozen=True)
class _Engine:
    exe: Path
    tessdata: Path | None
    version: str
    languages: tuple[str, ...]

    @property
    def lang_arg(self) -> str:
        use = [lang for lang in WANTED_LANGS if lang in self.languages]
        return "+".join(use) if use else "eng"

    @property
    def psm(self) -> str:
        # psm 1 = automatic layout with orientation detection (handles rotated scans); needs osd.
        return "1" if "osd" in self.languages else "3"


_cache: dict[tuple[str, ...], tuple[_Engine | None, dict[str, Any]]] = {}
_cache_lock = threading.Lock()


def _probe() -> tuple[_Engine | None, dict[str, Any]]:
    key = (os.environ.get("DTU02405_TESSERACT", ""), os.environ.get("DTU02405_TESSDATA", ""),
           os.environ.get("TESSDATA_PREFIX", ""), os.environ.get("PATH", ""))
    with _cache_lock:
        if key in _cache:
            return _cache[key]
    exe, tessdata, source = find_tesseract()
    info: dict[str, Any] = {"path": str(exe) if exe else None,
                            "tessdata": str(tessdata) if tessdata else None,
                            "source": source, "version": None, "languages": []}
    engine: _Engine | None = None
    if exe is not None:
        try:
            kw = _popen_kwargs()
            ver = subprocess.run([str(exe), "--version"], capture_output=True, text=True, timeout=30, **kw)
            first = (ver.stdout or ver.stderr).strip().splitlines()
            info["version"] = first[0].replace("tesseract", "").strip() if first else None
            lst = subprocess.run(_base_cmd(exe, tessdata) + ["--list-langs"],
                                 capture_output=True, text=True, timeout=30, **kw)
            langs = tuple(sorted(
                line.strip() for line in lst.stdout.splitlines()[1:] if line.strip() and " " not in line.strip()
            ))
            info["languages"] = list(langs)
            if ver.returncode != 0:
                info["error"] = f"tesseract --version exited with {ver.returncode}"
            elif not langs:
                info["error"] = "no Tesseract language data found"
            else:
                engine = _Engine(exe, tessdata, info["version"] or "", langs)
        except (OSError, subprocess.SubprocessError) as exc:
            info["error"] = f"could not run tesseract: {exc}"
    else:
        info["error"] = source
    with _cache_lock:
        _cache[key] = (engine, info)
    return engine, info


def ocr_available() -> tuple[bool, dict[str, Any]]:
    """Whether OCR can run, plus details: path, version, languages (and error when not)."""
    engine, info = _probe()
    return engine is not None, dict(info)


def parse_tsv(tsv: str) -> OcrPage:
    """Rebuild reading-order text from Tesseract TSV and average the word confidences."""
    lines: dict[tuple[int, int, int], list[str]] = {}
    order: list[tuple[int, int, int]] = []
    confs: list[float] = []
    for row in tsv.splitlines()[1:]:
        cols = row.split("\t")
        if len(cols) < 12 or cols[0] != "5":
            continue
        word = cols[11].strip()
        if not word:
            continue
        key = (int(cols[2]), int(cols[3]), int(cols[4]))
        if key not in lines:
            lines[key] = []
            order.append(key)
        lines[key].append(word)
        try:
            conf = float(cols[10])
        except ValueError:
            continue
        if conf >= 0:
            confs.append(conf)
    out: list[str] = []
    prev: tuple[int, int] | None = None
    for key in order:
        if prev is not None and key[:2] != prev:
            out.append("")  # blank line between paragraphs
        out.append(" ".join(lines[key]))
        prev = key[:2]
    text = "\n".join(out)
    return OcrPage(text, round(sum(confs) / len(confs), 1) if confs else None)


def ocr_image(png: bytes, engine: _Engine | None = None) -> OcrPage:
    """OCR one PNG image. Raises RuntimeError when Tesseract is unavailable or fails."""
    if engine is None:
        engine, info = _probe()
        if engine is None:
            raise RuntimeError(info.get("error") or "tesseract unavailable")
    cmd = _base_cmd(engine.exe, engine.tessdata) + ["stdin", "stdout", "-l", engine.lang_arg,
                                                    "--psm", engine.psm, "tsv"]
    proc = subprocess.run(cmd, input=png, capture_output=True, timeout=PAGE_TIMEOUT_S, **_popen_kwargs())
    if proc.returncode != 0:
        raise RuntimeError(f"tesseract failed: {proc.stderr.decode('utf-8', 'replace').strip()[:200]}")
    return parse_tsv(proc.stdout.decode("utf-8", "replace"))


def worker_count() -> int:
    return max(1, (os.cpu_count() or 2) - 1)


def render_page(page: fitz.Page, dpi: int = OCR_DPI) -> bytes:
    return page.get_pixmap(dpi=dpi, colorspace=fitz.csGRAY, alpha=False).tobytes("png")


def ocr_pdf_pages(path: Path, page_indices: list[int], workers: int | None = None) -> dict[int, OcrPage | Exception]:
    """OCR the given 0-based pages of a PDF in parallel.

    Rendering happens on the calling thread (PyMuPDF is not thread-safe); each
    rendered page is handed to a pool of tesseract subprocesses. A page that
    fails maps to its exception so callers can keep the other pages.
    """
    engine, info = _probe()
    if engine is None:
        raise RuntimeError(info.get("error") or "tesseract unavailable")
    results: dict[int, OcrPage | Exception] = {}
    if not page_indices:
        return results
    n = min(workers or worker_count(), len(page_indices))
    with fitz.open(path) as doc, ThreadPoolExecutor(max_workers=n) as pool:
        futures = {}
        for i in page_indices:
            try:
                png = render_page(doc[i])
            except Exception as exc:  # broken page: report, keep going
                results[i] = exc
                continue
            futures[i] = pool.submit(ocr_image, png, engine)
        for i, fut in futures.items():
            try:
                results[i] = fut.result()
            except Exception as exc:
                results[i] = exc
    return results
