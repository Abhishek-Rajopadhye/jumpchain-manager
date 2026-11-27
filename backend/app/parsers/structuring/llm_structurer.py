"""
LLM structurer
==============
For documents the layout structurer can't read: scanned PDFs (OCR text has no fonts),
unusual formats, or when you simply want a model's interpretation.

How it works
  1. The document is split into numbered paragraphs  [P1] [P2] …  (using the layout markers when present).
  2. Paragraphs are grouped into chunks of ~6k characters at option boundaries.
  3. For each chunk the LLM returns JSON: one entry per option, with the *paragraph numbers*
     that make up the option plus the interpreted fields (cost, free_for, restricted_to, …).
  4. Descriptions are copied verbatim from the source paragraphs, never from the model, so a
     model can't paraphrase or invent an option's text.
  5. Entries go through the same assemble() step as the layout structurer (tier costs,
     deterministic IDs, name -> ID resolution).

Robustness: tolerant JSON extraction (code fences, trailing commas, truncated output), schema
validation with coercion, up to 2 retries with the error fed back, and a per-chunk fallback to
the layout structurer when the model keeps failing.
"""
from __future__ import annotations

import json
import logging
import re
from typing import Optional

from pydantic import BaseModel, ConfigDict, ValidationError, field_validator

from app.parsers.schema import ParsedDocument, RawDocument
from app.parsers.structuring.assemble import assemble
from app.parsers.structuring.entries import Entry, parse_title
from app.parsers.structuring.layout_structurer import _LONE_TAG, parse_layout
from app.parsers.textutil import collapse_ws, norm_name

logger = logging.getLogger(__name__)

MAX_CHUNK_CHARS = 6000
MAX_ATTEMPTS = 3

SYSTEM_PROMPT = """You extract the selectable options from a Jumpchain / CYOA (choose-your-own-adventure) document and return them as JSON.

The document text is split into numbered paragraphs, written [P12]. Layout markers are included when available:
  "# Name"   a section heading
  "## Name"  a sub-heading (often a price tier such as "100 CP Perks")
  "**bold**" usually the name of an option

Return ONLY a JSON object of the form {"entries": [ ... ]}  (no prose, no code fences).

One entry per option (a perk, origin/background, item, vehicle, companion option, scenario, drawback, ...).
Do NOT output introductions, rules text, notes or headings as entries.

Fields of each entry:
  "section"       the section it belongs to, e.g. "Perks" (use CONTEXT when the chunk starts mid-section)
  "subsection"    its sub-heading, or ""
  "title"         the option's name only: no cost, no parentheses
  "paragraphs"    numbers of ALL paragraphs that make up this option: its first paragraph plus any plain paragraphs that
                  continue it (e.g. after a page break), e.g. [12] or [12, 13]. Do NOT copy the text.
  "cost"          points it costs as a number, or null if it states no price of its own (the sub-heading may set it)
  "currency"      e.g. "CP", or null
  "is_free"       true only if it is free for everyone
  "is_drawback"   true if taking it GIVES points (drawbacks, complications)
  "free_for"      names of origins / ranks / backgrounds it is free for   (text "Free Alpha" gives ["Alpha"])
  "discount_for"  names that get a discount                                (text "Discount Beta, Gamma" gives ["Beta", "Gamma"])
  "undiscounted"  true if it is explicitly never discounted
  "restricted_to" names it is limited to                                   (text "Delta Only" gives ["Delta"])
  "requirements"  names of other options it requires
  "incompatibilities"  names of options it cannot be combined with
  "max_quantity"  how many times it can be taken, or null
  "cost_note"     cost wording that does not fit one number, otherwise ""

Costs are positive numbers ("(-100)" means it costs 100). Keep names exactly as written in the document.

Names (free_for, discount_for, restricted_to, requirements, incompatibilities) must be copied from the document text of
that option. If an option does not say who it is free for, discounted for or restricted to, return an empty list. Never
invent a name, and never reuse a name from these instructions: Alpha, Beta, Gamma and Delta are placeholders, not real data."""


# ── validated output schema ───────────────────────────────────────────────────

def _to_list(v):
    if v is None or v == "":
        return []
    if isinstance(v, str):
        return [x.strip() for x in re.split(r"\s*[,;]\s*", v) if x.strip()]
    return list(v)


