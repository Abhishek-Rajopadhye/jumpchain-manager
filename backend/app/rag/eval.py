"""
Offline retrieval evaluation: does graph-augmented retrieval find more of the right options than plain search?

What it measures: for a set of questions with known right answers (option ids), how much of the answer each
retrieval mode puts in front of the LLM. It measures retrieval only, not the quality of the model's final text;
judging answers needs a model or a person.

Where the questions come from:
  * generated: from the document's own graph (what does X require, what does X unlock, which origins change X's
    price, which options does choosing origin Y affect, list a section, the cheapest perk, tell me about X).
    Relational questions are derived from the same rules the graph stores, so they favour graph mode by
    construction. Treat them as a sanity check and a regression test.
  * yours: `--questions file.json` with [{"question": "...", "expected": ["Option title", ...]}] written by a
    person, which is the fair comparison.

Metrics (per mode, averaged over questions):
  recall@k       share of the expected options within the first k results (denominator min(|expected|, k))
  recall@context share within everything returned; graph mode returns a few more options plus RELATIONS facts, so
                 this and `context_chars` show what the extra context costs
  mrr            1 / rank of the first expected option
  fell_back      questions where the requested mode could not run (e.g. no embeddings) and a simpler one was used
"""
from __future__ import annotations

import argparse
import json
import random
import statistics
import sys
import time
from dataclasses import asdict, dataclass, field
from typing import Optional

from app.kg.graph import KnowledgeGraph
from app.kg.schema import EdgeType
from app.parsers.schema import ParsedDocument
from app.rag.pipeline import RagPipeline, RetrievalMode

SECTION_NOUN = {"perks": "perk", "items": "item", "companions": "companion", "transport": "vehicle", "warehouse": "base"}
LIST_WORD = {"origins": "origins", "drawbacks": "drawbacks", "companions": "companions", "scenarios": "scenarios",
             "perks": "perks", "items": "items", "transport": "vehicles", "warehouse": "bases"}


@dataclass
class GoldenQuestion:
    id: str
    kind: str
    question: str
    expected: list[str]
    doc_id: str = ""


@dataclass
class ModeReport:
    mode: str
    questions: int = 0
    recall_at_k: float = 0.0
    recall_at_context: float = 0.0
    mrr: float = 0.0
    avg_ms: float = 0.0
    context_options: float = 0.0
    context_chars: float = 0.0
    fell_back: int = 0
    by_kind: dict[str, float] = field(default_factory=dict)


@dataclass
class EvalReport:
    doc_id: str
    k: int
    questions: int
    kinds: dict[str, int]
    modes: list[ModeReport]
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)


# ── golden questions ──────────────────────────────────────────────────────────

def generate_golden(doc: ParsedDocument, graph: KnowledgeGraph, per_kind: int = 6, seed: int = 7) -> list[GoldenQuestion]:
    """Deterministic questions with known answers, derived from the document's graph."""
    rng = random.Random(seed)
    unique = _unique_titles(graph)                       # a title shared by two options cannot be asked about unambiguously
    out: list[GoldenQuestion] = []

    def add(kind: str, candidates: list[tuple[str, str, list[str]]]) -> None:
        pool = sorted(candidates, key=lambda c: c[0])
        for n, (_key, q, expected) in enumerate(rng.sample(pool, min(per_kind, len(pool)))):
            out.append(GoldenQuestion(id=f"{kind}-{n}", kind=kind, question=q, expected=expected, doc_id=doc.id))

    opts = [o for o in graph.options() if o.label.lower() in unique]
    add("prerequisites", [(o.id, f"What do I need before taking {o.label}?", graph.requirements(o.id))
                          for o in opts if graph.requirements(o.id)])
    add("unlocks", [(o.id, f"What does {o.label} unlock?", graph.unlocks(o.id)[:6]) for o in opts if graph.unlocks(o.id)])
    price = [(o.id, f"Which origins change the price of {o.label}?",
              [e.target for e in graph.out_edges(o.id, [EdgeType.FREE_FOR, EdgeType.DISCOUNTED_FOR])][:6])
             for o in opts if graph.out_edges(o.id, [EdgeType.FREE_FOR, EdgeType.DISCOUNTED_FOR])]
    add("origin_price", price)
    effects = [(o.id, f"What does choosing {o.label} change?",
                [e.source for e in graph.in_edges(o.id, [EdgeType.FREE_FOR, EdgeType.DISCOUNTED_FOR, EdgeType.RESTRICTED_TO])][:6])
               for o in opts if o.section_type == "origins"
               and graph.in_edges(o.id, [EdgeType.FREE_FOR, EdgeType.DISCOUNTED_FOR, EdgeType.RESTRICTED_TO])]
    add("origin_effects", effects)

    by_type: dict[str, list] = {}
    for o in graph.options():
        by_type.setdefault(o.section_type, []).append(o)
    lists = [(t, f"What {LIST_WORD[t]} are available?", [o.id for o in os_])
             for t, os_ in by_type.items() if t in LIST_WORD and t != "perks" and len(os_) >= 2]
    add("list_section", lists)
    sup = []
    for t, os_ in by_type.items():
        paid = [o for o in os_ if not o.is_free and o.cost > 0]
        if t in SECTION_NOUN and len(paid) >= 2:
            low = min(o.cost for o in paid)
            sup.append((t, f"What is the cheapest {SECTION_NOUN[t]}?", [o.id for o in paid if o.cost == low][:3]))
    add("cheapest", sup)
    add("lookup", [(o.id, f"Tell me about {o.label}", [o.id]) for o in opts])
    return out


def _unique_titles(graph: KnowledgeGraph) -> set[str]:
    seen: dict[str, int] = {}
    for o in graph.options():
        seen[o.label.lower()] = seen.get(o.label.lower(), 0) + 1
    return {t for t, n in seen.items() if n == 1}


