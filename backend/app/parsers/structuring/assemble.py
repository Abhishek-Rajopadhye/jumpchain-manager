"""
Assemble
========
Turns a flat list of Entry objects into a ParsedDocument the rule engine can use:

  * tier costs      "100 CP Perks" gives the cost of entries that don't state their own
  * deterministic IDs  (section.subsection.title) so re-parsing doesn't invalidate saved sessions
  * name resolution "Free Squaddie", "Requires: X", "Ancient Warfare Only" become option IDs;
                    anything that cannot be resolved is reported, never enforced (an
                    unresolvable requirement would otherwise make an option unselectable)
  * budgets         starting CP from the introduction, plus any other currencies used
"""
from __future__ import annotations

import difflib
import re
from typing import Optional

from app.parsers.schema import (
    CurrencyDef, DiscountRule, ParsedDocument, ParsedOption, ParsedSection, QuantityRule,
)
from app.parsers.structuring.currency_detector import detect_currencies
from app.parsers.structuring.entries import Entry, classify_section_title, parse_tier
from app.parsers.textutil import collapse_ws, norm_name, slugify

# ── starting budget ───────────────────────────────────────────────────────────

_BUDGET_RE = re.compile(
    r"(?:take|start(?:ing)?(?:\s+with)?|begin(?:\s+with)?|receive|gain|given|you\s+have|standard|budget\s+of|allowance\s+of)"
    r"\s+(?:a\s+|an\s+|the\s+)?(?:[A-Za-z]+\s+){0,2}?(\d[\d,]*)\s*((?-i:CP|cp|[A-Z]{1,3}P))\b",
    re.I,
)


def detect_budget(full_text: str, warnings: list[str]) -> list[CurrencyDef]:
    intro = full_text[:6000]
    found = [(float(m.group(1).replace(",", "")), m.group(2).upper()) for m in _BUDGET_RE.finditer(intro)]
    if found:
        amounts = sorted({a for a, _ in found})
        best = max(found, key=lambda x: x[0])
        if len(amounts) > 1:
            warnings.append(
                f"Several starting budgets are mentioned in the introduction ({', '.join(f'{a:.0f}' for a in amounts)}); "
                f"using the largest ({best[0]:.0f} {best[1]}). The smaller one is usually the 'supplement' amount."
            )
        return [CurrencyDef(name=best[1], starting_budget=best[0])]
    legacy = detect_currencies(intro)
    warnings.append(f"No clear starting-budget statement found; assumed {legacy[0].starting_budget:.0f} {legacy[0].name}. "
                    "Set the real amount from the document details (the pencil next to the budget).")
    return legacy[:1]


# ── category stipends ("You get a 400 CP stipend to spend in this section") ───

_STIPEND_RES = [re.compile(p, re.I) for p in (
    r"(\d[\d,]*)\s*([A-Za-z]{1,3}P)\s+(?:stipend|allowance)\b",
    r"(?:stipend|allowance)\s+of\s+(\d[\d,]*)\s*([A-Za-z]{1,3}P)\b",
    r"(?:get|gain|receive|have|given)\s+(?:an?\s+)?(\d[\d,]*)\s*([A-Za-z]{1,3}P)\s+to\s+spend\s+(?:in|on)\s+(?:this|the)\s+(?:section|category|chapter)",
)]


def detect_stipend(notes: str) -> Optional[tuple[float, str]]:
    for rx in _STIPEND_RES:
        m = rx.search(notes)
        if m:
            return float(m.group(1).replace(",", "")), m.group(2).upper()
    return None


# ── rule extraction from descriptions ─────────────────────────────────────────

_REQ_RE = re.compile(r"(?:^|[.!?]\s+)(?:requires?|prerequisites?)\s*:\s*([^.\n]+)", re.I)
_INC_RE = re.compile(r"(?:^|[.!?]\s+)(?:incompatible with|cannot be taken with|mutually exclusive with)\s*:?\s*([^.\n]+)", re.I)
_QTY_RE = re.compile(r"(?:may\s+be\s+taken|can\s+be\s+(?:taken|purchased)|purchase(?:d)?)(?:\s+up\s+to)?\s+(\d+)\s+times?|(?:up\s+to)\s+(\d+)\s+times?", re.I)