class LLMEntry(BaseModel):
    model_config = ConfigDict(extra="ignore")

    section: str = ""
    subsection: str = ""
    title: str
    paragraphs: list[int] = []
    description: str = ""
    cost: Optional[float] = None
    currency: Optional[str] = None
    is_free: bool = False
    is_drawback: Optional[bool] = None
    free_for: list[str] = []
    discount_for: list[str] = []
    undiscounted: bool = False
    restricted_to: list[str] = []
    requirements: list[str] = []
    incompatibilities: list[str] = []
    max_quantity: Optional[int] = None
    cost_note: str = ""

    @field_validator("cost", "max_quantity", mode="before")
    @classmethod
    def _num(cls, v):
        if v in (None, "", "null"):
            return None
        if isinstance(v, str):
            m = re.search(r"-?\d[\d,]*(?:\.\d+)?", v)
            if not m:
                return None
            v = m.group(0).replace(",", "")
        return abs(float(v))

    @field_validator("max_quantity", mode="after")
    @classmethod
    def _qty(cls, v):
        return int(v) if v else None

    @field_validator("paragraphs", mode="before")
    @classmethod
    def _paras(cls, v):
        out = []
        for x in (v if isinstance(v, list) else [v] if v not in (None, "") else []):
            m = re.search(r"\d+", str(x))
            if m:
                out.append(int(m.group(0)))
        return out

    @field_validator("free_for", "discount_for", "restricted_to", "requirements", "incompatibilities", mode="before")
    @classmethod
    def _lists(cls, v):
        return _to_list(v)

    @field_validator("section", "subsection", "title", "description", "cost_note", mode="before")
    @classmethod
    def _str(cls, v):
        return "" if v is None else str(v)

    @field_validator("title", mode="after")
    @classmethod
    def _clean_title(cls, v: str) -> str:
        """Models sometimes keep a list marker or dash in front of the name ("--Singing in the Rain")."""
        return re.sub(r"^[\s\-\u2013\u2014\u2022\u00b7*#>]+", "", v).strip()

    @field_validator("currency", mode="before")
    @classmethod
    def _cur(cls, v):
        v = (str(v).strip().upper() if v else "")
        return v or None


# ── tolerant JSON extraction ──────────────────────────────────────────────────

def extract_json(text: str):
    """Pull a JSON value out of an LLM reply: fences, chatter, trailing commas, truncation."""
    t = text.strip()
    fence = re.search(r"```(?:json)?\s*(.*?)```", t, re.S | re.I)
    if fence:
        t = fence.group(1).strip()
    start = min([i for i in (t.find("{"), t.find("[")) if i >= 0], default=-1)
    if start < 0:
        raise ValueError("no JSON object found in the reply")
    t = t[start:]
    candidates = [t]
    end = max(t.rfind("}"), t.rfind("]"))
    if end > 0:
        candidates.append(t[: end + 1])
    # truncated output: cut back to the last complete entry and close the structure
    last = t.rfind("},")
    if last > 0:
        candidates.append(t[: last + 1] + "]}")
        candidates.append(t[: last + 1] + "]")
    err: Exception | None = None
    for c in candidates:
        for variant in (c, re.sub(r",\s*([}\]])", r"\1", c)):
            try:
                return json.loads(variant)
            except json.JSONDecodeError as e:
                err = e
    raise ValueError(f"invalid JSON: {err}")


def parse_entries(reply: str) -> list[LLMEntry]:
    data = extract_json(reply)
    items = data.get("entries") if isinstance(data, dict) else data
    if not isinstance(items, list):
        raise ValueError('expected {"entries": [...]}')
    out, errors = [], []
    for i, item in enumerate(items):
        try:
            e = LLMEntry.model_validate(item)
            if e.title.strip():
                out.append(e)
        except ValidationError as exc:
            errors.append(f"entry {i}: {exc.errors()[0]['msg']}")
    if items and not out:
        raise ValueError("no valid entries; " + "; ".join(errors[:3]))
    return out


# ── paragraphs and chunks ─────────────────────────────────────────────────────

def _paragraphs(raw: RawDocument) -> list[str]:
    paras: list[str] = []
    for page in raw.pages:
        src = page.marked_text or page.raw_text
        paras += [p.strip() for p in re.split(r"\n\s*\n", src) if p.strip()]
    return paras


