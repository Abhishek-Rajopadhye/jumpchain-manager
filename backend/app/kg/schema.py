"""
Knowledge-graph data model.

The graph of one document is small (hundreds of nodes) and fully derived from its parsed JSON, so the
schema is closed: a handful of node kinds and edge types that the rule engine and the RAG pipeline both use.
Everything here is a plain Pydantic v2 model so it serialises straight into API responses.
"""
from __future__ import annotations

from enum import Enum
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field


class NodeKind(str, Enum):
    OPTION = "option"        # a perk, item, origin, drawback, ...
    SECTION = "section"      # a heading that groups options (carries its stipend, if any)


class EdgeType(str, Enum):
    IN_SECTION = "in_section"                # option -> section
    REQUIRES = "requires"                    # option -> option it needs first
    INCOMPATIBLE_WITH = "incompatible_with"  # option -> option it cannot be combined with (treated as undirected)
    RESTRICTED_TO = "restricted_to"          # option -> origin option (at least one must be chosen)
    FREE_FOR = "free_for"                    # option -> origin option for which it costs nothing
    DISCOUNTED_FOR = "discounted_for"        # option -> origin option for which it is cheaper
    MENTIONS = "mentions"                    # option -> option whose name its description contains (soft link)


#: Edges the rule engine enforces, as opposed to the soft text-derived ones.
RULE_EDGES = frozenset({EdgeType.REQUIRES, EdgeType.INCOMPATIBLE_WITH, EdgeType.RESTRICTED_TO,
                        EdgeType.FREE_FOR, EdgeType.DISCOUNTED_FOR})


class GraphNode(BaseModel):
    model_config = ConfigDict(frozen=False)

    id: str
    kind: NodeKind
    label: str
    section_id: str = ""
    section_title: str = ""
    section_type: str = ""
    subsection: str = ""
    cost: float = 0.0
    currency: str = ""
    is_free: bool = False
    is_drawback: bool = False
    stipend: float = 0.0
    description: str = ""


class GraphEdge(BaseModel):
    source: str
    target: str
    type: EdgeType
    #: "rule" when the parsed document states it, "text" when inferred from wording.
    origin: Literal["rule", "text"] = "rule"
    #: Fraction off for DISCOUNTED_FOR / FREE_FOR (1.0 = free); 0 otherwise.
    pct_off: float = 0.0
    label: str = ""


class GraphStats(BaseModel):
    options: int = 0
    sections: int = 0
    edges: int = 0
    edges_by_type: dict[str, int] = Field(default_factory=dict)
    isolated_options: int = 0
    requirement_cycles: int = 0
    max_requirement_depth: int = 0


class GraphView(BaseModel):
    """A (possibly filtered) slice of a graph, as sent to the frontend."""
    doc_id: str
    nodes: list[GraphNode]
    edges: list[GraphEdge]
    stats: GraphStats
    truncated: bool = False
    total_nodes: int = 0
    focus: Optional[str] = None
