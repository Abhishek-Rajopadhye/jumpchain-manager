"""
Section Detector
================
Splits the raw text corpus (all pages concatenated) into logical
sections: Origins, Perks, Items, Companions, Drawbacks, etc.

Detection strategy (heuristic-first, no LLM required):
  1. Identify heading lines — short lines in ALL-CAPS or Title Case that
     match a known section keyword list, OR that precede a block of
     indented / cost-tagged lines.
  2. Split the corpus at each heading boundary.
  3. Assign a semantic `type` label (perks / items / companions /
     drawbacks / origins / general) based on keyword matching.
  4. Return a list of raw section dicts ready for the option segmenter.
"""
from __future__ import annotations

import re
import uuid
import logging

logger = logging.getLogger(__name__)

# ── Section type keyword sets ─────────────────────────────────────────────────
_TYPE_KEYWORDS: dict[str, list[str]] = {
    "origins":     ["origin", "background", "heritage", "race", "species", "class"],
    "perks":       ["perk", "power", "ability", "skill", "talent", "advantage", "augment"],
    "items":       ["item", "equipment", "gear", "weapon", "tool", "artifact", "purchase"],
    "companions":  ["companion", "partner", "ally", "follower", "cohort", "friend"],
    "drawbacks":   ["drawback", "flaw", "disadvantage", "limitation", "penalty", "challenge"],
    "warehouse":   ["warehouse", "storage", "base", "facility"],
    "stipend":     ["stipend", "allowance", "budget", "currency", "points"],
}

# Lines that look like section headings (ALL-CAPS or Title Case, ≤60 chars)
_HEADING_RE = re.compile(
    r"^(?:"
    r"[A-Z][A-Z\s\-&/]{1,59}"           # ALL-CAPS line (min 2 chars total)
    r"|[A-Z][a-zA-Z\s\-&/]{2,59}"       # Title Case line
    r")$"
)

# A line that starts with a cost tag signals an option, not a heading
_COST_LINE_RE = re.compile(r"^\[?\d+\]?\s*(?:CP|JP|WP|Points?)?|^\d+\s*(?:CP|JP|WP)")


def detect_sections(full_text: str) -> list[dict]:
    """
    Split `full_text` into a list of section dicts:
      {
        "id":    str (uuid),
        "title": str,
        "type":  str,   # origins | perks | items | companions | drawbacks | general
        "raw_text": str,
      }
    """
    lines = full_text.splitlines()
    sections: list[dict] = []
    current_title = "Introduction"
    current_lines: list[str] = []

    def flush(title: str, body_lines: list[str]) -> None:
        body = "\n".join(body_lines).strip()
        if body or sections:  # skip empty preamble only if nothing collected yet
            sections.append(
                {
                    "id":       str(uuid.uuid4())[:8],
                    "title":    title.strip(),
                    "type":     _classify_section(title),
                    "raw_text": body,
                }
            )

    for line in lines:
        stripped = line.strip()

        # Skip blank lines for heading detection but keep them in body
        if not stripped:
            current_lines.append(line)
            continue

        is_heading = (
            _HEADING_RE.match(stripped)
            and not _COST_LINE_RE.match(stripped)
            and len(stripped) <= 60
            and len(stripped) >= 2
            and _contains_section_keyword(stripped)
        )

        if is_heading:
            flush(current_title, current_lines)
            current_title = stripped
            current_lines = []
        else:
            current_lines.append(line)

    flush(current_title, current_lines)

    # If we found zero sections, OR every section is "Introduction" with no type,
    # the heading heuristic probably failed — fall back to paragraph split.
    meaningful = [s for s in sections if s["title"] != "Introduction" or s["type"] != "general"]
    if not meaningful:
        logger.warning(
            "Section detection found no meaningful sections — falling back to paragraph split."
        )
        sections = _fallback_paragraph_split(full_text)

    logger.info("Section detection found %d sections.", len(sections))
    return sections


def _contains_section_keyword(line: str) -> bool:
    lower = line.lower()
    for keywords in _TYPE_KEYWORDS.values():
        for kw in keywords:
            if kw in lower:
                return True
    return False


def _classify_section(title: str) -> str:
    lower = title.lower()
    for stype, keywords in _TYPE_KEYWORDS.items():
        for kw in keywords:
            if kw in lower:
                return stype
    return "general"


def _fallback_paragraph_split(text: str) -> list[dict]:
    """Split on double newlines; each paragraph becomes a 'general' section."""
    paragraphs = re.split(r"\n{2,}", text)
    result = []
    for i, para in enumerate(paragraphs):
        para = para.strip()
        if not para:
            continue
        first_line = para.splitlines()[0][:60].strip()
        result.append(
            {
                "id":       str(uuid.uuid4())[:8],
                "title":    first_line or f"Section {i + 1}",
                "type":     "general",
                "raw_text": para,
            }
        )
    return result