def make_chunks(paras: list[str], max_chars: int = MAX_CHUNK_CHARS) -> list[tuple[int, int]]:
    """Index ranges [start, end) of ~max_chars each, cut just before an option/heading when possible."""
    chunks, start, size = [], 0, 0
    for i, p in enumerate(paras):
        boundary = p.startswith(("**", "#", "%"))
        if size and size + len(p) > max_chars and (boundary or size > 1.3 * max_chars):
            cut = i
            while cut > start + 1 and paras[cut - 1].startswith(("# ", "## ", "% ")):
                cut -= 1                      # keep headings together with the options they introduce
            chunks.append((start, cut))
            start, size = cut, sum(len(q) + 8 for q in paras[cut:i])
        size += len(p) + 8
    if start < len(paras):
        chunks.append((start, len(paras)))
    return chunks


def heading_context(paras: list[str], upto: int) -> tuple[str, str]:
    """The section / sub-section in force just before paragraph `upto` (from layout markers)."""
    section, sub = "", ""
    for p in paras[:upto]:
        if p.startswith("# "):
            section, sub = collapse_ws(p[2:]), ""
        elif p.startswith("## "):
            sub = collapse_ws(p[3:])
    return section, sub


def _render(paras: list[str], start: int, end: int) -> str:
    return "\n\n".join(f"[P{i + 1}] {paras[i]}" for i in range(start, end))


def _strip_markers(s: str) -> str:
    return s.replace("**", "")


def _entry_from_llm(le: LLMEntry, paras: list[str], lo: int, hi: int, default_section: str, default_sub: str) -> Entry:
    idx = [p - 1 for p in le.paragraphs if lo <= p - 1 < hi]
    annotation = ""
    desc_parts: list[str] = []
    for n, i in enumerate(sorted(set(idx))):
        text = paras[i]
        m = re.match(r"^(?:\[[^\]]{2,20}\])?\s*\*\*(.+?)\*\*\s*(.*)$", text, re.S)
        if n == 0 and m:
            annotation = parse_title(m.group(1))[2]
            text = m.group(2)
        text = _strip_markers(text).strip()
        if text:
            desc_parts.append(text)
    e = Entry(
        section=le.section.strip() or default_section or "Front Matter",
        subsection=le.subsection.strip() if le.section.strip() or le.subsection.strip() else default_sub,
        title=collapse_ws(le.title).rstrip(":"),
        annotation=annotation, cost=le.cost, currency=le.currency, is_free=le.is_free,
        is_drawback=le.is_drawback, free_for=le.free_for, discount_for=le.discount_for,
        undiscounted=le.undiscounted, restricted_to=le.restricted_to, requirements=le.requirements,
        incompatibilities=le.incompatibilities, max_quantity=le.max_quantity, cost_note=le.cost_note,
    )
    if desc_parts:
        for part in desc_parts:
            e.add_text(part)
    elif le.description:
        e.description = le.description.strip()
    return e


# ── grounding: names must exist in the document ───────────────────────────────

_NOT_NAMES = {"", "here", "none", "n a", "na", "null", "nil", "any", "all", "everyone", "everybody", "no one", "nobody", "unknown"}
_NAME_FIELDS = ("free_for", "discount_for", "restricted_to", "requirements", "incompatibilities")


def _is_grounded(name: str, haystack: str) -> bool:
    """Is `name` something the document actually says? `haystack` is the normalised document text padded with spaces."""
    n = norm_name(name)
    if n in _NOT_NAMES:
        return False
    if f" {n} " in haystack:
        return True
    if n.startswith("all "):                                   # "All Divisions" -> the section whose items are Division(s)
        stem = n[4:].rstrip("s")
        return bool(stem) and f" {stem}" in haystack
    return False


def ground_entry(le: LLMEntry, haystack: str, dropped: list[str]) -> None:
    """
    Remove names the model attached to an option that appear nowhere in the document. Small local models copy
    examples from the prompt or make up plausible names; an unresolved name is harmless to the rule engine but
    clutters the warnings and, worse, could later be matched to the wrong option.
    """
    for f in _NAME_FIELDS:
        names = getattr(le, f)
        kept = [n for n in names if _is_grounded(n, haystack)]
        dropped += [f"{le.title} → {n}" for n in names if n not in kept]
        setattr(le, f, kept)


