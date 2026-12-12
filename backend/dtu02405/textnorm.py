"""Text normalisation shared by indexing and querying.

PDFs produced by LaTeX encode Danish letters and ligatures in ways that break
search: "å" often appears as "˚a" or "a˚", "ﬁ" is a single ligature glyph, and
hyphenation splits words across lines. Text pasted by the user from a PDF has
the same artefacts, so the *same* function must be applied to both documents
and queries.
"""
from __future__ import annotations

import re
import unicodedata

# LaTeX-style ring accent emitted as a separate glyph before or after the base letter.
# U+02DA (spacing ring) and U+030A (combining ring) both occur.
_RING_BEFORE = re.compile(r"[\u02da\u030a]\s?([aA])")
_RING_AFTER = re.compile(r"([aA])\s?[\u02da\u030a]")
_HYPHEN_BREAK = re.compile(r"(\w)-\n(\w)")
_SPACES = re.compile(r"[ \t ]+")


def fix_pdf_artifacts(text: str) -> str:
    """Repair accent, ligature and hyphenation artefacts but keep line breaks."""
    # Ring fixes must run before NFKC, which turns U+02DA into " " + U+030A.
    text = _RING_BEFORE.sub(lambda m: "å" if m.group(1) == "a" else "Å", text)
    text = _RING_AFTER.sub(lambda m: "å" if m.group(1) == "a" else "Å", text)
    text = unicodedata.normalize("NFKC", text)
    text = text.replace("ﬁ", "fi").replace("ﬂ", "fl")
    text = _HYPHEN_BREAK.sub(r"\1\2", text)
    return text


def for_search(text: str) -> str:
    """Single-line, artefact-free text suitable for FTS indexing and querying."""
    text = fix_pdf_artifacts(text)
    text = text.replace("\n", " ")
    return _SPACES.sub(" ", text).strip()
