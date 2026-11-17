"""
Layout structurer
=================
Reads the layout-marked text produced by the PyMuPDF plugin and turns it into `Entry`
objects, using the document's own formatting rather than guessing from plain text:

  "% Title"      document title
  "# Heading"    a section            (Perks, Items, Drawbacks, …)
  "## Heading"   a sub-section / tier ("100 CP Perks", "Administration", "Basic Ship")
  "**Name (x)** description…"   the start of an option; (x) is parsed by parse_annotation()

Plain paragraphs continue the current option's description, or, before the first
option of a section, become that section's notes.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from app.parsers.structuring.entries import LABEL_RE, Entry, parse_title
from app.parsers.textutil import collapse_ws

_BOLD_START = re.compile(r"^(?P<tag>\[[A-Za-z ]{2,20}\])?\s*\*\*(?P<title>.+?)\*\*\s*(?P<rest>.*)$", re.S)
_LONE_TAG = re.compile(r"^\[(?P<tag>[A-Za-z ]{2,20})\]$")   # e.g. "[Alternate]" on a line of its own
_MAX_TITLE_CHARS = 120      # a longer bold run is emphasis inside prose, not an option title


@dataclass
class LayoutResult:
    doc_title: str = ""
    section_order: list[str] = field(default_factory=list)
    entries: list[Entry] = field(default_factory=list)
    notes: dict[str, list[str]] = field(default_factory=dict)


def _strip_markers(s: str) -> str:
    return s.replace("**", "")


def parse_layout(marked_pages: list[str], initial_section: str = "", initial_sub: str = "") -> LayoutResult:
    res = LayoutResult()
    section, sub = initial_section, initial_sub
    cur: Entry | None = None
    pending_tags: list[str] = []

    def add_note(text: str) -> None:
        key = section or "Front Matter"
        if key not in res.section_order:
            res.section_order.append(key)
        res.notes.setdefault(key, []).append(text)

    if section:
        res.section_order.append(section)

    for page in marked_pages:
        for para in (p.strip() for p in page.split("\n\n")):
            if not para:
                continue
            if para.startswith("% "):
                res.doc_title = res.doc_title or collapse_ws(para[2:])
                continue
            if para.startswith("# "):
                section, sub, cur = collapse_ws(para[2:]), "", None
                if section not in res.section_order:
                    res.section_order.append(section)
                continue
            if para.startswith("## "):
                sub, cur = collapse_ws(para[3:]), None
                continue

            lone = _LONE_TAG.match(para)
            if lone:                       # a tag that belongs to the NEXT option
                pending_tags.append(lone.group("tag").lower())
                continue

            m = _BOLD_START.match(para)
            if m and len(m.group("title")) <= _MAX_TITLE_CHARS:
                title_raw, rest = m.group("title"), _strip_markers(m.group("rest"))
                if LABEL_RE.match(collapse_ws(title_raw)) and cur is not None:
                    # "End Reward: …" belongs to the option above, not a new option
                    cur.add_text(f"{collapse_ws(title_raw).rstrip(':')}: {rest}".strip())
                    continue
                title, ann, ann_text, tags = parse_title(title_raw)
                if not title:
                    continue
                if m.group("tag"):
                    tags = [m.group("tag").strip("[]").lower()] + tags
                tags, pending_tags = pending_tags + tags, []
                if not section:
                    section = "Front Matter"
                    res.section_order.append(section)
                cur = Entry(
                    section=section, subsection=sub, title=title, description=rest.strip(),
                    annotation=ann_text, cost=ann.cost, currency=ann.currency, is_free=ann.is_free,
                    free_for=ann.free_for, discount_for=ann.discount_for, undiscounted=ann.undiscounted,
                    restricted_to=ann.restricted_to, cost_note=ann.cost_note, tags=tags,
                    negative_notation=ann.negative,
                )
                res.entries.append(cur)
                continue

            text = _strip_markers(para)
            if cur is not None and cur.section == section:
                cur.add_text(text)
            else:
                add_note(text)
    return res
