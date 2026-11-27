"""
In-memory knowledge graph for one parsed document.

`GraphStore` is the interface the retrieval pipeline depends on, so a different backend (Neo4j, edge tables in
PostgreSQL) can replace `KnowledgeGraph` without touching the pipeline. `KnowledgeGraph` is the default and is
enough for documents with hundreds of options.
"""
from __future__ import annotations

import abc
from collections import defaultdict, deque
from typing import Iterable, Optional

from app.kg.schema import EdgeType, GraphEdge, GraphNode, GraphStats, GraphView, NodeKind


class GraphStore(abc.ABC):
    """The read operations retrieval needs. Node ids are option ids (or ``section:<id>`` for sections)."""

    doc_id: str

    @abc.abstractmethod
    def node(self, node_id: str) -> Optional[GraphNode]:
        """Return the node, or None."""

    @abc.abstractmethod
    def out_edges(self, node_id: str, types: Optional[Iterable[EdgeType]] = None) -> list[GraphEdge]:
        """Edges leaving `node_id`, optionally limited to `types`."""

    @abc.abstractmethod
    def in_edges(self, node_id: str, types: Optional[Iterable[EdgeType]] = None) -> list[GraphEdge]:
        """Edges arriving at `node_id`, optionally limited to `types`."""

    @abc.abstractmethod
    def options(self) -> list[GraphNode]:
        """All option nodes, in document order."""


