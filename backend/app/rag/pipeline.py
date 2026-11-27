"""
Retrieval pipeline with four selectable modes, so they can be compared on the same question.

  keyword  BM25 over option titles and descriptions
  vector   embedding similarity (needs embeddings built with the same provider)
  hybrid   keyword + vector merged with reciprocal rank fusion
  graph    hybrid seeds, plus what the knowledge graph adds:
             - options named in the question are linked to their graph nodes
             - section / superlative questions are answered from the structure ("all origins", "cheapest perks")
             - prerequisites, unlocks, conflicts and origin ties of the best hits are pulled in
             - rule sentences ("X requires Y", "X is free for Z") accompany the options as RELATIONS
             - an in-progress build adds what is missing, conflicting or newly available

Everything is per document: each document has its own vector collection, BM25 index and graph, and results carry
the document id. A mode that cannot run (no embeddings, wrong provider) degrades to the next best and says so in
`notes` instead of failing.
"""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Callable, Optional

from app.kg.builder import GraphBuilder
from app.kg.facts import build_state_facts, option_facts, section_facts
from app.kg.graph import KnowledgeGraph
from app.kg.schema import EdgeType, NodeKind
from app.parsers.schema import ParsedDocument, ParsedOption, ParsedSection
from app.rag.chunker import option_text
from app.rag.fusion import reciprocal_rank_fusion
from app.rag.intent import IntentParser, QueryIntent
from app.rag.keyword import Bm25Index
from app.rag.retriever import RetrievedChunk

logger = logging.getLogger(__name__)

MAX_FACTS = 40
EXPANSION_DECAY = 0.6


class RetrievalMode(str, Enum):
    KEYWORD = "keyword"
    VECTOR = "vector"
    HYBRID = "hybrid"
    GRAPH = "graph"


@dataclass
class RetrievalResult:
    requested_mode: str
    mode: str                                  # the mode that actually ran (may differ if vector search was unavailable)
    chunks: list[RetrievedChunk]
    facts: list[str] = field(default_factory=list)
    intent: dict = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)
    timings_ms: dict[str, float] = field(default_factory=dict)

    def option_ids(self) -> list[str]:
        return [c.option_id for c in self.chunks]


class VectorBackend:
    """Embeds queries and searches a document's vector collection; knows when that is not possible."""

    def __init__(self, llm_plugin: str, llm=None, store_factory: Optional[Callable] = None):
        self.llm_plugin = llm_plugin
        self._llm = llm
        self._store_factory = store_factory
        self._qcache: dict[str, list[float]] = {}
        self._broken: Optional[str] = None
        self._checked: dict[str, Optional[str]] = {}

    def _store(self, doc_id: str):
        if self._store_factory:
            return self._store_factory(doc_id)
        from app.rag.vector_store import VectorStore
        return VectorStore(doc_id)

    def _get_llm(self):
        if self._llm is None:
            from app.llm.base import get_llm
            self._llm = get_llm(self.llm_plugin)
        return self._llm

    @property
    def last_error(self) -> Optional[str]:
        """Why vector search stopped working during this pipeline's lifetime, if it did."""
        return self._broken

    def check(self, doc_id: str) -> Optional[str]:
        """None when vector search can run for this document, otherwise the reason it cannot (cached per document)."""
        if self._broken:
            return self._broken
        if doc_id not in self._checked:
            self._checked[doc_id] = self._check(doc_id)
        return self._checked[doc_id]

    def _check(self, doc_id: str) -> Optional[str]:
        try:
            if not self._get_llm().supports_embeddings():
                return f"'{self.llm_plugin}' has no embeddings"
            store = self._store(doc_id)
            built_with = store.embedded_with()
            if built_with and built_with != self.llm_plugin:
                return f"this document's embeddings were built with '{built_with}', not '{self.llm_plugin}'"
            if getattr(store, "try_count", store.count)() == 0:
                return "no embeddings yet for this document (they are built after parsing; re-parse to rebuild)"
        except Exception as exc:                                   # noqa: BLE001 - degrade, never fail the question
            return f"vector store unavailable: {exc}"
        return None

    def search(self, query: str, doc_id: str, k: int) -> list[tuple[str, float]]:
        try:
            if query not in self._qcache:
                self._qcache[query] = self._get_llm().embed([query])[0]
            hits = self._store(doc_id).query(self._qcache[query], top_k=k)
        except Exception as exc:                                   # noqa: BLE001
            self._broken = f"embedding/search failed: {exc}"
            return []
        out = []
        for h in hits:
            meta = h.get("metadata", {})
            if meta.get("doc_id", doc_id) != doc_id:                # isolation guard
                continue
            out.append((meta.get("option_id", ""), 1.0 / (1.0 + h.get("distance", 0.0))))
        return [(i, s) for i, s in out if i]


