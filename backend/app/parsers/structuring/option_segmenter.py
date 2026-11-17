"""
Option Segmenter
================
Splits a section's raw text into individual ParsedOption objects.

Each Jumpchain option follows a recognisable pattern:
  [COST CP] Option Title
  Description paragraph(s)…
  (sometimes) [Discount text]
  (sometimes) Requires: …

Detection heuristics (in priority order):
  1. Cost-tag line  — "[100 CP] Option Name" or "100 CP — Option"
  2. ALL-CAPS title line followed by non-blank body
  3. Title-Case short line (≤ 60 chars) followed by indented body
  4. Numbered list items

Each detected block is parsed for:
  - title, description, cost, currency
  - requirement / incompatibility markers
  - upgrade sub-options
  - quantity markers (e.g. "may be taken up to 3 times")
"""
from __future__ import annotations

import re
import uuid
import logging
from typing import Optional

from app.parsers.schema import (
    ParsedOption,
    UpgradeDef,
    QuantityRule,
)

logger = logging.getLogger(__name__)

# ── Regex patterns ────────────────────────────────────────────────────────────

# Matches:  [100 CP]  /  (200JP)  /  100 CP  /  Free
_COST_RE = re.compile(
    r"[\[\(]?\s*(?P<free>free|FREE)\s*[\]\)]?"
    r"|[\[\(]?\s*[+\-]?\s*(?P<amount>\d+(?:\.\d+)?)\s*"
    r"(?P<currency>[A-Z]{1,4}P?(?:\s+Points?)?)\s*[\]\)]?",
    re.IGNORECASE,
)

# Matches requirement markers
_REQ_RE   = re.compile(r"(?:requires?|prerequisite)[:\s]+(.+)", re.IGNORECASE)
_INCOMPAT_RE = re.compile(
    r"(?:cannot\s+(?:be\s+)?taken\s+with|incompatible\s+with|mutually\s+exclusive)[:\s]+(.+)",
    re.IGNORECASE,
)

# Quantity markers — matches "up to 3 times", "taken 3 times", "purchased up to 3 times"
_QTY_RE = re.compile(
    r"(?:may\s+be\s+taken|can\s+be\s+(?:taken|purchased)|purchase(?:d)?)"
    r"(?:\s+up\s+to)?\s+(\d+)\s+times?"
    r"|(?:up\s+to)\s+(\d+)\s+times?",
    re.IGNORECASE,
)

# An upgrade sub-option (indented cost tag)
_UPGRADE_RE = re.compile(
    r"^\s+[\[\(]?\s*\+?\s*(?P<cost>\d+)\s*(?P<cur>[A-Z]{1,4}P?)[\]\)]?\s*(?P<title>.+)$"
)

# Line that starts a new option block
_OPTION_START_RE = re.compile(
    r"^(?:[\[\(]?\s*(?:free|\d+(?:\.\d+)?)\s*[A-Z]{1,4}P?[\]\)]?\s*.{1,80})"
    r"|^[A-Z][A-Z\s\-]{2,59}$"   # ALL-CAPS title
)


def segment_options(section_raw_text: str, section_type: str, default_currency: str = "CP") -> list[ParsedOption]:
    """
    Split section raw text into a list of ParsedOption objects.

    Args:
        section_raw_text: The raw text of one detected section.
        section_type: The semantic type (perks, items, drawbacks, …).
        default_currency: Fallback currency if none is detected per-option.

    Returns:
        List of ParsedOption (may be empty for intro/notes sections).
    """
    blocks = _split_into_blocks(section_raw_text)
    options: list[ParsedOption] = []

    for block in blocks:
        opt = _parse_block(block, section_type, default_currency)
        if opt:
            options.append(opt)

    logger.debug(
        "Option segmenter: %d blocks → %d options in section '%s'",
        len(blocks), len(options), section_type,
    )
    return options


