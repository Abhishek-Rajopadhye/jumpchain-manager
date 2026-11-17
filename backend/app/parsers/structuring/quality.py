"""How much should we trust a structuring result?  Used by structurer='auto'."""
from __future__ import annotations

from dataclasses import dataclass

from app.parsers.schema import ParsedDocument, RawDocument


@dataclass
class Verdict:
    ok: bool
    reason: str = ""
    options: int = 0
    per_page: float = 0.0
    described: float = 0.0


def assess(doc: ParsedDocument, raw: RawDocument) -> Verdict:
    opts = [o for s in doc.sections for o in s.options]
    pages = max(1, sum(1 for p in raw.pages if p.raw_text.strip()))
    n = len(opts)
    per_page = n / pages
    described = (sum(1 for o in opts if len(o.description) >= 15) / n) if n else 0.0
    if n < 3:
        return Verdict(False, f"only {n} options found", n, per_page, described)
    if per_page < 0.4:
        return Verdict(False, f"only {per_page:.1f} options per text page", n, per_page, described)
    if described < 0.6:
        return Verdict(False, f"{described:.0%} of options have a description", n, per_page, described)
    return Verdict(True, "", n, per_page, described)