# ── asking the model, with splitting when it keeps failing ────────────────────

MAX_SPLIT_DEPTH = 3


def _ask(llm, paras: list[str], lo: int, hi: int, section: str, sub: str, label: str) -> tuple[Optional[list[LLMEntry]], str]:
    """One chunk, up to MAX_ATTEMPTS tries. Returns (entries or None, last error)."""
    user = (f'CONTEXT: the previous chunk ended in section "{section}", sub-section "{sub}".\n\n'
            f"DOCUMENT CHUNK:\n{_render(paras, lo, hi)}\n\nReturn the JSON now.")
    last_err = ""
    for attempt in range(1, MAX_ATTEMPTS + 1):
        prompt = user if not last_err else (
            user + f"\n\nYour previous reply could not be used ({last_err}). Reply with ONLY the JSON object.")
        try:
            reply = llm.chat_json(SYSTEM_PROMPT, prompt, max_tokens=4096, temperature=0.0)
            return parse_entries(reply), ""
        except RuntimeError as exc:                 # connection / auth / quota: retrying won't help
            raise RuntimeError(f"LLM call failed on {label}: {exc}") from exc
        except ValueError as exc:
            last_err = str(exc)[:200]
            logger.warning("LLM %s attempt %d unusable: %s", label, attempt, last_err)
    return None, last_err


def _split_point(paras: list[str], lo: int, hi: int) -> int:
    mid = (lo + hi) // 2
    for i in range(mid, hi):
        if paras[i].startswith(("**", "#", "%")):
            return i if i > lo else mid
    return mid


def _extract(llm, paras, lo, hi, section, sub, has_layout, label, depth=0):
    """
    Entries for paragraphs [lo, hi). When the model's reply is unusable after its retries, the range is cut in two
    and each half asked again (long answers are what usually breaks), down to MAX_SPLIT_DEPTH levels.

    Returns (entries as (LLMEntry, lo, hi), ranges that still failed as (lo, hi, error), number of splits made).
    """
    got, err = _ask(llm, paras, lo, hi, section, sub, label)
    if got is not None:
        return [(le, lo, hi) for le in got], [], 0
    if depth >= MAX_SPLIT_DEPTH or hi - lo < 2:
        return [], [(lo, hi, err)], 0
    mid = _split_point(paras, lo, hi)
    first, f1, n1 = _extract(llm, paras, lo, mid, section, sub, has_layout, label, depth + 1)
    if has_layout:
        sec2, sub2 = heading_context(paras, mid)
    else:
        sec2, sub2 = (first[-1][0].section or section, first[-1][0].subsection) if first else (section, sub)
    second, f2, n2 = _extract(llm, paras, mid, hi, sec2 or section, sub2, has_layout, label, depth + 1)
    return first + second, f1 + f2, 1 + n1 + n2


# ── main entry point ──────────────────────────────────────────────────────────

