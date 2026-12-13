"""Sentence embeddings for semantic search, fully offline at runtime.

The real model is ``intfloat/multilingual-e5-small`` (384 dims, Danish + English)
run on CPU through ONNX Runtime with the HF ``tokenizers`` library: no torch or
transformers, so the app stays small and bundle-able with PyInstaller.

Model files live in a folder holding ``model.onnx``, ``tokenizer.json`` and a
``manifest.json`` with the sha256 of each file. The folder is looked up, in order:

1. ``$DTU02405_MODEL_DIR``
2. ``<folder of the frozen executable>/models/multilingual-e5-small`` (PyInstaller bundle)
3. ``<data_dir>/models/multilingual-e5-small``

When no model is installed, :class:`HashingEmbedder` (deterministic character
n-gram feature hashing) is used instead so search still works.

Getting the model onto the machine is a setup-time step: :func:`fetch_model`
downloads it (refused while the offline guard is active) and :func:`import_model`
copies it from a folder, e.g. a USB stick, for an exam laptop with no internet.
"""
from __future__ import annotations

import hashlib
import json
import logging
import math
import os
import re
import shutil
import sys
import threading
import unicodedata
import urllib.request
import zlib
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Protocol, runtime_checkable

import numpy as np

from dtu02405 import offline
from dtu02405.textnorm import for_search

log = logging.getLogger(__name__)

MODEL_NAME = "multilingual-e5-small"
HF_REPO = "intfloat/multilingual-e5-small"
HF_URL = "https://huggingface.co/{repo}/resolve/{revision}/{path}"
MODEL_DIR_ENV = "DTU02405_MODEL_DIR"
MANIFEST = "manifest.json"
# local file name -> path inside the HF repo
MODEL_FILES: dict[str, str] = {"model.onnx": "onnx/model.onnx", "tokenizer.json": "tokenizer.json"}

# Known-good sha256 per local file name. Left empty on purpose: the hashes could
# not be verified when this was written (no access to huggingface.co). The first
# fetch on the user's PC records them in manifest.json; copy them here to pin.
PINNED_SHA256: dict[str, str] = {}


@runtime_checkable
class Embedder(Protocol):
    model_id: str
    dim: int

    def embed_queries(self, texts: list[str]) -> np.ndarray: ...

    def embed_passages(self, texts: list[str]) -> np.ndarray: ...


def _l2_normalise(m: np.ndarray) -> np.ndarray:
    norms = np.linalg.norm(m, axis=1, keepdims=True)
    norms[norms == 0] = 1.0
    return (m / norms).astype(np.float32, copy=False)


# --------------------------------------------------------------------------- E5 / ONNX


class E5OnnxEmbedder:
    """multilingual-e5-small through ONNX Runtime; mean pooling + L2 normalisation."""

    batch_size = 16

    def __init__(self, model_dir: Path, max_tokens: int = 512, threads: int | None = None):
        import onnxruntime as ort
        from tokenizers import Tokenizer

        self.model_dir = Path(model_dir)
        self.max_tokens = max_tokens
        self.model_id = MODEL_NAME

        self._tokenizer = Tokenizer.from_file(str(self.model_dir / "tokenizer.json"))
        self._tokenizer.no_padding()  # padded manually per batch
        self._tokenizer.enable_truncation(max_length=max_tokens)
        pad_id = self._tokenizer.token_to_id("<pad>")
        self._pad_id = pad_id if pad_id is not None else 0

        opts = ort.SessionOptions()
        if threads:
            opts.intra_op_num_threads = threads
            opts.inter_op_num_threads = 1
        opts.log_severity_level = 3
        self._session = ort.InferenceSession(
            str(self.model_dir / "model.onnx"), sess_options=opts, providers=["CPUExecutionProvider"]
        )
        self._input_names = {i.name for i in self._session.get_inputs()}
        outputs = self._session.get_outputs()
        names = [o.name for o in outputs]
        self._output_name = "last_hidden_state" if "last_hidden_state" in names else names[0]
        shape = outputs[names.index(self._output_name)].shape
        last = shape[-1] if shape else None
        self.dim = last if isinstance(last, int) else self._probe_dim()
        self._lock = threading.Lock()

    def _probe_dim(self) -> int:
        return int(self._run(["passage: x"]).shape[1])

    def embed_queries(self, texts: list[str]) -> np.ndarray:
        return self._embed(["query: " + for_search(t) for t in texts])

    def embed_passages(self, texts: list[str]) -> np.ndarray:
        return self._embed(["passage: " + for_search(t) for t in texts])

    def _embed(self, texts: list[str]) -> np.ndarray:
        if not texts:
            return np.zeros((0, self.dim), dtype=np.float32)
        out = np.zeros((len(texts), self.dim), dtype=np.float32)
        # Sort by length so each batch pads to similar lengths.
        order = sorted(range(len(texts)), key=lambda i: len(texts[i]))
        for start in range(0, len(order), self.batch_size):
            idx = order[start:start + self.batch_size]
            out[idx] = self._run([texts[i] for i in idx])
        return out

    def _run(self, texts: list[str]) -> np.ndarray:
        encs = self._tokenizer.encode_batch(texts)
        seq = max(1, max(len(e.ids) for e in encs))
        ids = np.full((len(encs), seq), self._pad_id, dtype=np.int64)
        mask = np.zeros((len(encs), seq), dtype=np.int64)
        for r, e in enumerate(encs):
            ids[r, :len(e.ids)] = e.ids
            mask[r, :len(e.ids)] = 1
        feeds: dict[str, np.ndarray] = {"input_ids": ids, "attention_mask": mask}
        if "token_type_ids" in self._input_names:
            feeds["token_type_ids"] = np.zeros_like(ids)
        feeds = {k: v for k, v in feeds.items() if k in self._input_names}
        with self._lock:  # InferenceSession.run is thread-safe, but keep peak memory bounded
            (hidden,) = self._session.run([self._output_name], feeds)
        m = mask[:, :, None].astype(np.float32)
        pooled = (hidden.astype(np.float32) * m).sum(axis=1) / np.clip(m.sum(axis=1), 1e-9, None)
        return _l2_normalise(pooled)