def _split_names(s: str) -> list[str]:
    return [n for n in (collapse_ws(x).strip(".") for x in re.split(r"\s*(?:,|;|\band\b|\bor\b)\s*", s)) if n]


def _extract_rules(e: Entry) -> None:
    d = e.description
    if not e.requirements and (m := _REQ_RE.search(d)):
        e.requirements = _split_names(m.group(1))
    if not e.incompatibilities and (m := _INC_RE.search(d)):
        e.incompatibilities = _split_names(m.group(1))
    if e.max_quantity is None and (m := _QTY_RE.search(d)):
        e.max_quantity = int(m.group(1) or m.group(2))


# ── name resolution ───────────────────────────────────────────────────────────

def _match(name: str, pool: list[ParsedOption]) -> list[ParsedOption]:
    n = norm_name(name)
    if not n or not pool:
        return []
    exact = [o for o in pool if norm_name(o.title) == n]
    if exact:
        return exact
    pref = [o for o in pool if norm_name(o.title).startswith(n + " ") or n.startswith(norm_name(o.title) + " ")]
    if len(pref) == 1:
        return pref
    titles = [norm_name(o.title) for o in pool]
    close = difflib.get_close_matches(n, titles, n=1, cutoff=0.82)
    return [o for o in pool if norm_name(o.title) == close[0]][:1] if close else []


def _match_group(name: str, sections: dict[str, list[ParsedOption]], pool: list[ParsedOption]) -> list[ParsedOption]:
    """'All Divisions' -> every option of the section called Division(s)."""
    m = re.match(r"^all\s+(\w+?)s?$", norm_name(name))
    if m:
        for title, opts in sections.items():
            if norm_name(title).startswith(m.group(1)):
                return opts
    return _match(name, pool)


# ── main entry point ──────────────────────────────────────────────────────────

