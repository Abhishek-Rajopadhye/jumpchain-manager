"""
Phase 5 tests — RAG pipeline (chunker, prompt builder, keyword retrieval fallback).

These tests deliberately avoid requiring a live Ollama or ChromaDB
connection: chunking and prompt building are pure functions, and the
keyword retrieval fallback is tested directly without going through
the vector path.

Run with:  pytest tests/test_rag.py -v
"""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import pytest
from app.parsers.schema import CurrencyDef, ParsedDocument, ParsedOption, ParsedSection
from app.rag.chunker import chunk_document, Chunk
from app.rag.prompt_builder import build_prompt, critique_prompt, SYSTEM_PREAMBLE
from app.rag.retriever import _keyword_retrieve, RetrievedChunk


# ── Fixtures ──────────────────────────────────────────────────────────────────

def _opt(id, title, cost=100, currency="CP", desc="", is_free=False, is_drawback=False,
         requirements=None, incompatibilities=None):
    return ParsedOption(
        id=id, title=title, cost=cost, currency=currency, description=desc,
        is_free=is_free, is_drawback=is_drawback,
        requirements=requirements or [], incompatibilities=incompatibilities or [],
    )


@pytest.fixture
def sample_doc():
    perks = ParsedSection(
        id="s_perks", title="Perks", type="perks",
        options=[
            _opt("perk_speed", "Super Speed", cost=200,
                 desc="Move faster than the eye can track."),
            _opt("perk_strength", "Super Strength", cost=200,
                 desc="Lift cars with ease.", requirements=["perk_speed"]),
        ],
    )
    drawbacks = ParsedSection(
        id="s_draw", title="Drawbacks", type="drawbacks",
        options=[
            _opt("draw_nemesis", "Nemesis", cost=200, is_drawback=True,
                 desc="A powerful enemy hunts you across the multiverse."),
        ],
    )
    origins = ParsedSection(
        id="s_origins", title="Origins", type="origins",
        options=[_opt("origin_hero", "Hero", cost=0, is_free=True, desc="A natural-born champion.")],
    )
    return ParsedDocument(
        id="doc_xyz", name="Test Jump", doc_type="jumpchain", parser_used="pymupdf",
        currencies=[CurrencyDef(name="CP", starting_budget=1000.0)],
        sections=[origins, perks, drawbacks],
    )


# ── Chunker tests ─────────────────────────────────────────────────────────────

class TestChunker:

    def test_one_chunk_per_option(self, sample_doc):
        chunks = chunk_document(sample_doc)
        total_options = sum(len(s.options) for s in sample_doc.sections)
        assert len(chunks) == total_options

    def test_chunk_id_format(self, sample_doc):
        chunks = chunk_document(sample_doc)
        ids = {c.chunk_id for c in chunks}
        assert "doc_xyz::perk_speed" in ids

    def test_chunk_text_includes_section_and_title(self, sample_doc):
        chunks = chunk_document(sample_doc)
        speed_chunk = next(c for c in chunks if c.chunk_id == "doc_xyz::perk_speed")
        assert "Perks" in speed_chunk.text
        assert "Super Speed" in speed_chunk.text
        assert "Move faster" in speed_chunk.text

    def test_chunk_metadata_complete(self, sample_doc):
        chunks = chunk_document(sample_doc)
        speed_chunk = next(c for c in chunks if c.chunk_id == "doc_xyz::perk_speed")
        meta = speed_chunk.metadata
        assert meta["doc_id"] == "doc_xyz"
        assert meta["option_id"] == "perk_speed"
        assert meta["section_type"] == "perks"
        assert meta["cost"] == 200
        assert meta["currency"] == "CP"

    def test_free_option_chunk_says_free(self, sample_doc):
        chunks = chunk_document(sample_doc)
        hero_chunk = next(c for c in chunks if c.chunk_id == "doc_xyz::origin_hero")
        assert "Free" in hero_chunk.text

    def test_drawback_chunk_mentions_grant(self, sample_doc):
        chunks = chunk_document(sample_doc)
        draw_chunk = next(c for c in chunks if c.chunk_id == "doc_xyz::draw_nemesis")
        assert "Drawback granting" in draw_chunk.text
        assert "+200" in draw_chunk.text

    def test_requirements_included_in_text(self, sample_doc):
        chunks = chunk_document(sample_doc)
        strength_chunk = next(c for c in chunks if c.chunk_id == "doc_xyz::perk_strength")
        assert "Requires" in strength_chunk.text
        assert "perk_speed" in strength_chunk.text

    def test_empty_document_returns_empty(self):
        doc = ParsedDocument(id="empty", name="Empty", sections=[])
        assert chunk_document(doc) == []


