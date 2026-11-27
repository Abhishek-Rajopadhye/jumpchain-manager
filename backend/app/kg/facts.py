"""
Turn graph structure into short, factual sentences for the LLM prompt.

Small models are bad at inferring relations from prose but good at reading explicit statements, so each retrieved
option is accompanied by lines such as "Command Voice requires Quick Study." that come straight from the rules the
parser extracted, never from a model.
"""
from __future__ import annotations

from typing import Iterable

from app.kg.graph import KnowledgeGraph
from app.kg.schema import EdgeType, NodeKind


def _names(g: KnowledgeGraph, ids: Iterable[str], limit: int = 6) -> str:
    ids = list(ids)
    shown = ", ".join(g.title(i) for i in ids[:limit])
    return shown + (f" (+{len(ids) - limit} more)" if len(ids) > limit else "")


def _price(node) -> str:
    if node.is_drawback:
        return f"gives +{node.cost:g} {node.currency}"
    if node.is_free:
        return "is free"
    return f"costs {node.cost:g} {node.currency}"


def option_facts(g: KnowledgeGraph, option_id: str) -> list[str]:
    """One line of facts per relation type that applies to the option; empty when it has no relations."""
    node = g.node(option_id)
    if node is None or node.kind != NodeKind.OPTION:
        return []
    t = node.label
    lines: list[str] = []
    reqs = g.requirements(option_id)
    if reqs:
        lines.append(f"{t} requires {_names(g, reqs)}.")
    deps = g.unlocks(option_id)
    if deps:
        lines.append(f"{t} is a prerequisite of {_names(g, deps)}.")
    inc = g.incompatible_with(option_id)
    if inc:
        lines.append(f"{t} cannot be combined with {_names(g, inc)}.")
    only = [e.target for e in g.out_edges(option_id, [EdgeType.RESTRICTED_TO])]
    if only:
        lines.append(f"{t} is only available to {_names(g, only)}.")
    free = [e.target for e in g.out_edges(option_id, [EdgeType.FREE_FOR])]
    if free:
        lines.append(f"{t} is free for {_names(g, free)}.")
    disc = g.out_edges(option_id, [EdgeType.DISCOUNTED_FOR])
    if disc:
        pct = f"{round(disc[0].pct_off * 100):g}% off" if disc[0].pct_off else "cheaper"
        lines.append(f"{t} is {pct} for {_names(g, [e.target for e in disc])}.")
    given = g.in_edges(option_id, [EdgeType.FREE_FOR, EdgeType.DISCOUNTED_FOR, EdgeType.RESTRICTED_TO])
    if given and node.section_type == "origins":
        free_for_me = [e.source for e in given if e.type == EdgeType.FREE_FOR]
        if free_for_me:
            lines.append(f"Choosing {t} makes {_names(g, free_for_me)} free.")
        disc_for_me = [e.source for e in given if e.type == EdgeType.DISCOUNTED_FOR]
        if disc_for_me:
            lines.append(f"Choosing {t} discounts {_names(g, disc_for_me)}.")
        only_me = [e.source for e in given if e.type == EdgeType.RESTRICTED_TO]
        if only_me:
            lines.append(f"Choosing {t} is required for {_names(g, only_me)}.")
    mentions = g.neighbors(option_id, [EdgeType.MENTIONS], "out")
    if mentions:
        lines.append(f"{t}'s description refers to {_names(g, mentions, 4)}.")
    return lines


def option_summary(g: KnowledgeGraph, option_id: str) -> str:
    """'Name (Section, price)' used when listing candidates."""
    n = g.node(option_id)
    return f"{n.label} ({n.section_title}, {_price(n)})" if n else option_id


def section_facts(g: KnowledgeGraph, section_ids: set[str]) -> list[str]:
    """Stipend lines for the sections that appear in the retrieved context."""
    out = []
    for sid in sorted(section_ids):
        n = g.node(sid)
        if n and n.kind == NodeKind.SECTION and n.stipend > 0:
            out.append(f"The {n.label} section has a {n.stipend:g} {n.currency} stipend that can only be spent on its options.")
    return out


def build_state_facts(g: KnowledgeGraph, selected: set[str]) -> list[str]:
    """Facts about a build in progress: what is missing, what conflicts and what has just become available."""
    if not selected:
        return []
    out = [f"Already selected: {_names(g, sorted(selected), 12)}."]
    for opt, missing in g.missing_prerequisites(selected).items():
        out.append(f"{g.title(opt)} is selected but its prerequisite {_names(g, missing)} is not.")
    for a, b in g.conflicts(selected):
        out.append(f"{g.title(a)} and {g.title(b)} are both selected but cannot be combined.")
    unlock = g.unlockable(selected)
    if unlock:
        out.append(f"Now available because their prerequisites are selected: {_names(g, unlock, 8)}.")
    return out
