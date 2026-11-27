"""Retrieval pipeline: keyword/vector/hybrid/graph modes, intent parsing, document isolation and fallbacks."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import pytest

from app.kg.builder import GraphBuilder
from app.rag.fusion import reciprocal_rank_fusion
from app.rag.intent import IntentParser
from app.rag.keyword import Bm25Index, tokenize
from app.rag.pipeline import RagPipeline, RetrievalMode, VectorBackend
from .test_kg import make_doc


class FakeLLM:
    def __init__(self, embeddings=True):
        self.embeddings = embeddings

    def supports_embeddings(self):
        return self.embeddings

    def embed(self, texts):
        return [[1.0, 0.0] for _ in texts]


class FakeStore:
    """Returns a fixed ranking (option ids, best first) for any query, with each hit's metadata."""
    def __init__(self, doc_id, ranking, count=5, built_with="ollama", foreign=None):
        self.doc_id, self.ranking, self._count, self.built_with, self.foreign = doc_id, ranking, count, built_with, foreign

    def embedded_with(self):
        return self.built_with

    def count(self):
        return self._count

    def query(self, vec, top_k=5, where=None):
        hits = [{"id": f"{self.doc_id}::{o}", "text": "", "distance": 0.1 * n, "metadata": {"doc_id": self.doc_id, "option_id": o}}
                for n, o in enumerate(self.ranking[:top_k])]
        if self.foreign:
            hits.insert(0, {"id": "x", "text": "", "distance": 0.0, "metadata": {"doc_id": "other-doc", "option_id": self.foreign}})
        return hits


def pipeline(ranking=None, docs=None, plugin="ollama", **store_kw):
    docs = docs or {"g1": make_doc("g1")}
    backend = VectorBackend(plugin, llm=FakeLLM(), store_factory=lambda d: FakeStore(d, ranking or [], **store_kw))
    return RagPipeline(docs, plugin, backend)


def ids(res):
    return res.option_ids()


# ── building blocks ───────────────────────────────────────────────────────────

class TestBm25:
    def test_title_hits_outrank_description_hits(self):
        doc = make_doc()
        doc.sections[1].options[0].description = "learn fast"
        doc.sections[1].options[1].description = "Quick wit and a quick study of the crowd"
        top = Bm25Index(doc).search("quick study", 5)
        assert top[0][0] == "a" and top[0][1] == 1.0

    def test_rare_words_count_more_than_common_ones(self):
        doc = make_doc()
        for opt in doc.sections[1].options:
            opt.description = "common words everywhere"
        doc.sections[1].options[2].description = "common words and a rare zeppelin"
        assert Bm25Index(doc).search("common zeppelin", 3)[0][0] == "c"

    def test_no_shared_word_means_no_result_and_stopwords_are_ignored(self):
        idx = Bm25Index(make_doc())
        assert idx.search("zzzz", 5) == [] and idx.search("the of and", 5) == []
        assert tokenize("What is the cheapest perk?") == ["cheapest", "perk"]


def test_reciprocal_rank_fusion_prefers_items_both_rankers_like():
    fused = reciprocal_rank_fusion([["a", "b", "c"], ["c", "a", "d"]])
    assert sorted(fused, key=fused.get, reverse=True)[:2] == ["a", "c"] and fused["b"] < fused["a"]


class TestIntent:
    @pytest.fixture
    def parser(self):
        return IntentParser(GraphBuilder().build(make_doc()))

    def test_names_link_to_options_longest_first(self, parser):
        assert parser.parse("what does command voice need?").named == ["b"]
        assert parser.parse("is army proof compatible with quick study").named == ["e", "a"]

    def test_kinds(self, parser):
        assert parser.parse("What do I need before taking Command Voice?").kind == "requirements"
        assert parser.parse("What works well with Quick Study?").kind == "synergy"
        assert parser.parse("Which origins are available?").kind == "list"
        assert parser.parse("What is the cheapest perk?").kind == "superlative"
        assert parser.parse("Tell me about Camera").kind == "lookup"
        assert parser.parse("hello there").kind == "general"

    def test_section_words_map_only_to_sections_the_document_has(self, parser):
        assert parser.parse("list the origins and perks").section_types == ["origins", "perks"]
        assert parser.parse("which companions are there").section_types == []          # no companions section

    def test_superlative_direction(self, parser):
        assert parser.parse("cheapest perk").superlative == "cheapest"
        assert parser.parse("most expensive item").superlative == "priciest"


# ── modes ─────────────────────────────────────────────────────────────────────

class TestKeywordAndVector:
    def test_keyword(self):
        r = pipeline().retrieve("army proof", ["g1"], "keyword")
        assert ids(r)[0] == "e" and r.mode == "keyword" and all(c.doc_id == "g1" for c in r.chunks)

    def test_vector_uses_the_collection(self):
        r = pipeline(["d", "c"]).retrieve("anything", ["g1"], "vector", top_k=2)
        assert ids(r) == ["d", "c"] and r.mode == "vector" and r.chunks[0].source == "vector"

    def test_hybrid_merges_both_rankings(self):
        r = pipeline(["a", "i", "b"]).retrieve("camera", ["g1"], "hybrid", top_k=3)
        assert r.mode == "hybrid" and "i" in ids(r)[:2]                  # camera: keyword #1 and vector #2

    def test_vector_hits_from_another_document_are_never_used(self):
        r = pipeline(["d"], foreign="secret").retrieve("x", ["g1"], "vector")
        assert "secret" not in ids(r) and ids(r) == ["d"]


