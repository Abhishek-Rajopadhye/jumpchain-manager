"""
GraphBuilder: ParsedDocument -> KnowledgeGraph.

No model is involved. The structuring step has already turned the document's rules into option ids (requirements,
incompatibilities, discounts, restrictions); the builder only has to lay them out as edges and add one soft edge
type (MENTIONS) found by looking for option names inside other options' descriptions.

Every node and edge belongs to exactly one document, so graphs never mix documents.
"""
from __future__ import annotations

import re

from app.kg.graph import KnowledgeGraph
from app.kg.schema import EdgeType, GraphEdge, GraphNode, NodeKind
from app.parsers.schema import ParsedDocument

SECTION_PREFIX = "section:"
MIN_MENTION_TITLE = 5          # shorter names ("Fly", "Gun") match ordinary words and would create noise
MAX_MENTIONS_PER_OPTION = 6
DESCRIPTION_EXCERPT = 400


def section_node_id(section_id: str) -> str:
    return f"{SECTION_PREFIX}{section_id}"


class GraphBuilder:
    """Builds the knowledge graph of one parsed document."""

    def build(self, doc: ParsedDocument) -> KnowledgeGraph:
        g = KnowledgeGraph(doc.id)
        self._add_nodes(g, doc)
        self._add_rule_edges(g, doc)
        self._add_mentions(g, doc)
        return g

    # ── nodes ─────────────────────────────────────────────────────────────────

    @staticmethod
    def _add_nodes(g: KnowledgeGraph, doc: ParsedDocument) -> None:
        main = doc.currencies[0].name if doc.currencies else "CP"
        for sec in doc.sections:
            if not sec.options:
                continue
            g.add_node(GraphNode(
                id=section_node_id(sec.id), kind=NodeKind.SECTION, label=sec.title, section_id=sec.id,
                section_title=sec.title, section_type=sec.type, stipend=sec.stipend,
                currency=sec.stipend_currency or main,
            ))
            for opt in sec.options:
                g.add_node(GraphNode(
                    id=opt.id, kind=NodeKind.OPTION, label=opt.title, section_id=sec.id, section_title=sec.title,
                    section_type=sec.type, subsection=opt.subsection, cost=opt.cost, currency=opt.currency,
                    is_free=opt.is_free, is_drawback=opt.is_drawback,
                    description=(opt.description or "")[:DESCRIPTION_EXCERPT],
                ))

    # ── rule edges ────────────────────────────────────────────────────────────

    @staticmethod
    def _add_rule_edges(g: KnowledgeGraph, doc: ParsedDocument) -> None:
        for sec in doc.sections:
            for opt in sec.options:
                g.add_edge(GraphEdge(source=opt.id, target=section_node_id(sec.id), type=EdgeType.IN_SECTION))
                for r in opt.requirements:
                    g.add_edge(GraphEdge(source=opt.id, target=r, type=EdgeType.REQUIRES, label="requires"))
                for i in opt.incompatibilities:
                    # stored once, treated as undirected: skip if the reverse is already there
                    if not g.has_edge(i, opt.id, EdgeType.INCOMPATIBLE_WITH):
                        g.add_edge(GraphEdge(source=opt.id, target=i, type=EdgeType.INCOMPATIBLE_WITH, label="incompatible with"))
                for o in opt.restricted_to:
                    g.add_edge(GraphEdge(source=opt.id, target=o, type=EdgeType.RESTRICTED_TO, label="only for"))
                for rule in opt.discounts:
                    free = rule.pct_off >= 1 and not rule.flat_off
                    etype = EdgeType.FREE_FOR if free else EdgeType.DISCOUNTED_FOR
                    label = "free for" if free else (f"{round(rule.pct_off * 100):g}% off for" if rule.pct_off else f"{rule.flat_off:g} off for")
                    for target in rule.applies_to:
                        g.add_edge(GraphEdge(source=opt.id, target=target, type=etype, pct_off=rule.pct_off, label=label))

    # ── soft edges from wording ───────────────────────────────────────────────

    @staticmethod
    def _add_mentions(g: KnowledgeGraph, doc: ParsedDocument) -> None:
        """An option whose description names another option (word-bounded, case-insensitive) gets a MENTIONS edge to it."""
        by_title: dict[str, str] = {}
        for sec in doc.sections:
            for opt in sec.options:
                t = opt.title.strip().lower()
                if len(t) >= MIN_MENTION_TITLE and t not in by_title:       # ambiguous duplicate titles: first wins
                    by_title[t] = opt.id
        if not by_title:
            return
        pattern = re.compile(r"\b(" + "|".join(re.escape(t) for t in sorted(by_title, key=len, reverse=True)) + r")\b", re.I)
        for sec in doc.sections:
            for opt in sec.options:
                added = 0
                for m in pattern.finditer(opt.description or ""):
                    target = by_title[m.group(1).lower()]
                    if target != opt.id and g.add_edge(GraphEdge(source=opt.id, target=target, type=EdgeType.MENTIONS,
                                                                origin="text", label="mentions")):
                        added += 1
                        if added >= MAX_MENTIONS_PER_OPTION:
                            break