@dataclass
class _DocContext:
    doc: ParsedDocument
    graph: KnowledgeGraph
    bm25: Bm25Index
    parser: IntentParser
    where: dict[str, tuple[ParsedSection, ParsedOption]]


class RagPipeline:
    """Retrieval over one or more parsed documents. Cheap to construct; caches per-document indexes for its lifetime."""

    def __init__(self, docs: dict[str, ParsedDocument], llm_plugin: str = "ollama", vectors: Optional[VectorBackend] = None):
        self._docs = docs
        self.vectors = vectors or VectorBackend(llm_plugin)
        self._ctx: dict[str, _DocContext] = {}

    # ── public ────────────────────────────────────────────────────────────────

    def retrieve(self, query: str, doc_ids: list[str], mode: str | RetrievalMode = RetrievalMode.GRAPH, top_k: int = 10,
                 selected_option_ids: Optional[set[str]] = None) -> RetrievalResult:
        requested = RetrievalMode(mode)
        t0 = time.perf_counter()
        notes: list[str] = []
        docs = [d for d in doc_ids if d in self._docs]
        for missing in set(doc_ids) - set(docs):
            notes.append(f"Document {missing} is not available (not parsed?) and was skipped.")
        per_doc_k = max(top_k // max(len(docs), 1), 3)

        chunks: list[RetrievedChunk] = []
        facts: list[str] = []
        intent_out: dict = {}
        effective = requested
        for doc_id in docs:
            ctx = self._context(doc_id)
            if requested == RetrievalMode.GRAPH:
                got, f, intent = self._graph(ctx, query, per_doc_k, selected_option_ids or set(), notes)
                chunks += got
                facts += ([f"[{ctx.doc.name}]"] if len(docs) > 1 and f else []) + f
                intent_out = intent.to_dict() if len(docs) == 1 else {**intent_out, ctx.doc.id: intent.to_dict()}
            else:
                ranked, used = self._seeds(ctx, query, per_doc_k, requested, notes)
                if used != requested:
                    effective = used
                chunks += [self._chunk(ctx, i, s, used.value, "") for i, s in ranked]
        chunks.sort(key=lambda c: -c.score)
        limit = top_k + (min(6, top_k) if requested == RetrievalMode.GRAPH else 0)
        chunks = chunks[:limit]
        return RetrievalResult(
            requested_mode=requested.value, mode=effective.value, chunks=chunks, facts=facts[:MAX_FACTS],
            intent=intent_out, notes=notes, timings_ms={"total": round((time.perf_counter() - t0) * 1000, 1)},
        )

    def graph_for(self, doc_id: str) -> KnowledgeGraph:
        return self._context(doc_id).graph

    # ── internals ─────────────────────────────────────────────────────────────

    def _context(self, doc_id: str) -> _DocContext:
        if doc_id not in self._ctx:
            doc = self._docs[doc_id]
            graph = GraphBuilder().build(doc)
            self._ctx[doc_id] = _DocContext(
                doc=doc, graph=graph, bm25=Bm25Index(doc), parser=IntentParser(graph),
                where={o.id: (s, o) for s in doc.sections for o in s.options},
            )
        return self._ctx[doc_id]

    def _chunk(self, ctx: _DocContext, option_id: str, score: float, source: str, reason: str) -> RetrievedChunk:
        section, opt = ctx.where[option_id]
        return RetrievedChunk(
            option_id=opt.id, option_title=opt.title, section_title=section.title, section_type=section.type,
            text=option_text(ctx.doc.name, section, opt), score=score, source=source, doc_id=ctx.doc.id, reason=reason,
        )

    def _seeds(self, ctx: _DocContext, query: str, k: int, mode: RetrievalMode, notes: list[str]
               ) -> tuple[list[tuple[str, float]], RetrievalMode]:
        """Ranked (option_id, score) for keyword / vector / hybrid, falling back (with a note) when vectors are unavailable."""
        if mode == RetrievalMode.KEYWORD:
            return ctx.bm25.search(query, k), RetrievalMode.KEYWORD
        problem = self.vectors.check(ctx.doc.id)
        vec = [] if problem else self.vectors.search(query, ctx.doc.id, k * 2)
        if problem or (not vec and self.vectors.last_error):
            notes.append(f"Vector search unavailable ({problem or self.vectors.last_error}); used keyword search.")
            return ctx.bm25.search(query, k), RetrievalMode.KEYWORD
        if mode == RetrievalMode.VECTOR:
            return vec[:k], RetrievalMode.VECTOR
        kw = ctx.bm25.search(query, k * 2)
        fused = reciprocal_rank_fusion([[i for i, _ in kw], [i for i, _ in vec]])
        top = sorted(fused.items(), key=lambda x: -x[1])[:k]
        best = top[0][1] if top else 1.0
        return [(i, s / best) for i, s in top], RetrievalMode.HYBRID

    # ── graph mode ────────────────────────────────────────────────────────────

    def _graph(self, ctx: _DocContext, query: str, k: int, selected: set[str], notes: list[str]
               ) -> tuple[list[RetrievedChunk], list[str], QueryIntent]:
        g = ctx.graph
        intent = ctx.parser.parse(query)
        picked: dict[str, tuple[float, str, str]] = {}        # option_id -> (score, source, reason)

        def put(oid: str, score: float, source: str, reason: str) -> None:
            if oid in ctx.where and (oid not in picked or picked[oid][0] < score):
                picked[oid] = (score, source, reason)

        for n, oid in enumerate(intent.named):                 # 1. options the question names
            put(oid, 1.0 - 0.01 * n, "graph", "named in the question")

        for oid, score, reason in self._structured(ctx, intent):   # 2. answers read from the structure
            put(oid, score, "graph", reason)

        seeds, used = self._seeds(ctx, query, k, RetrievalMode.HYBRID, notes)   # 3. similarity seeds
        for oid, s in seeds:
            put(oid, 0.85 * s, used.value, "similar to the question")

        anchors = list(intent.named) + [oid for oid, _ in seeds[:3] if oid not in intent.named]
        wide = intent.kind in ("requirements", "synergy")
        for oid in anchors:                                    # 4. neighbours of the best hits
            parent = picked.get(oid, (0.5,))[0]
            for nid, why in self._expand(g, oid, wide):
                put(nid, parent * EXPANSION_DECAY, "graph", why)

        ordered = sorted(picked.items(), key=lambda kv: (-kv[1][0], kv[0]))
        limit = k + min(6, k)
        chunks = [self._chunk(ctx, oid, sc, src, why) for oid, (sc, src, why) in ordered[:limit]]

        facts: list[str] = []
        sections: set[str] = set()
        for c in chunks[:14]:
            facts += option_facts(g, c.option_id)
            n = g.node(c.option_id)
            if n:
                sections.add(f"section:{n.section_id}")
        facts += section_facts(g, sections)
        mine = {s for s in selected if g.node(s)}
        facts += build_state_facts(g, mine)
        return chunks, facts[:MAX_FACTS], intent

    def _structured(self, ctx: _DocContext, intent: QueryIntent) -> list[tuple[str, float, str]]:
        """Options chosen by what the question is about rather than by similarity."""
        g = ctx.graph
        types = intent.section_types
        if intent.kind == "list" and types:
            out = []
            for t in types:
                opts = [o for o in g.options() if o.section_type == t][:12]
                out += [(o.id, 0.9 - 0.005 * n, f"all {opts[0].section_title}" if opts else "") for n, o in enumerate(opts)]
            return out
        if intent.superlative:
            pool = [o for o in g.options() if (o.section_type in types if types else o.section_type not in ("origins", "drawbacks"))
                    and not o.is_free and o.cost > 0]
            pool.sort(key=lambda o: (o.cost if intent.superlative == "cheapest" else -o.cost, o.label))
            word = intent.superlative
            return [(o.id, 0.92 - 0.01 * n, f"{word} in {o.section_title}") for n, o in enumerate(pool[:6])]
        return []

    @staticmethod
    def _expand(g: KnowledgeGraph, oid: str, wide: bool) -> list[tuple[str, str]]:
        node = g.node(oid)
        if node is None or node.kind != NodeKind.OPTION:
            return []
        n = (lambda base: base + 2) if wide else (lambda base: base)
        title = node.label
        out: list[tuple[str, str]] = []
        out += [(i, f"prerequisite of {title}") for i, _ in g.requirement_closure(oid, 2)[:n(4)]]
        out += [(i, f"unlocked by {title}") for i in g.unlocks(oid)[:n(4)]]
        out += [(i, f"cannot be combined with {title}") for i in g.incompatible_with(oid)[:n(3)]]
        ties = [e.target for e in g.out_edges(oid, [EdgeType.RESTRICTED_TO, EdgeType.FREE_FOR, EdgeType.DISCOUNTED_FOR])]
        out += [(i, f"origin tied to {title}") for i in ties[:n(3)]]
        if node.section_type == "origins":
            affected = [e.source for e in g.in_edges(oid, [EdgeType.FREE_FOR, EdgeType.DISCOUNTED_FOR, EdgeType.RESTRICTED_TO])]
            out += [(i, f"affected by choosing {title}") for i in affected[:n(4)]]
        out += [(i, f"mentioned by {title}") for i in g.neighbors(oid, [EdgeType.MENTIONS], "out")[:n(2)]]
        return out