def structure_with_llm(
    raw: RawDocument,
    doc_id: str,
    doc_name: str,
    doc_type: str,
    parser_used: str,
    llm_plugin: Optional[str] = None,
    llm=None,
    max_chunk_chars: int = MAX_CHUNK_CHARS,
) -> ParsedDocument:
    from app.core.config import settings
    from app.llm.base import get_llm

    plugin = llm_plugin or settings.llm_plugin
    llm = llm or get_llm(plugin)
    paras = _paragraphs(raw)
    if not paras:
        raise ValueError("The document has no extractable text (it is probably images only). Use structurer=vision to have a vision model read the pages, or run OCR first (parser=tesseract).")
    chunks = make_chunks(paras, max_chunk_chars)
    has_layout = any(p.marked_text for p in raw.pages)

    warnings: list[str] = []
    ordered: list[tuple[float, Entry]] = []           # (position in the document, entry)
    claimed: dict[int, Entry] = {}                    # paragraph index -> the entry that used it
    section, sub = "", ""
    failed = 0

    full = "\n\n".join(p.raw_text for p in raw.pages if p.raw_text)
    haystack = f" {norm_name(full)} "
    invented: list[str] = []
    split_chunks = 0

    for ci, (lo, hi) in enumerate(chunks, 1):
        if has_layout:                                # headings are authoritative when we have them
            section, sub = heading_context(paras, lo)
        label = f"chunk {ci}/{len(chunks)}"
        found, failures, splits = _extract(llm, paras, lo, hi, section, sub, has_layout, label)

        if splits:
            split_chunks += 1
            if not failures:
                warnings.append(f"Chunk {ci}/{len(chunks)}: the model's first answer was unusable; it was asked again in {splits + 1} smaller pieces and those worked.")
        for flo, fhi, err in failures:
            failed += 1
            if has_layout:                          # deterministic fallback for just the part that failed
                res = parse_layout(["\n\n".join(paras[flo:fhi])], *heading_context(paras, flo))
                for k, e in enumerate(res.entries):
                    ordered.append((flo + 0.001 * k, e))
                    section, sub = e.section, e.subsection
                warnings.append(f"Chunk {ci}/{len(chunks)}: the model's output was unusable ({err}); used the layout structurer for paragraphs {flo + 1}-{fhi}.")
            else:
                warnings.append(f"Chunk {ci}/{len(chunks)} was skipped for paragraphs {flo + 1}-{fhi}: the model's output was unusable ({err}).")

        for le, elo, ehi in found:
            ground_entry(le, haystack, invented)
            e = _entry_from_llm(le, paras, elo, ehi, section, sub)
            idx = [p - 1 for p in le.paragraphs if elo <= p - 1 < ehi]
            ordered.append((min(idx) if idx else elo + 0.5, e))
            for i in idx:
                claimed[i] = e
            section, sub = e.section, e.subsection

    # Paragraphs no option claimed.  With layout markers we can tell what they are:
    #   - plain text right after an option continues it (page breaks, multi-paragraph options)
    #   - a bold-titled paragraph the model skipped is recovered deterministically
    #   - everything else is section notes
    notes: dict[str, list[str]] = {}
    order: list[str] = []
    sec, sub, owner, recovered = "", "", None, 0
    pending_tags: list[str] = []

    def see(name: str) -> None:
        if name and name not in order:
            order.append(name)

    for i, p in enumerate(paras):
        if p.startswith("# "):
            sec, sub, owner = collapse_ws(p[2:]), "", None
            see(sec)
        elif p.startswith("## "):
            sub, owner = collapse_ws(p[3:]), None
        elif p.startswith("% "):
            continue
        elif i in claimed:
            owner = claimed[i]
            sec, sub = owner.section, owner.subsection
            see(sec)
            if pending_tags:
                owner.tags, pending_tags = pending_tags + [t for t in owner.tags if t not in pending_tags], []
        elif has_layout and _LONE_TAG.match(p):          # "[Alternate]" on its own line tags the NEXT option
            pending_tags.append(_LONE_TAG.match(p).group("tag").lower())
        elif has_layout and p.startswith("**") or (has_layout and re.match(r"^\[[^\]]{2,20}\]\s*\*\*", p)):
            res = parse_layout([p], sec, sub)
            if res.entries:
                ordered.append((i, res.entries[0]))
                owner, recovered = res.entries[0], recovered + 1
                if pending_tags:
                    owner.tags, pending_tags = pending_tags + owner.tags, []
                see(owner.section)
        elif has_layout and owner is not None:
            owner.add_text(_strip_markers(p))
        else:
            see(sec or "Front Matter")
            notes.setdefault(sec or "Front Matter", []).append(_strip_markers(p))
    entries = [e for _, e in sorted(ordered, key=lambda t: t[0])]
    if recovered:
        warnings.append(f"{recovered} option(s) the model skipped were recovered from the document's formatting.")

    warnings.insert(0, f"Parsed with {plugin}: {len(chunks)} chunk(s), {len(entries)} option(s)"
                       + (f", {failed} piece(s) needed a fallback" if failed else "")
                       + (f", {split_chunks} chunk(s) re-asked in smaller pieces" if split_chunks else "") + ".")
    if invented:
        sample = "; ".join(invented[:4]) + (" …" if len(invented) > 4 else "")
        warnings.append(f"{len(invented)} name(s) the model attached to options appear nowhere in the document and were ignored "
                        f"(models sometimes invent them): {sample}")
    return assemble(entries, notes, order, doc_id=doc_id, doc_name=doc_name, doc_type=doc_type,
                    parser_used=f"{parser_used}+llm", structurer_used=f"llm:{plugin}",
                    full_text=full, page_count=raw.metadata.page_count, warnings=warnings)
