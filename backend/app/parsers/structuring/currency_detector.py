"""
Currency Detector
=================
Scans the full document text for currency definitions:
  - Currency abbreviations (CP, JP, WP, SP, custom)
  - Starting budgets ("You begin with 1000 CP")
  - Persistent / warehouse currencies

Returns a list of CurrencyDef ready for the ParsedDocument.
"""
from __future__ import annotations

import re
import logging

from app.parsers.schema import CurrencyDef

logger = logging.getLogger(__name__)

# ── Patterns ──────────────────────────────────────────────────────────────────

# "You receive / start with / begin with 1000 CP"
_BUDGET_RE = re.compile(
    r"(?:start(?:ing)?\s+(?:budget|with|points?)|"
    r"receive|begin\s+with|given|have)\s+"
    r"(?P<amount>\d[\d,]*)\s+"
    # The keyword part is case-insensitive, the currency is not: "have 1 discount" must not read as "1 DISC".
    r"(?P<currency>(?-i:[A-Z]{1,4}P?)(?:\s+Points?)?)\b",
    re.IGNORECASE,
)

# "[1000 CP]" or "(1000 JP)" at the start of a preamble line
_BRACKET_BUDGET_RE = re.compile(
    r"[\[\(]\s*(?P<amount>\d[\d,]*)\s+"
    r"(?P<currency>[A-Z]{1,4}P?(?:\s+Points?)?)\s*[\]\)]"
)

# Standalone abbreviation mentions (to detect unknown currencies)
_ABBREV_RE = re.compile(r"\b([A-Z]{1,4}P)\b")

# Known persistent / warehouse keywords
_PERSISTENT_KEYWORDS = ["warehouse", "cosmic warehouse", "worm"]

# Default well-known abbreviations and their canonical budget
_KNOWN_DEFAULTS: dict[str, float] = {
    "CP":  1000.0,
    "JP":  1000.0,
    "WP":  1000.0,
    "SP":  1000.0,
    "BP":  1000.0,
}


def detect_currencies(full_text: str) -> list[CurrencyDef]:
    """
    Scan `full_text` and return a deduplicated list of CurrencyDef.

    Priority:
      1. Explicit budget statements ("You start with 1000 CP")
      2. Bracket budget markers ("[1000 CP]" in the preamble)
      3. Abbreviation scan fallback with default budgets
    """
    found: dict[str, CurrencyDef] = {}

    # ── Pass 1: explicit budget statements ────────────────────────────────────
    for m in _BUDGET_RE.finditer(full_text):
        name = _normalise_currency(m.group("currency"))
        amount = float(m.group("amount").replace(",", ""))
        ctype = _classify_currency(name, full_text)
        if name not in found:
            found[name] = CurrencyDef(name=name, starting_budget=amount, type=ctype)
            logger.debug("Currency detected (budget stmt): %s = %.0f", name, amount)

    # ── Pass 2: bracket budget markers ────────────────────────────────────────
    for m in _BRACKET_BUDGET_RE.finditer(full_text[:3000]):  # only check preamble
        name = _normalise_currency(m.group("currency"))
        amount = float(m.group("amount").replace(",", ""))
        ctype = _classify_currency(name, full_text)
        if name not in found:
            found[name] = CurrencyDef(name=name, starting_budget=amount, type=ctype)
            logger.debug("Currency detected (bracket): %s = %.0f", name, amount)

    # ── Pass 3: abbreviation scan — find any XP/CP/JP etc. with default budget ─
    for m in _ABBREV_RE.finditer(full_text):
        name = m.group(1).upper()
        if name not in found and name in _KNOWN_DEFAULTS:
            found[name] = CurrencyDef(
                name=name,
                starting_budget=_KNOWN_DEFAULTS[name],
                type=_classify_currency(name, full_text),
            )
            logger.debug("Currency detected (abbrev scan): %s", name)

    # ── Fallback: if nothing found, assume 1000 CP ────────────────────────────
    if not found:
        logger.warning("No currency detected — defaulting to 1000 CP.")
        found["CP"] = CurrencyDef(name="CP", starting_budget=1000.0, type="standard")

    return list(found.values())


def _normalise_currency(raw: str) -> str:
    """Uppercase + strip 'Points' suffix so 'Choice Points' → 'CP'."""
    raw = raw.strip().upper()
    raw = re.sub(r"\s*POINTS?\s*$", "", raw).strip()
    # Abbreviate multi-word currencies: "CHOICE POINTS" → "CP"
    if " " in raw:
        raw = "".join(word[0] for word in raw.split())
    return raw


def _classify_currency(name: str, text: str) -> str:
    lower = text.lower()
    for kw in _PERSISTENT_KEYWORDS:
        if kw in lower:
            return "persistent"
    if name in ("WP",):
        return "persistent"
    return "standard"