class TestFallbacks:
    @pytest.mark.parametrize("kw,why", [
        ({"built_with": "gemini"}, "built with 'gemini'"),
        ({"count": 0}, "no embeddings yet"),
    ])
    def test_unusable_vectors_fall_back_to_keyword_with_a_note(self, kw, why):
        r = pipeline(["d"], **kw).retrieve("army proof", ["g1"], "vector")
        assert r.requested_mode == "vector" and r.mode == "keyword" and any(why in n for n in r.notes)
        assert ids(r)[0] == "e"

    def test_a_provider_without_embeddings(self):
        backend = VectorBackend("claude", llm=FakeLLM(embeddings=False), store_factory=lambda d: FakeStore(d, []))
        r = RagPipeline({"g1": make_doc()}, "claude", backend).retrieve("army proof", ["g1"], "hybrid")
        assert r.mode == "keyword" and any("no embeddings" in n for n in r.notes)

    def test_a_vector_store_that_raises_does_not_fail_the_question(self):
        def boom(doc_id):
            raise RuntimeError("chroma down")
        backend = VectorBackend("ollama", llm=FakeLLM(), store_factory=boom)
        r = RagPipeline({"g1": make_doc()}, "ollama", backend).retrieve("army proof", ["g1"], "graph")
        assert ids(r) and any("vector store unavailable" in n for n in r.notes)

    def test_unknown_documents_are_reported_not_fatal(self):
        r = pipeline().retrieve("army proof", ["g1", "nope"], "keyword")
        assert any("nope" in n for n in r.notes) and ids(r)


class TestGraphMode:
    def test_a_named_option_brings_its_prerequisites_and_dependents(self):
        r = pipeline().retrieve("What do I need before taking Command Voice?", ["g1"], "graph")
        by = {c.option_id: c for c in r.chunks}
        assert ids(r)[0] == "b" and by["b"].reason == "named in the question"
        assert by["a"].reason == "prerequisite of Command Voice" and by["c"].reason == "unlocked by Command Voice"
        assert r.intent["kind"] == "requirements" and r.intent["named"] == ["b"]
        assert "Command Voice requires Quick Study." in r.facts

    def test_section_questions_return_the_whole_section(self):
        r = pipeline().retrieve("Which origins are available?", ["g1"], "graph")
        assert {"sq", "off"} <= set(ids(r)[:3])
        assert any(c.reason.startswith("all ") for c in r.chunks if c.option_id in ("sq", "off"))

    def test_superlatives_are_computed_not_guessed(self):
        r = pipeline().retrieve("What is the cheapest perk?", ["g1"], "graph")
        first = r.chunks[0]
        assert first.reason == "cheapest in Perks" and first.option_id in ("e", "a", "d", "x", "y")
        expensive = pipeline().retrieve("What is the most expensive perk?", ["g1"], "graph")
        assert expensive.chunks[0].option_id == "c"                       # Battle Tactics, 400 CP

    def test_origins_pull_in_what_they_affect(self):
        r = pipeline().retrieve("Tell me about Squaddie", ["g1"], "graph")
        by = {c.option_id: c.reason for c in r.chunks}
        assert by["f"] == "affected by choosing Squaddie" and by["e"] == "affected by choosing Squaddie"
        assert any("Choosing Squaddie makes Free Ride free" in f for f in r.facts)

    def test_a_build_in_progress_adds_state_facts(self):
        r = pipeline().retrieve("what should I take next", ["g1"], "graph", selected_option_ids={"a", "c"})
        text = " ".join(r.facts)
        assert "Already selected" in text and "Battle Tactics is selected but its prerequisite Command Voice is not" in text

    def test_stipend_facts_appear_when_the_section_is_in_context(self):
        r = pipeline().retrieve("tell me about the camera", ["g1"], "graph")
        assert any("400 CP stipend" in f for f in r.facts)

    def test_graph_mode_is_a_superset_of_keyword_for_named_questions(self):
        q = "Command Voice"
        assert set(ids(pipeline().retrieve(q, ["g1"], "keyword", top_k=3))) <= set(ids(pipeline().retrieve(q, ["g1"], "graph", top_k=3)))

    def test_results_never_exceed_the_limit_and_have_unique_options(self):
        r = pipeline().retrieve("Command Voice Quick Study Camera Squaddie", ["g1"], "graph", top_k=4)
        assert len(r.chunks) <= 4 + 4 and len(set(ids(r))) == len(r.chunks)
        assert r.timings_ms["total"] >= 0


class TestTwoDocuments:
    def test_each_document_keeps_its_own_options_graph_and_facts(self):
        docs = {"g1": make_doc("g1"), "g2": make_doc("g2", prefix="z_")}
        docs["g2"].name = "Second Jump"
        r = pipeline(docs=docs).retrieve("Command Voice", ["g1", "g2"], "graph", top_k=6)
        g1 = {c.option_id for c in r.chunks if c.doc_id == "g1"}
        g2 = {c.option_id for c in r.chunks if c.doc_id == "g2"}
        assert g1 and g2 and all(not i.startswith("z_") for i in g1) and all(i.startswith("z_") for i in g2)
        assert "[Second Jump]" in r.facts                                   # facts are labelled once there is more than one document
        assert {RetrievalMode.GRAPH.value} == {r.mode}