def load_questions(path: str, doc: ParsedDocument) -> list[GoldenQuestion]:
    """Questions written by a person: expected answers may be option titles or ids."""
    titles = {o.title.lower(): o.id for s in doc.sections for o in s.options}
    ids = {o.id for s in doc.sections for o in s.options}
    out = []
    for n, item in enumerate(json.load(open(path, encoding="utf-8"))):
        expected = [e if e in ids else titles[e.lower()] for e in item["expected"] if e in ids or e.lower() in titles]
        if expected:
            out.append(GoldenQuestion(id=f"user-{n}", kind=item.get("kind", "user"), question=item["question"], expected=expected, doc_id=doc.id))
    return out


# ── scoring ───────────────────────────────────────────────────────────────────

def evaluate(doc: ParsedDocument, modes: list[str], k: int = 8, per_kind: int = 6, pipeline: Optional[RagPipeline] = None,
             questions: Optional[list[GoldenQuestion]] = None, llm_plugin: str = "ollama") -> EvalReport:
    pipe = pipeline or RagPipeline({doc.id: doc}, llm_plugin)
    graph = pipe.graph_for(doc.id)
    qs = questions if questions is not None else generate_golden(doc, graph, per_kind)
    kinds: dict[str, int] = {}
    for q in qs:
        kinds[q.kind] = kinds.get(q.kind, 0) + 1
    reports: list[ModeReport] = []
    notes: list[str] = []
    for mode in modes:
        rep = ModeReport(mode=mode, questions=len(qs))
        per_kind_scores: dict[str, list[float]] = {}
        rk, rc, rr, ms, co, cc = [], [], [], [], [], []
        for q in qs:
            t0 = time.perf_counter()
            res = pipe.retrieve(q.question, [doc.id], mode, top_k=k)
            ms.append((time.perf_counter() - t0) * 1000)
            got = res.option_ids()
            exp = set(q.expected)
            denom = min(len(exp), k)
            r_k = len(exp & set(got[:k])) / denom
            rk.append(r_k)
            rc.append(len(exp & set(got)) / min(len(exp), max(len(got), 1)) if got else 0.0)
            first = next((i for i, g in enumerate(got, 1) if g in exp), None)
            rr.append(1 / first if first else 0.0)
            co.append(len(got))
            cc.append(sum(len(c.text) for c in res.chunks) + sum(len(f) for f in res.facts))
            per_kind_scores.setdefault(q.kind, []).append(r_k)
            if res.mode != RetrievalMode(mode).value:
                rep.fell_back += 1
                notes += [n for n in res.notes if n not in notes]
        mean = lambda xs: round(statistics.fmean(xs), 3) if xs else 0.0           # noqa: E731
        rep.recall_at_k, rep.recall_at_context, rep.mrr = mean(rk), mean(rc), mean(rr)
        rep.avg_ms, rep.context_options, rep.context_chars = round(mean(ms), 1), round(mean(co), 1), round(mean(cc))
        rep.by_kind = {kd: mean(v) for kd, v in sorted(per_kind_scores.items())}
        reports.append(rep)
    return EvalReport(doc_id=doc.id, k=k, questions=len(qs), kinds=kinds, modes=reports, notes=notes)


def format_report(rep: EvalReport) -> str:
    lines = [f"{rep.questions} questions on '{rep.doc_id}', k={rep.k}: " + ", ".join(f"{n} {kd}" for kd, n in rep.kinds.items()), ""]
    lines.append(f"{'mode':<9}{'recall@k':>10}{'recall@ctx':>12}{'mrr':>7}{'ctx opts':>10}{'ctx chars':>11}{'ms':>8}{'fallbacks':>11}")
    for m in rep.modes:
        lines.append(f"{m.mode:<9}{m.recall_at_k:>10.3f}{m.recall_at_context:>12.3f}{m.mrr:>7.3f}{m.context_options:>10.1f}"
                     f"{m.context_chars:>11}{m.avg_ms:>8.1f}{m.fell_back:>11}")
    kinds = sorted({kd for m in rep.modes for kd in m.by_kind})
    lines += ["", "recall@k by question kind:", f"{'kind':<16}" + "".join(f"{m.mode:>10}" for m in rep.modes)]
    for kd in kinds:
        lines.append(f"{kd:<16}" + "".join(f"{m.by_kind.get(kd, float('nan')):>10.3f}" for m in rep.modes))
    lines += [""] + [f"note: {n}" for n in rep.notes]
    return "\n".join(lines)


def main(argv: Optional[list[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="Compare retrieval modes on a parsed document.")
    ap.add_argument("parsed_json", help="a ParsedDocument JSON (e.g. from app.parsers.cli --out)")
    ap.add_argument("--modes", default="keyword,hybrid,graph", help="comma list of keyword,vector,hybrid,graph")
    ap.add_argument("--k", type=int, default=8)
    ap.add_argument("--per-kind", type=int, default=6)
    ap.add_argument("--questions", help="JSON file of hand-written questions: [{question, expected: [titles]}]")
    ap.add_argument("--llm", default="ollama", help="embedding provider for vector/hybrid/graph seeds")
    ap.add_argument("--json", action="store_true", help="print the report as JSON")
    args = ap.parse_args(argv)
    doc = ParsedDocument.model_validate_json(open(args.parsed_json, encoding="utf-8").read())
    qs = load_questions(args.questions, doc) if args.questions else None
    rep = evaluate(doc, [m.strip() for m in args.modes.split(",")], args.k, args.per_kind, questions=qs, llm_plugin=args.llm)
    print(json.dumps(rep.to_dict(), indent=2) if args.json else format_report(rep))
    return 0


if __name__ == "__main__":
    sys.exit(main())