# ── Prompt Builder tests ──────────────────────────────────────────────────────

class TestPromptBuilder:

    def test_build_prompt_includes_query(self, sample_doc):
        chunks = chunk_document(sample_doc)
        retrieved = [
            RetrievedChunk(
                option_id=c.metadata["option_id"], option_title=c.metadata["option_title"],
                section_title=c.metadata["section_title"], section_type=c.metadata["section_type"],
                text=c.text, score=0.9, source="vector",
            ) for c in chunks[:2]
        ]
        system, user = build_prompt("What's a good speedster build?", retrieved)
        assert "speedster" in user.lower()
        assert SYSTEM_PREAMBLE in system

    def test_build_prompt_includes_budget(self, sample_doc):
        chunks = chunk_document(sample_doc)
        retrieved = [RetrievedChunk("perk_speed", "Super Speed", "Perks", "perks", "text", 0.9, "vector")]
        system, user = build_prompt(
            "build me something", retrieved,
            budget_summary={"CP": {"available": 800.0}},
            character_name="Test Hero",
        )
        assert "800.0" in user
        assert "Test Hero" in user

    def test_build_prompt_handles_no_chunks(self):
        system, user = build_prompt("anything", [])
        assert "no relevant options" in user.lower()

    def test_critique_prompt_includes_selections(self, sample_doc):
        chunks = chunk_document(sample_doc)
        retrieved = [RetrievedChunk("perk_speed", "Super Speed", "Perks", "perks", "text", 0.9, "vector")]
        selections = [{"title": "Super Strength", "cost": 200, "currency": "CP"}]
        system, user = critique_prompt("how's my build?", retrieved, selections)
        assert "Super Strength" in user
        assert "200" in user

    def test_critique_prompt_handles_no_selections(self):
        system, user = critique_prompt("", [], [])
        assert "No options selected" in user

    def test_system_preamble_forbids_hallucination(self):
        assert "ONLY reference" in SYSTEM_PREAMBLE or "never invent" in SYSTEM_PREAMBLE


# ── Keyword Retrieval Fallback tests ───────────────────────────────────────────

class TestKeywordRetrieval:

    def test_matches_relevant_option(self, sample_doc):
        results = _keyword_retrieve(
            "I want super speed abilities", ["doc_xyz"], {"doc_xyz": sample_doc}, top_k=5
        )
        titles = [r.option_title for r in results]
        assert "Super Speed" in titles

    def test_no_match_returns_empty(self, sample_doc):
        results = _keyword_retrieve(
            "zzzznonsensequery1234", ["doc_xyz"], {"doc_xyz": sample_doc}, top_k=5
        )
        assert results == []

    def test_results_sorted_by_score_desc(self, sample_doc):
        results = _keyword_retrieve(
            "super speed strength hero", ["doc_xyz"], {"doc_xyz": sample_doc}, top_k=10
        )
        scores = [r.score for r in results]
        assert scores == sorted(scores, reverse=True)

    def test_respects_top_k(self, sample_doc):
        results = _keyword_retrieve(
            "super hero speed strength nemesis", ["doc_xyz"], {"doc_xyz": sample_doc}, top_k=2
        )
        assert len(results) <= 2

    def test_empty_query_returns_empty(self, sample_doc):
        results = _keyword_retrieve("", ["doc_xyz"], {"doc_xyz": sample_doc}, top_k=5)
        assert results == []

    def test_source_marked_as_keyword(self, sample_doc):
        results = _keyword_retrieve(
            "super speed", ["doc_xyz"], {"doc_xyz": sample_doc}, top_k=5
        )
        assert all(r.source == "keyword" for r in results)