class KnowledgeGraph(GraphStore):
    """Directed multigraph with typed edges, adjacency indexes and the traversals the app needs."""

    def __init__(self, doc_id: str):
        self.doc_id = doc_id
        self._nodes: dict[str, GraphNode] = {}
        self._edges: list[GraphEdge] = []
        self._out: dict[str, list[GraphEdge]] = defaultdict(list)
        self._in: dict[str, list[GraphEdge]] = defaultdict(list)
        self._seen: set[tuple[str, str, EdgeType]] = set()

    # ── building ──────────────────────────────────────────────────────────────

    def add_node(self, node: GraphNode) -> None:
        self._nodes[node.id] = node

    def add_edge(self, edge: GraphEdge) -> bool:
        """Add an edge unless an identical (source, target, type) exists or an endpoint is unknown. Returns True if added."""
        key = (edge.source, edge.target, edge.type)
        if key in self._seen or edge.source not in self._nodes or edge.target not in self._nodes or edge.source == edge.target:
            return False
        self._seen.add(key)
        self._edges.append(edge)
        self._out[edge.source].append(edge)
        self._in[edge.target].append(edge)
        return True

    def has_edge(self, source: str, target: str, type: EdgeType) -> bool:
        return (source, target, type) in self._seen

    # ── GraphStore ────────────────────────────────────────────────────────────

    def node(self, node_id: str) -> Optional[GraphNode]:
        return self._nodes.get(node_id)

    def out_edges(self, node_id: str, types: Optional[Iterable[EdgeType]] = None) -> list[GraphEdge]:
        allowed = set(types) if types is not None else None
        return [e for e in self._out.get(node_id, []) if allowed is None or e.type in allowed]

    def in_edges(self, node_id: str, types: Optional[Iterable[EdgeType]] = None) -> list[GraphEdge]:
        allowed = set(types) if types is not None else None
        return [e for e in self._in.get(node_id, []) if allowed is None or e.type in allowed]

    def options(self) -> list[GraphNode]:
        return [n for n in self._nodes.values() if n.kind == NodeKind.OPTION]

    # ── lookups ───────────────────────────────────────────────────────────────

    @property
    def nodes(self) -> list[GraphNode]:
        return list(self._nodes.values())

    @property
    def edges(self) -> list[GraphEdge]:
        return list(self._edges)

    def title(self, node_id: str) -> str:
        n = self._nodes.get(node_id)
        return n.label if n else node_id

    def neighbors(self, node_id: str, types: Optional[Iterable[EdgeType]] = None, direction: str = "both") -> list[str]:
        """Ids adjacent to `node_id` ("out", "in" or "both"); incompatibility counts in both directions."""
        out: list[str] = []
        if direction in ("out", "both"):
            out += [e.target for e in self.out_edges(node_id, types)]
        if direction in ("in", "both"):
            out += [e.source for e in self.in_edges(node_id, types)]
        seen: set[str] = set()
        return [x for x in out if not (x in seen or seen.add(x))]

    def incompatible_with(self, node_id: str) -> list[str]:
        return self.neighbors(node_id, [EdgeType.INCOMPATIBLE_WITH], "both")

    def requirements(self, node_id: str) -> list[str]:
        return self.neighbors(node_id, [EdgeType.REQUIRES], "out")

    def unlocks(self, node_id: str) -> list[str]:
        """Options that list `node_id` as a prerequisite."""
        return self.neighbors(node_id, [EdgeType.REQUIRES], "in")

    # ── traversals ────────────────────────────────────────────────────────────

    def requirement_closure(self, node_id: str, max_depth: int = 10) -> list[tuple[str, int]]:
        """Everything `node_id` needs, directly or through other prerequisites, as (id, depth), nearest first."""
        seen = {node_id}
        order: list[tuple[str, int]] = []
        queue: deque[tuple[str, int]] = deque([(node_id, 0)])
        while queue:
            cur, depth = queue.popleft()
            if depth >= max_depth:
                continue
            for nxt in self.requirements(cur):
                if nxt not in seen:
                    seen.add(nxt)
                    order.append((nxt, depth + 1))
                    queue.append((nxt, depth + 1))
        return order

    @staticmethod
    def _relation_types(types: Optional[Iterable[EdgeType]], include_sections: bool) -> Optional[list[EdgeType]]:
        if types is not None:
            return list(types)
        return None if include_sections else [t for t in EdgeType if t != EdgeType.IN_SECTION]

    def neighborhood(self, node_id: str, depth: int = 1, types: Optional[Iterable[EdgeType]] = None,
                     include_sections: bool = False) -> set[str]:
        """
        Node ids within `depth` hops of `node_id` (inclusive), following edges in either direction. Section nodes
        are left out unless `include_sections`: every option in a section is "two hops apart" through its heading,
        which says nothing about how the options relate.
        """
        types = self._relation_types(types, include_sections)
        seen = {node_id}
        frontier = {node_id}
        for _ in range(max(depth, 0)):
            nxt: set[str] = set()
            for n in frontier:
                nxt.update(self.neighbors(n, types, "both"))
            frontier = nxt - seen
            seen |= frontier
        return seen

    def path(self, a: str, b: str, include_sections: bool = False) -> list[str]:
        """Shortest undirected path between two nodes as a list of ids, or [] when unconnected (section headings are not shortcuts)."""
        if a == b:
            return [a]
        types = self._relation_types(None, include_sections)
        prev: dict[str, str] = {}
        queue: deque[str] = deque([a])
        seen = {a}
        while queue:
            cur = queue.popleft()
            for nxt in self.neighbors(cur, types):
                if nxt in seen:
                    continue
                prev[nxt] = cur
                if nxt == b:
                    out = [b]
                    while out[-1] != a:
                        out.append(prev[out[-1]])
                    return out[::-1]
                seen.add(nxt)
                queue.append(nxt)
        return []

    def requirement_cycles(self) -> list[list[str]]:
        """Strongly connected groups of size > 1 (or self-requiring options) in the REQUIRES graph. These can never be bought."""
        index: dict[str, int] = {}
        low: dict[str, int] = {}
        stack: list[str] = []
        on_stack: set[str] = set()
        counter = [0]
        result: list[list[str]] = []

        def strong(v: str) -> None:                         # iterative Tarjan would be overkill at this size
            index[v] = low[v] = counter[0]
            counter[0] += 1
            stack.append(v)
            on_stack.add(v)
            for w in self.requirements(v):
                if w not in index:
                    strong(w)
                    low[v] = min(low[v], low[w])
                elif w in on_stack:
                    low[v] = min(low[v], index[w])
            if low[v] == index[v]:
                comp = []
                while True:
                    w = stack.pop()
                    on_stack.discard(w)
                    comp.append(w)
                    if w == v:
                        break
                if len(comp) > 1:
                    result.append(comp)

        for n in self.options():
            if n.id not in index:
                strong(n.id)
        return result

    def requirement_depth(self) -> int:
        """Length of the longest prerequisite chain (cycles are ignored)."""
        memo: dict[str, int] = {}

        def depth(n: str, trail: frozenset[str]) -> int:
            if n in memo:
                return memo[n]
            best = 0
            for r in self.requirements(n):
                if r not in trail:
                    best = max(best, 1 + depth(r, trail | {n}))
            memo[n] = best
            return best
        return max((depth(o.id, frozenset()) for o in self.options()), default=0)

    # ── build-state queries (used for critique) ───────────────────────────────

    def missing_prerequisites(self, selected: set[str]) -> dict[str, list[str]]:
        return {s: miss for s in selected if (miss := [r for r in self.requirements(s) if r not in selected])}

    def conflicts(self, selected: set[str]) -> list[tuple[str, str]]:
        out: set[tuple[str, str]] = set()
        for s in selected:
            for o in self.incompatible_with(s):
                if o in selected:
                    out.add(tuple(sorted((s, o))))          # type: ignore[arg-type]
        return sorted(out)

    def unlockable(self, selected: set[str]) -> list[str]:
        """Not-yet-selected options that have prerequisites, all of which are already selected."""
        found = []
        for n in self.options():
            reqs = self.requirements(n.id)
            if n.id not in selected and reqs and all(r in selected for r in reqs):
                found.append(n.id)
        return found

    # ── summaries ─────────────────────────────────────────────────────────────

    def stats(self) -> GraphStats:
        by_type: dict[str, int] = defaultdict(int)
        for e in self._edges:
            by_type[e.type.value] += 1
        connected: set[str] = set()
        for e in self._edges:
            if e.type != EdgeType.IN_SECTION:
                connected.add(e.source)
                connected.add(e.target)
        opts = self.options()
        return GraphStats(
            options=len(opts),
            sections=sum(1 for n in self._nodes.values() if n.kind == NodeKind.SECTION),
            edges=len(self._edges),
            edges_by_type=dict(by_type),
            isolated_options=sum(1 for o in opts if o.id not in connected),
            requirement_cycles=len(self.requirement_cycles()),
            max_requirement_depth=self.requirement_depth(),
        )

    def degree(self, node_id: str, exclude_section_edges: bool = True) -> int:
        types = [t for t in EdgeType if not (exclude_section_edges and t == EdgeType.IN_SECTION)]
        return len(self.out_edges(node_id, types)) + len(self.in_edges(node_id, types))

    def view(self, node_ids: Optional[set[str]] = None, edge_types: Optional[set[EdgeType]] = None,
             max_nodes: int = 600, focus: Optional[str] = None) -> GraphView:
        """A slice of the graph for display: the given nodes (default all), only the given edge types, capped in size."""
        ids = set(self._nodes) if node_ids is None else {i for i in node_ids if i in self._nodes}
        total = len(ids)
        truncated = False
        if total > max_nodes:                                # keep the best-connected nodes
            ranked = sorted(ids, key=lambda i: (-self.degree(i), i))
            ids, truncated = set(ranked[:max_nodes]), True
        edges = [e for e in self._edges if e.source in ids and e.target in ids and (edge_types is None or e.type in edge_types)]
        nodes = [n for n in self._nodes.values() if n.id in ids]
        return GraphView(doc_id=self.doc_id, nodes=nodes, edges=edges, stats=self.stats(),
                         truncated=truncated, total_nodes=total, focus=focus)
