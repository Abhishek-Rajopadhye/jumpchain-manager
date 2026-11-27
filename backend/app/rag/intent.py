"""
Rule-based understanding of a question about a jump document.

No model call: the point is to notice, cheaply and predictably, the things a similarity search is bad at:

  * option names written in the question  ("what do I need for Command Voice?")  -> link them to graph nodes
  * questions about a whole section       ("which origins are available?")        -> return the section, not 8 nearest chunks
  * superlatives                          ("cheapest perk")                       -> sort by cost
  * relation questions                    ("prerequisites", "unlocks", "synergy") -> expand through the graph
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Optional

from app.kg.graph import KnowledgeGraph

SECTION_WORDS: dict[str, str] = {
    "origin": "origins", "background": "origins", "race": "origins", "rank": "origins", "species": "origins",
    "perk": "perks", "power": "perks", "ability": "perks", "abilities": "perks", "skill": "perks",
    "item": "items", "gear": "items", "equipment": "items", "weapon": "items",
    "companion": "companions", "follower": "companions",
    "drawback": "drawbacks", "flaw": "drawbacks", "complication": "drawbacks",
    "scenario": "scenarios", "vehicle": "transport", "ship": "transport", "base": "warehouse", "warehouse": "warehouse",
}
_SECTION_RE = re.compile(r"\b(" + "|".join(sorted(SECTION_WORDS, key=len, reverse=True)) + r")(?:s|es)?\b", re.I)
_CHEAP_RE = re.compile(r"\b(cheap(?:est)?|least expensive|lowest (?:cost|price)|inexpensive|budget[- ]friendly)\b", re.I)
_PRICEY_RE = re.compile(r"\b(most expensive|priciest|expensive|highest (?:cost|price)|costliest)\b", re.I)
_REQ_RE = re.compile(r"\b(requires?|requirements?|prerequisites?|prereqs?|need(?:s|ed)?|unlock(?:s|ed)?|before|depends?|chain|leads? to)\b", re.I)
_SYN_RE = re.compile(r"\b(synerg\w*|combo\w*|pair(?:s|ing)?|work(?:s)? well|combine|together|complement\w*|goes with)\b", re.I)
_LIST_RE = re.compile(r"\b(list|all|available|which|what|options|choices|show)\b", re.I)


@dataclass
class QueryIntent:
    kind: str = "general"                        # general | lookup | list | superlative | requirements | synergy
    section_types: list[str] = field(default_factory=list)
    superlative: Optional[str] = None            # "cheapest" | "priciest"
    named: list[str] = field(default_factory=list)   # option ids named in the question, in order of appearance

    def to_dict(self) -> dict:
        return {"kind": self.kind, "section_types": self.section_types, "superlative": self.superlative, "named": self.named}


class IntentParser:
    """Parses one question against one graph. Option-name matching is compiled once per graph."""

    MIN_NAME = 3

    def __init__(self, graph: KnowledgeGraph):
        self.graph = graph
        titles: dict[str, list[str]] = {}
        for o in graph.options():
            if len(o.label.strip()) >= self.MIN_NAME:
                titles.setdefault(o.label.strip().lower(), []).append(o.id)
        self._by_title = titles
        self._present_types = {o.section_type for o in graph.options()}
        self._name_re = (re.compile(r"(?<!\w)(" + "|".join(re.escape(t) for t in sorted(titles, key=len, reverse=True)) + r")(?!\w)", re.I)
                         if titles else None)

    def parse(self, query: str) -> QueryIntent:
        named = self._named(query)
        types: list[str] = []
        for m in _SECTION_RE.finditer(query):
            t = SECTION_WORDS[m.group(1).lower()]
            if t in self._present_types and t not in types:
                types.append(t)
        sup = "cheapest" if _CHEAP_RE.search(query) else "priciest" if _PRICEY_RE.search(query) else None

        if named and _REQ_RE.search(query):
            kind = "requirements"
        elif named and _SYN_RE.search(query):
            kind = "synergy"
        elif sup:
            kind = "superlative"
        elif types and _LIST_RE.search(query) and not named:
            kind = "list"
        elif named:
            kind = "lookup"
        elif _SYN_RE.search(query):
            kind = "synergy"
        else:
            kind = "general"
        return QueryIntent(kind=kind, section_types=types, superlative=sup, named=named)

    def _named(self, query: str) -> list[str]:
        if not self._name_re:
            return []
        found: list[str] = []
        for m in self._name_re.finditer(query):                 # leftmost-longest: "Command and Control" beats "Command"
            for oid in self._by_title.get(m.group(1).lower(), []):
                if oid not in found:
                    found.append(oid)
        return found