def assemble(
    entries: list[Entry],
    notes: dict[str, list[str]],
    section_order: list[str],
    *,
    doc_id: str,
    doc_name: str,
    doc_type: str,
    parser_used: str,
    structurer_used: str,
    full_text: str,
    page_count: int,
    warnings: Optional[list[str]] = None,
    budget_hint: Optional[tuple[float, str]] = None,
) -> ParsedDocument:
    warnings = list(warnings or [])
    if budget_hint:
        currencies = [CurrencyDef(name=budget_hint[1], starting_budget=budget_hint[0])]
    else:
        currencies = detect_budget(full_text, warnings)
    main_cur = currencies[0].name

    # sections in order of appearance (including ones that only have notes)
    for e in entries:
        if e.section not in section_order:
            section_order.append(e.section)
    sections: dict[str, ParsedSection] = {}
    used_ids: set[str] = set()
    for title in section_order:
        base = slugify(title) or "section"
        sid, k = base, 2
        while sid in used_ids:
            sid, k = f"{base}-{k}", k + 1
        used_ids.add(sid)
        sections[title] = ParsedSection(
            id=sid, title=title, type=classify_section_title(title),
            section_notes="\n\n".join(notes.get(title, [])),
        )

    # notes-type sections never hold options: fold any stray entries into the notes
    live: list[Entry] = []
    for e in entries:
        if sections[e.section].type == "notes":
            extra = f"{e.title}: {e.description}".strip(": ")
            sections[e.section].section_notes = (sections[e.section].section_notes + "\n\n" + extra).strip()
        else:
            live.append(e)

    # ── build options ─────────────────────────────────────────────────────────
    option_ids: set[str] = set()
    built: list[tuple[Entry, ParsedOption]] = []
    negatives: list[str] = []
    for e in live:
        _extract_rules(e)
        stype = sections[e.section].type
        tier = parse_tier(e.subsection) if e.subsection else None
        cost, is_free = 0.0, False
        if e.cost is not None:
            cost = e.cost
            is_free = e.is_free or (cost == 0 and stype != "drawbacks")
        elif tier is not None:
            cost, is_free = (0.0, True) if tier[1] else (tier[0], False)
        else:
            is_free = stype != "drawbacks"
        is_drawback = e.is_drawback if e.is_drawback is not None else (stype == "drawbacks")
        if is_drawback:
            is_free = False
        if e.negative_notation:
            negatives.append(e.title)

        base = ".".join(x for x in (slugify(e.section, 20), slugify(e.subsection, 24) if e.subsection else "", slugify(e.title, 40)) if x)
        oid, k = base, 2
        while oid in option_ids:
            oid, k = f"{base}-{k}", k + 1
        option_ids.add(oid)

        opt = ParsedOption(
            id=oid, title=e.title, description=e.description.strip(), cost=cost,
            currency=(e.currency or (tier[2] if tier and tier[2] else None) or main_cur),
            is_free=is_free, is_drawback=is_drawback,
            quantity=QuantityRule(min=1, max=e.max_quantity) if e.max_quantity else None,
            subsection=e.subsection, annotation=e.annotation, cost_note=e.cost_note, tags=e.tags,
            raw_text=f"{e.title}\n{e.description}".strip(),
        )
        sections[e.section].options.append(opt)
        built.append((e, opt))

    # ── resolve names to option IDs ───────────────────────────────────────────
    all_opts = [o for _, o in built]
    origin_secs = {t: s.options for t, s in sections.items() if s.type == "origins" and s.options}
    origin_pool = [o for opts in origin_secs.values() for o in opts]
    unresolved: dict[str, set[str]] = {}

    def note_unresolved(kind: str, e: Entry, name: str) -> None:
        unresolved.setdefault(kind, set()).add(f"{e.title} → {name}")

    for e, opt in built:
        sec_notes = sections[e.section].section_notes
        if (not e.free_for and re.search(r"\bfor free\b", sec_notes, re.I) and e.subsection
                and any(norm_name(o.title) == norm_name(e.subsection) for o in origin_pool)):
            e.free_for = [e.subsection]          # "you get the perks from your chosen Division for free"

        for names, pct in ((e.free_for, 1.0), (e.discount_for, 0.5)):
            for name in names:
                hits = _match_group(name, origin_secs, origin_pool)
                if hits:
                    opt.discounts.append(DiscountRule(condition=name, pct_off=pct, applies_to=[h.id for h in hits]))
                else:
                    note_unresolved("discount", e, name)
        for name in e.restricted_to:
            hits = _match_group(name, origin_secs, origin_pool)
            if hits:
                opt.restricted_to += [h.id for h in hits if h.id not in opt.restricted_to]
            else:
                note_unresolved("restriction", e, name)
        for names, target in ((e.requirements, opt.requirements), (e.incompatibilities, opt.incompatibilities)):
            for name in names:
                hits = [h for h in _match(name, all_opts) if h.id != opt.id]
                if hits:
                    target.append(hits[0].id)
                else:
                    note_unresolved("requirement/incompatibility", e, name)

    for kind, items in unresolved.items():
        sample = "; ".join(sorted(items)[:5]) + (" …" if len(items) > 5 else "")
        warnings.append(f"{len(items)} {kind} reference(s) could not be matched to an option and are not enforced: {sample}")
    if negatives:
        warnings.append(
            f"{len(negatives)} cost(s) are written as negatives, e.g. '(-100)'; they were read as purchases costing that many "
            f"points: {', '.join(negatives[:4])}{' …' if len(negatives) > 4 else ''}"
        )
    for s in sections.values():
        if s.type == "notes":
            continue
        found = detect_stipend(s.section_notes)
        if found:
            s.stipend = found[0]
            s.stipend_currency = "" if found[1] == main_cur else found[1]
        elif re.search(r"\bstipend\b", s.section_notes, re.I):
            warnings.append(
                f"Section '{s.title}' mentions a stipend but its amount could not be read. "
                f"Set it from the document details if you want it tracked."
            )
    if not all_opts:
        warnings.append("No options were extracted. The document may be scanned or use an unusual layout; try structurer=llm.")

    have = {c.name for c in currencies}
    for o in all_opts:
        if o.currency not in have:
            currencies.append(CurrencyDef(name=o.currency, starting_budget=0.0))
            have.add(o.currency)

    return ParsedDocument(
        id=doc_id, name=doc_name, doc_type=doc_type, parser_used=parser_used,
        structurer_used=structurer_used, currencies=currencies,
        sections=list(sections.values()), raw_page_count=page_count, parse_warnings=warnings,
    )
