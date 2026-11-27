"""
Knowledge-graph API (read-only; the graph is derived from the parsed document on each request).

  GET /api/graph/{doc_id}                       Nodes and edges, filterable, plus data-quality findings
  GET /api/graph/{doc_id}/options/{option_id}   One option's relations, grouped, with the rules as sentences
"""
from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, HTTPException, Query
from fastapi.concurrency import run_in_threadpool

from app.api.deps import or_404
from app.engine.doc_loader import load_doc_for_engine
from app.kg.builder import GraphBuilder
from app.kg.facts import option_facts
from app.kg.graph import KnowledgeGraph
from app.kg.schema import EdgeType, NodeKind

router = APIRouter(prefix="/api/graph", tags=["graph"])


def _build(doc_id: str) -> tuple[KnowledgeGraph, list[str]]:
    doc = load_doc_for_engine(doc_id)
    return GraphBuilder().build(doc), doc.parse_warnings


def _parse_types(raw: Optional[str]) -> Optional[set[EdgeType]]:
    if not raw:
        return None
    try:
        return {EdgeType(t.strip()) for t in raw.split(",") if t.strip()}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=f"Unknown edge type: {exc}. Choose from {[t.value for t in EdgeType]}.")


def _findings(g: KnowledgeGraph, warnings: list[str]) -> dict:
    connected = {e.source for e in g.edges if e.type != EdgeType.IN_SECTION} | {e.target for e in g.edges if e.type != EdgeType.IN_SECTION}
    hubs = sorted(g.options(), key=lambda n: (-g.degree(n.id), n.label))[:8]
    return {
        "requirement_cycles": [[{"id": i, "title": g.title(i)} for i in c] for c in g.requirement_cycles()],
        "isolated": [{"id": o.id, "title": o.label} for o in g.options() if o.id not in connected][:40],
        "hubs": [{"id": n.id, "title": n.label, "degree": g.degree(n.id), "section": n.section_title} for n in hubs if g.degree(n.id) > 0],
        "unresolved_rules": [w for w in warnings if "could not be matched" in w or "appear nowhere in the document" in w],
    }


@router.get("/{doc_id}")
async def get_graph(
    doc_id: str,
    sections: Optional[str] = Query(None, description="comma list of section types to keep (perks,items,...)"),
    edge_types: Optional[str] = Query(None, description="comma list of edge types to keep"),
    focus: Optional[str] = Query(None, description="option id to centre on"),
    depth: int = Query(1, ge=0, le=4),
    include_sections: bool = False,
    max_nodes: int = Query(500, ge=10, le=2000),
):
    g, warnings = await run_in_threadpool(_build, doc_id)
    etypes = _parse_types(edge_types)
    if etypes is not None and not include_sections:
        etypes.discard(EdgeType.IN_SECTION)
    if etypes is None and not include_sections:
        etypes = {t for t in EdgeType if t != EdgeType.IN_SECTION}

    keep_types = {s.strip() for s in sections.split(",") if s.strip()} if sections else None
    ids = {n.id for n in g.nodes
           if (include_sections or n.kind == NodeKind.OPTION) and (keep_types is None or n.section_type in keep_types)}
    if focus:
        if g.node(focus) is None:
            raise HTTPException(status_code=404, detail=f"Option '{focus}' not found in this document.")
        ids &= g.neighborhood(focus, depth, etypes, include_sections) | {focus}
    view = g.view(ids, etypes, max_nodes, focus)
    return {**view.model_dump(mode="json"), "findings": _findings(g, warnings)}


@router.get("/{doc_id}/options/{option_id}")
async def get_option_relations(doc_id: str, option_id: str):
    g, _ = await run_in_threadpool(_build, doc_id)
    node = or_404(g.node(option_id) if (g.node(option_id) and g.node(option_id).kind == NodeKind.OPTION) else None, "Option")

    def refs(ids: list[str]) -> list[dict]:
        return [{"id": i, "title": g.title(i), "section": (g.node(i).section_title if g.node(i) else "")} for i in ids]

    def targets(t: EdgeType) -> list[str]:
        return [e.target for e in g.out_edges(option_id, [t])]

    def sources(*types: EdgeType) -> list[str]:
        return [e.source for e in g.in_edges(option_id, types)]

    return {
        "node": node.model_dump(mode="json"),
        "relations": {
            "requires": refs(g.requirements(option_id)),
            "required_by": refs(g.unlocks(option_id)),
            "incompatible_with": refs(g.incompatible_with(option_id)),
            "restricted_to": refs(targets(EdgeType.RESTRICTED_TO)),
            "free_for": refs(targets(EdgeType.FREE_FOR)),
            "discounted_for": refs(targets(EdgeType.DISCOUNTED_FOR)),
            "affects": refs(sources(EdgeType.FREE_FOR, EdgeType.DISCOUNTED_FOR, EdgeType.RESTRICTED_TO)),
            "mentions": refs(g.neighbors(option_id, [EdgeType.MENTIONS], "out")),
            "mentioned_by": refs(g.neighbors(option_id, [EdgeType.MENTIONS], "in")),
        },
        "requirement_chain": [{"id": i, "title": g.title(i), "depth": d} for i, d in g.requirement_closure(option_id)],
        "facts": option_facts(g, option_id),
    }
