"""Small text helpers shared by the parsers and structurers."""
from __future__ import annotations

import re
import unicodedata

# Invisible characters PDFs sprinkle between runs (zero-width space/joiners, BOM, soft hyphen)
_INVISIBLE = dict.fromkeys(map(ord, "\u200b\u200c\u200d\u2060\ufeff\u00ad"), None)


def clean_text(s: str) -> str:
    """Remove invisible characters and normalise odd whitespace; keep ordinary text intact."""
    s = s.translate(_INVISIBLE).replace("\u00a0", " ")
    return s


def collapse_ws(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip()


def slugify(s: str, max_len: int = 48) -> str:
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()
    s = re.sub(r"[^a-zA-Z0-9]+", "-", s).strip("-").lower()
    return s[:max_len].strip("-") or "x"


def norm_name(s: str) -> str:
    """Lower-case, punctuation-free form used to match names across the document."""
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()
    return collapse_ws(re.sub(r"[^a-z0-9]+", " ", s))