# --------------------------------------------------------------------------- hashing fallback

_FOLD = str.maketrans({"æ": "ae", "ø": "oe", "å": "aa", "ß": "ss"})
_WORD = re.compile(r"\w+")


def fold(text: str) -> str:
    """Lower-case and fold diacritics so text pasted without accents still matches.

    æ->ae, ø->oe, å->aa, other accents stripped; then "aa" -> "a", so the
    three spellings "på", "paa" and "pa" all become the same token.
    """
    text = for_search(text).lower().translate(_FOLD)
    text = "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))
    return text.replace("aa", "a")


class HashingEmbedder:
    """Deterministic, dependency-free fallback: char 3-5-grams + word unigrams, signed hashing."""

    model_id = "hashing-ngram-v1"

    def __init__(self, dim: int = 512):
        self.dim = dim

    def _features(self, text: str) -> Counter[str]:
        feats: Counter[str] = Counter()
        for w in _WORD.findall(fold(text)):
            feats["w:" + w] += 1
            padded = f" {w} "
            for n in (3, 4, 5):
                for i in range(len(padded) - n + 1):
                    feats[padded[i:i + n]] += 1
        return feats

    def _embed(self, texts: list[str]) -> np.ndarray:
        out = np.zeros((len(texts), self.dim), dtype=np.float32)
        for r, t in enumerate(texts):
            for feat, count in self._features(t).items():
                h = zlib.crc32(feat.encode("utf-8"))
                sign = 1.0 if (h >> 31) & 1 else -1.0
                out[r, h % self.dim] += sign * (1.0 + math.log(count))
        return _l2_normalise(out)

    def embed_queries(self, texts: list[str]) -> np.ndarray:
        return self._embed(texts)

    def embed_passages(self, texts: list[str]) -> np.ndarray:
        return self._embed(texts)


# --------------------------------------------------------------------------- locating / verifying


def _has_model(d: Path) -> bool:
    return d.is_dir() and all((d / name).is_file() for name in MODEL_FILES)


def find_model_dir(settings_data_dir: Path | None = None) -> Path | None:
    """First existing folder holding model.onnx + tokenizer.json, or None."""
    candidates: list[Path] = []
    env = os.environ.get(MODEL_DIR_ENV)
    if env:
        candidates.append(Path(env))
    if getattr(sys, "frozen", False):
        candidates.append(Path(sys.executable).parent / "models" / MODEL_NAME)
    if settings_data_dir is None:
        from dtu02405.config import default_data_dir
        settings_data_dir = default_data_dir()
    candidates.append(Path(settings_data_dir) / "models" / MODEL_NAME)
    for c in candidates:
        if _has_model(c):
            return c
    return None


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def verify_model(model_dir: Path) -> tuple[bool, str]:
    """Check files exist and match manifest.json (and PINNED_SHA256) if present."""
    model_dir = Path(model_dir)
    missing = [n for n in MODEL_FILES if not (model_dir / n).is_file()]
    if missing:
        return False, f"missing files in {model_dir}: {', '.join(missing)}"
    expected: dict[str, str] = {}
    manifest_path = model_dir / MANIFEST
    if manifest_path.is_file():
        try:
            files = json.loads(manifest_path.read_text(encoding="utf-8")).get("files", {})
            expected = {name: info["sha256"] for name, info in files.items()}
        except (ValueError, KeyError, TypeError, AttributeError) as e:
            return False, f"unreadable {MANIFEST}: {e}"
    for name, sha in PINNED_SHA256.items():
        expected.setdefault(name, sha)
    if not expected:
        return True, f"model files present in {model_dir} (no manifest, not checksum-verified)"
    for name, sha in expected.items():
        path = model_dir / name
        if not path.is_file():
            return False, f"{name} listed in manifest but missing"
        actual = _sha256(path)
        if actual != sha:
            return False, f"sha256 mismatch for {name}: expected {sha[:12]}..., got {actual[:12]}..."
        pinned = PINNED_SHA256.get(name)
        if pinned and actual != pinned:
            return False, f"{name} does not match the pinned sha256"
    return True, f"model verified ({', '.join(sorted(expected))})"


