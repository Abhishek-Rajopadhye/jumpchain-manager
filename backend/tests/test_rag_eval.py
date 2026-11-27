"""The evaluation harness: question generation, scoring maths and the comparison it is meant to make possible."""
import sys, os, json
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import pytest

from app.kg.builder import GraphBuilder
from app.rag.eval import evaluate, format_report, generate_golden, load_questions, main
from app.rag.pipeline import RagPipeline
from .test_kg import make_doc


@pytest.fixture
def doc():
    return make_doc("ev")


def test_generated_questions_are_deterministic_and_have_known_answers(doc):
    g = GraphBuilder().build(doc)
    a, b = generate_golden(doc, g, per_kind=3), generate_golden(doc, g, per_kind=3)
    assert [(q.question, q.expected) for q in a] == [(q.question, q.expected) for q in b]
    by_kind = {}
    for q in a:
        by_kind.setdefault(q.kind, []).append(q)
    assert {"prerequisites", "unlocks", "origin_price", "origin_effects", "list_section", "cheapest", "lookup"} <= set(by_kind)
    prereq = {q.question: q.expected for q in by_kind["prerequisites"]}
    assert prereq.get("What do I need before taking Command Voice?", ["a"]) == ["a"]
    cheapest = by_kind["cheapest"][0]
    assert cheapest.question.startswith("What is the cheapest") and cheapest.expected


def test_ambiguous_titles_are_never_asked_about(doc):
    doc.sections[1].options[1].title = "Quick Study"                    # duplicates option "a"
    g = GraphBuilder().build(doc)
    assert not any("Quick Study" in q.question for q in generate_golden(doc, g, per_kind=50))


def test_report_structure_and_a_known_graph_advantage(doc):
    rep = evaluate(doc, ["keyword", "graph"], k=4, per_kind=4)
    kw, gr = rep.modes
    assert rep.questions == sum(rep.kinds.values()) and kw.questions == gr.questions == rep.questions
    assert 0 <= kw.recall_at_k <= 1 and 0 <= gr.mrr <= 1
    assert gr.recall_at_k >= kw.recall_at_k                              # relational questions are exactly what the graph adds
    assert gr.by_kind["prerequisites"] > kw.by_kind["prerequisites"] or kw.by_kind["prerequisites"] == 1.0
    assert gr.context_chars > kw.context_chars                           # and it costs more context
    assert gr.recall_at_context >= gr.recall_at_k


def test_a_mode_that_cannot_run_is_counted_as_a_fallback(doc):
    rep = evaluate(doc, ["vector"], k=4, per_kind=2)                     # no store in the test environment
    assert rep.modes[0].fell_back == rep.questions and rep.notes


def test_hand_written_questions(doc, tmp_path):
    f = tmp_path / "q.json"
    f.write_text(json.dumps([{"question": "What gates Battle Tactics?", "expected": ["Command Voice"]},
                             {"question": "unknown", "expected": ["No Such Option"]}]))
    qs = load_questions(str(f), doc)
    assert len(qs) == 1 and qs[0].expected == ["b"]
    rep = evaluate(doc, ["keyword"], k=3, questions=qs)
    assert rep.questions == 1 and rep.modes[0].recall_at_k in (0.0, 1.0)


def test_text_report_and_cli(doc, tmp_path, capsys):
    text = format_report(evaluate(doc, ["keyword", "graph"], k=4, per_kind=2))
    assert "recall@k" in text and "graph" in text and "prerequisites" in text
    p = tmp_path / "doc.json"
    p.write_text(doc.model_dump_json())
    assert main([str(p), "--modes", "keyword,graph", "--k", "4", "--per-kind", "2"]) == 0
    assert "recall@k" in capsys.readouterr().out
    assert main([str(p), "--modes", "keyword", "--json", "--per-kind", "2"]) == 0
    assert json.loads(capsys.readouterr().out)["modes"][0]["mode"] == "keyword"