def _split_into_blocks(text: str) -> list[str]:
    """
    Split text into option-candidate blocks.
    Strategy: a block starts when we see a cost tag or ALL-CAPS line.
    """
    lines  = text.splitlines()
    blocks: list[str] = []
    current: list[str] = []

    for line in lines:
        stripped = line.strip()
        if not stripped:
            if current:
                current.append("")
            continue

        # A new block starts only when the line *begins* with a proper cost tag
        # e.g. "[100 CP]", "(200JP)", "Free" — NOT a bare number mid-sentence
        is_new_block = bool(
            re.match(
                r"^[\[\(]?\s*[+\-]?\s*(?:free|\d+(?:\.\d+)?)\s*[A-Z]{1,4}P?\b",
                stripped,
                re.IGNORECASE,
            )
            or re.match(r"^[A-Z][A-Z\s\-]{3,59}$", stripped)  # ALL-CAPS heading
        ) and len(stripped) < 120

        if is_new_block and current:
            blocks.append("\n".join(current).strip())
            current = [line]
        else:
            current.append(line)

    if current:
        blocks.append("\n".join(current).strip())

    # Filter blocks that are too short to be real options (likely paragraph prose)
    return [b for b in blocks if b and len(b) >= 10]


def _parse_block(block: str, section_type: str, default_currency: str) -> Optional[ParsedOption]:
    """Parse a single text block into a ParsedOption."""
    lines = block.splitlines()
    if not lines:
        return None

    first_line = lines[0].strip()

    # ── Extract cost from first line ──────────────────────────────────────────
    cost, currency, is_free, title = _extract_cost_and_title(first_line, default_currency)

    if not title:
        return None  # can't identify a title → skip

    # ── Build description from remaining lines (skip upgrades) ────────────────
    desc_lines: list[str]    = []
    upgrades: list[UpgradeDef] = []
    requirements: list[str]  = []
    incompatibilities: list[str] = []
    quantity: Optional[QuantityRule] = None

    for line in lines[1:]:
        stripped = line.strip()
        if not stripped:
            desc_lines.append("")
            continue

        # Upgrade sub-option?
        upg_m = _UPGRADE_RE.match(line)
        if upg_m:
            upgrades.append(
                UpgradeDef(
                    id=str(uuid.uuid4())[:8],
                    title=upg_m.group("title").strip(),
                    extra_cost=float(upg_m.group("cost")),
                )
            )
            continue

        # Requirement?
        req_m = _REQ_RE.search(stripped)
        if req_m:
            requirements.append(req_m.group(1).strip())
            continue

        # Incompatibility?
        inc_m = _INCOMPAT_RE.search(stripped)
        if inc_m:
            incompatibilities.append(inc_m.group(1).strip())
            continue

        # Quantity?
        qty_m = _QTY_RE.search(stripped)
        if qty_m:
            n = int(qty_m.group(1) or qty_m.group(2))
            quantity = QuantityRule(min=1, max=n)

        desc_lines.append(stripped)

        # Quantity check on every description line too
        qty_m_desc = _QTY_RE.search(stripped)
        if qty_m_desc and quantity is None:
            n = int(qty_m_desc.group(1))
            quantity = QuantityRule(min=1, max=n)

    description = "\n".join(desc_lines).strip()

    is_drawback = section_type == "drawbacks" or "drawback" in title.lower()

    return ParsedOption(
        id=str(uuid.uuid4())[:8],
        title=title,
        description=description,
        cost=cost,
        currency=currency,
        is_free=is_free,
        is_drawback=is_drawback,
        requirements=requirements,
        incompatibilities=incompatibilities,
        upgrades=upgrades,
        quantity=quantity,
        raw_text=block,
    )


def _extract_cost_and_title(
    line: str, default_currency: str
) -> tuple[float, str, bool, str]:
    """
    Parse the first line of an option block.
    Returns (cost, currency, is_free, title).
    """
    cost      = 0.0
    currency  = default_currency
    is_free   = False
    remainder = line

    m = _COST_RE.search(line)
    if m:
        if m.group("free"):
            is_free = True
            cost    = 0.0
        else:
            try:
                cost = float(m.group("amount"))
            except (TypeError, ValueError):
                cost = 0.0
            cur_raw = (m.group("currency") or "").strip().upper()
            if cur_raw:
                currency = cur_raw

        # Remove the cost tag from the line to get the title
        remainder = (line[: m.start()] + line[m.end() :]).strip()
        remainder = re.sub(r"^[\-–—:]+\s*", "", remainder).strip()

    title = remainder[:100].strip()
    return cost, currency, is_free, title
