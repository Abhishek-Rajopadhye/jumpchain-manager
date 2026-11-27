"""
Entry model + parsing helpers shared by the layout and LLM structurers
=======================================================================
Both structurers produce a flat list of `Entry` objects (one per selectable item,
with the section/sub-section it sat under).  `assemble.py` then turns entries into
a ParsedDocument: applying tier costs, resolving names to option IDs, etc.

Keeping this intermediate form means "what does the PDF say" (structurers) is
separate from "what does it mean for the rule engine" (assemble).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Optional

from app.parsers.textutil import collapse_ws


@dataclass
class Entry:
    section: str
    title: str
    subsection: str = ""
    description: str = ""
    annotation: str = ""                     # raw "(…)" text taken from the title
    cost: Optional[float] = None             # explicit cost; None = inherit the sub-section tier
    currency: Optional[str] = None
    is_free: bool = False                    # free for everyone
    is_drawback: Optional[bool] = None
    free_for: list[str] = field(default_factory=list)       # origin names it is free for
    discount_for: list[str] = field(default_factory=list)  # origin names that get 50% off
    undiscounted: bool = False
    restricted_to: list[str] = field(default_factory=list)  # names; at least one must be selected
    requirements: list[str] = field(default_factory=list)   # names of other options
    incompatibilities: list[str] = field(default_factory=list)
    max_quantity: Optional[int] = None
    cost_note: str = ""
    tags: list[str] = field(default_factory=list)
    negative_notation: bool = False          # cost written as "(-100)"

    def add_text(self, para: str) -> None:
        para = para.strip()
        if not para:
            return
        if not self.description:
            self.description = para
        elif re.search(r"[.!?:\"”’)]$", self.description):
            self.description += "\n" + para
        else:                                  # sentence continues across a paragraph/page break
            self.description += " " + para


# ── Section classification ────────────────────────────────────────────────────

# Ordered: the first matching rule wins, so "Division Perks" is perks, not an origin.
_SECTION_RULES: list[tuple[str, re.Pattern]] = [(t, re.compile(p, re.I)) for t, p in [
    ("notes",      r"^(introduction|notes?|end options?|jump reward|rules|credits|changelog|age\s*(&|and)\s*gender|summary|how to use|front matter)\b"),
    ("drawbacks",  r"drawback|flaw|disadvantage|complication"),
    ("scenarios",  r"scenario|challenge|quest"),
    ("companions", r"companion|follower|\ball(y|ies)\b"),
    ("perks",      r"perk|power|abilit|skill|talent|\btrait|\bstats?\b"),
    ("transport",  r"transport|vehicle|\bships?\b|\bmounts?\b|fleet"),
    ("warehouse",  r"\bbases?\b|warehouse|facilit|housing|propert"),
    ("items",      r"\bitems?\b|equipment|gear|weapon|artifact|purchase|supplies|inventory"),
    ("origins",    r"origin|background|heritage|\b(race|species|class|rank|branch|division|faction|time|era|location|setting|identity|identities|region|build|body type)s?\b"),
]]


def classify_section_title(title: str) -> str:
    t = collapse_ws(title)
    for kind, rx in _SECTION_RULES:
        if rx.search(t):
            return kind
    return "general"


# ── Tier headings ("100 CP Perks", "Free") ────────────────────────────────────

_TIER_RE = re.compile(r"^(?:(?P<free>free)|(?P<n>\d[\d,]*(?:\.\d+)?)\s*(?P<cur>[A-Za-z]{1,3}P)?)\b", re.I)


def parse_tier(subsection: str) -> Optional[tuple[float, bool, Optional[str]]]:
    """'100 CP Perks' -> (100, False, 'CP');  'Free' -> (0, True, None);  otherwise None."""
    m = _TIER_RE.match(collapse_ws(subsection))
    if not m:
        return None
    if m.group("free"):
        return 0.0, True, None
    return float(m.group("n").replace(",", "")), False, (m.group("cur") or "").upper() or None


# ── Title + "(annotation)" parsing ────────────────────────────────────────────

@dataclass
class Annotation:
    cost: Optional[float] = None
    currency: Optional[str] = None
    is_free: bool = False
    free_for: list[str] = field(default_factory=list)
    discount_for: list[str] = field(default_factory=list)
    undiscounted: bool = False
    restricted_to: list[str] = field(default_factory=list)
    cost_note: str = ""
    negative: bool = False

    @property
    def recognized(self) -> bool:
        return (self.cost is not None or self.is_free or bool(self.free_for) or bool(self.discount_for)
                or self.undiscounted or bool(self.restricted_to))


_NUM_RE = re.compile(r"(?<![\w.])(-?\d[\d,]*(?:\.\d+)?)(?:\s*/\s*(\d[\d,]*(?:\.\d+)?))?\s*([A-Za-z]{1,3}P)?(?![\w])", re.I)
_FREE_SLASH_RE = re.compile(r"^free\s*/\s*(\d[\d,]*(?:\.\d+)?)\s*([A-Za-z]{1,3}P)?\s*$", re.I)
_MODE_RE = re.compile(r"^(free|discount(?:ed)?|undiscounted)\b[\s:]*(.*)$", re.I)
_ONLY_RE = re.compile(r"^(.*?)\s+only\.?$", re.I)


def _names(text: str) -> list[str]:
    return [n for n in (collapse_ws(x).strip(".") for x in re.split(r"\s*(?:,|\band\b|&)\s*", text)) if n]


def parse_annotation(inner: str) -> Annotation:
    """
    Interpret the text inside a title's trailing parentheses.

      "100 CP"                     cost 100
      "Free"                       free for everyone
      "Free Squaddie"              free for Squaddie
      "Discount Non-Com, Officer"  half price for Non-Com and Officer
      "Undiscounted All Divisions" no discounts
      "100cp, Free Civilian"       cost 100, free for Civilian
      "Free/50 CP"                 first is free, then 50 CP (kept as a note)
      "0/100 CP"                   0 CP, or 100 CP in some cases (kept as a note)
      "-100"                       written as a negative: a 100 CP purchase
      "400 CP Non-Com Only"        cost 400, only for Non-Com
      "Ancient Warfare Only"       only with that choice
    """
    a = Annotation()
    s = collapse_ws(inner)

    m = _FREE_SLASH_RE.match(s)
    if m:
        a.is_free, a.cost = True, 0.0
        a.cost_note = f"Free for the first, {m.group(1)} {(m.group(2) or 'CP').upper()} for each additional"
        return a

    m = _NUM_RE.search(s)
    if m:
        first = float(m.group(1).replace(",", ""))
        second = m.group(2)
        if first < 0:
            a.negative = True
        a.cost = abs(first)
        a.currency = (m.group(3) or "").upper() or None
        if second is not None:
            a.cost_note = f"Listed as {m.group(1)}/{second} {a.currency or 'CP'}; the first value is used"
        s = collapse_ws((s[: m.start()] + " " + s[m.end():]))
        s = s.strip(" ,;")

    mode: Optional[str] = None
    leftovers: list[str] = []
    for token in re.split(r"\s*[,;]\s*", s):
        token = token.strip()
        if not token:
            continue
        only = _ONLY_RE.match(token)
        if only:
            a.restricted_to += _names(only.group(1))
            continue
        mm = _MODE_RE.match(token)
        if mm:
            kw, rest = mm.group(1).lower(), mm.group(2)
            mode = "free" if kw == "free" else "undiscounted" if kw == "undiscounted" else "discount"
            names = _names(rest)
            if mode == "undiscounted":
                a.undiscounted = True
            elif not names:
                if mode == "free":
                    a.is_free = True
            else:
                (a.free_for if mode == "free" else a.discount_for).extend(names)
            continue
        if mode in ("free", "discount"):          # "Discount Non-Com, Officer": Officer continues the list
            (a.free_for if mode == "free" else a.discount_for).extend(_names(token))
        else:
            leftovers.append(token)
    if leftovers:
        note = ", ".join(leftovers)
        a.cost_note = f"{a.cost_note}; {note}" if a.cost_note else note
    return a


_TITLE_PAREN_RE = re.compile(r"^(?P<title>.*?)\s*\((?P<inner>[^()]*)\)\s*:?\s*$")
_PREFIX_TAG_RE = re.compile(r"^\[(?P<tag>[A-Za-z ]{2,20})\]\s*")
# Bold lead-ins that label part of the previous entry rather than starting a new one
LABEL_RE = re.compile(r"^(end reward|reward|rewards|note|notes|requirements?|prerequisites?|restrictions?|effects?|benefits?|upgrades?|drawbacks?|special)\s*:?$", re.I)


def parse_title(raw: str) -> tuple[str, Annotation, str, list[str]]:
    """'**[Alternate]Name (Free Squaddie):**' -> (title, Annotation, annotation_text, tags)."""
    t = collapse_ws(raw)
    tags: list[str] = []
    m = _PREFIX_TAG_RE.match(t)
    if m:
        tags.append(m.group("tag").strip().lower())
        t = t[m.end():]
    ann, ann_text = Annotation(), ""
    m = _TITLE_PAREN_RE.match(t)
    if m:
        cand = parse_annotation(m.group("inner"))
        if cand.recognized:
            ann, ann_text, t = cand, collapse_ws(m.group("inner")), m.group("title")
    return t.strip().rstrip(":").strip(), ann, ann_text, tags
