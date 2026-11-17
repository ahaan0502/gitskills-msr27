"""Versioned, language-neutral text normalization for E4 phrasing analysis."""
from __future__ import annotations

import re
import unicodedata


PHRASING_VERSION = "e4-phrasing-v1"
_URL_RE = re.compile(r"(?:https?://|www\.)[^\s<>]+", re.IGNORECASE)
_CODE_RE = re.compile(r"`[^`\n]*`")
_NUMBER_RE = re.compile(r"(?<!\w)[+-]?\d[\d,./:-]*(?!\w)")
_TOKEN_RE = re.compile(r"<URL>|<CODE>|<NUM>|\w+(?:['’]\w+)*", re.UNICODE)


def normalize_text(text: str | None) -> str:
    """Normalize prose without translating or applying language stopwords."""
    if not isinstance(text, str) or not text:
        return ""
    value = unicodedata.normalize("NFKC", text).casefold()
    value = _URL_RE.sub(" <URL> ", value)
    value = _CODE_RE.sub(" <CODE> ", value)
    value = _NUMBER_RE.sub(" <NUM> ", value)
    return re.sub(r"\s+", " ", value).strip()


def tokenize(text: str | None) -> list[str]:
    """Return deterministic tokens; punctuation is excluded and no translation occurs."""
    return _TOKEN_RE.findall(normalize_text(text))


def text_stats(tokens: list[str]) -> tuple[int, int, float | None]:
    count = len(tokens)
    types = len(set(tokens))
    return count, types, (types / count if count else None)