_cache: dict[Path, Embedder] = {}
_cache_lock = threading.Lock()


def load_embedder(data_dir: Path | None = None, allow_fallback: bool = True) -> Embedder:
    """E5 if installed and verified, else HashingEmbedder (or raise if not allow_fallback)."""
    model_dir = find_model_dir(data_dir)
    problem = "no embedding model installed"
    if model_dir is not None:
        key = model_dir.resolve()
        with _cache_lock:
            if key in _cache:
                return _cache[key]
            ok, msg = verify_model(model_dir)
            if ok:
                try:
                    emb = E5OnnxEmbedder(model_dir)
                except Exception as e:  # broken model file, missing onnxruntime, ...
                    problem = f"could not load model from {model_dir}: {e}"
                else:
                    _cache[key] = emb
                    return emb
            else:
                problem = msg
    if not allow_fallback:
        raise RuntimeError(problem)
    log.info("using hashing embedder: %s", problem)
    return HashingEmbedder()


# --------------------------------------------------------------------------- installing


def _write_manifest(dest: Path, source: str, revision: str | None, hashes: dict[str, tuple[str, int]]) -> None:
    manifest = {
        "model_id": MODEL_NAME,
        "source": source,
        "revision": revision,
        "files": {n: {"sha256": s, "bytes": b} for n, (s, b) in hashes.items()},
        "fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    tmp = dest / (MANIFEST + ".part")
    tmp.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    tmp.replace(dest / MANIFEST)


def _check_pinned(name: str, sha: str) -> None:
    pinned = PINNED_SHA256.get(name)
    if pinned and pinned != sha:
        raise RuntimeError(f"{name}: sha256 {sha} does not match pinned {pinned}; refusing to install")


def fetch_model(dest_root: Path, revision: str = "main",
                progress: Callable[[str], None] | None = None) -> Path:
    """SETUP-TIME ONLY: download the model into ``dest_root/multilingual-e5-small``.

    ``dest_root`` is the models folder, normally ``<data_dir>/models``.
    """
    if offline.is_installed():
        raise RuntimeError(
            "the offline network guard is active, so the model cannot be downloaded from inside "
            "the exam app. Run the fetch from a separate command before the exam, or copy the "
            "files from a USB stick with import_model."
        )
    say = progress or (lambda _m: None)
    dest = Path(dest_root) / MODEL_NAME
    dest.mkdir(parents=True, exist_ok=True)
    hashes: dict[str, tuple[str, int]] = {}
    for name, remote in MODEL_FILES.items():
        url = HF_URL.format(repo=HF_REPO, revision=revision, path=remote)
        part = dest / (name + ".part")
        h = hashlib.sha256()
        size = 0
        say(f"downloading {url}")
        try:
            with urllib.request.urlopen(url, timeout=60) as resp, open(part, "wb") as f:
                total = int(resp.headers.get("Content-Length") or 0)
                next_report = 0
                while chunk := resp.read(1 << 20):
                    f.write(chunk)
                    h.update(chunk)
                    size += len(chunk)
                    if total and size >= next_report:
                        say(f"{name}: {size * 100 // total}% of {total // (1 << 20)} MiB")
                        next_report += max(total // 10, 1)
        except Exception:
            part.unlink(missing_ok=True)
            raise
        sha = h.hexdigest()
        try:
            _check_pinned(name, sha)
        except RuntimeError:
            part.unlink(missing_ok=True)
            raise
        part.replace(dest / name)
        hashes[name] = (sha, size)
        say(f"{name}: {size} bytes, sha256 {sha}")
    _write_manifest(dest, f"https://huggingface.co/{HF_REPO}", revision, hashes)
    _cache.pop(dest.resolve(), None)
    say(f"model installed in {dest}")
    return dest


def import_model(src_dir: Path, dest_root: Path) -> Path:
    """Copy model.onnx + tokenizer.json from a folder into ``dest_root/multilingual-e5-small``.

    Accepts both a flat folder and an HF snapshot layout (``onnx/model.onnx``).
    """
    src_dir = Path(src_dir)
    dest = Path(dest_root) / MODEL_NAME
    sources: dict[str, Path] = {}
    for name, remote in MODEL_FILES.items():
        for cand in (src_dir / name, src_dir / remote):
            if cand.is_file():
                sources[name] = cand
                break
        else:
            raise FileNotFoundError(f"{name} not found in {src_dir}")
    dest.mkdir(parents=True, exist_ok=True)
    hashes: dict[str, tuple[str, int]] = {}
    for name, src in sources.items():
        target = dest / name
        if src.resolve() != target.resolve():
            part = dest / (name + ".part")
            shutil.copyfile(src, part)
            sha = _sha256(part)
            try:
                _check_pinned(name, sha)
            except RuntimeError:
                part.unlink(missing_ok=True)
                raise
            part.replace(target)
        else:
            sha = _sha256(target)
            _check_pinned(name, sha)
        hashes[name] = (sha, target.stat().st_size)
    _write_manifest(dest, f"import:{src_dir}", None, hashes)
    _cache.pop(dest.resolve(), None)
    return dest
