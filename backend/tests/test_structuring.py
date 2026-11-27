"""
Tests for the Phase 1 structuring pipeline components.

Run with:  pytest tests/test_structuring.py -v
"""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import pytest
from app.parsers.structuring.currency_detector import detect_currencies
from app.parsers.structuring.section_detector import detect_sections
from app.parsers.structuring.option_segmenter import segment_options


# ─── Currency Detector ────────────────────────────────────────────────────────

class TestCurrencyDetector:

    def test_detects_explicit_budget(self):
        text = "You begin with 1000 CP to spend on perks and items."
        currencies = detect_currencies(text)
        names = [c.name for c in currencies]
        assert "CP" in names
        cp = next(c for c in currencies if c.name == "CP")
        assert cp.starting_budget == 1000.0

    def test_detects_multiple_currencies(self):
        text = (
            "You start with 1000 CP for perks. "
            "You also receive 200 WP for your Warehouse each jump."
        )
        currencies = detect_currencies(text)
        names = [c.name for c in currencies]
        assert "CP" in names
        assert "WP" in names

    def test_warehouse_classified_as_persistent(self):
        text = "You receive 200 WP for your Cosmic Warehouse each jump."
        currencies = detect_currencies(text)
        wp = next((c for c in currencies if c.name == "WP"), None)
        assert wp is not None
        assert wp.type == "persistent"

    def test_fallback_to_default_cp(self):
        text = "Welcome to the jump! Enjoy your adventure."
        currencies = detect_currencies(text)
        assert len(currencies) >= 1
        assert currencies[0].name == "CP"

    def test_bracket_budget(self):
        text = "[1000 CP] You have this many points to spend."
        currencies = detect_currencies(text)
        names = [c.name for c in currencies]
        assert "CP" in names


# ─── Section Detector ─────────────────────────────────────────────────────────

class TestSectionDetector:

    def test_detects_perks_section(self):
        text = (
            "PERKS\n"
            "[100 CP] Super Strength\nYou are very strong.\n\n"
            "[200 CP] Flight\nYou can fly.\n"
        )
        sections = detect_sections(text)
        types = [s["type"] for s in sections]
        assert "perks" in types

    def test_detects_drawbacks_section(self):
        text = (
            "DRAWBACKS\n"
            "[+200 CP] Nemesis\nA powerful enemy hunts you.\n"
        )
        sections = detect_sections(text)
        types = [s["type"] for s in sections]
        assert "drawbacks" in types

    def test_multiple_sections(self):
        text = (
            "ORIGINS\nDrop-In, you arrive with no memories.\n\n"
            "PERKS\n[100 CP] Quick Reflexes\nYour reactions are faster.\n\n"
            "ITEMS\n[50 CP] Backpack\nA sturdy bag.\n"
        )
        sections = detect_sections(text)
        assert len(sections) >= 2

    def test_fallback_on_no_headings(self):
        text = "A wall of text with no headings and no structure at all here."
        sections = detect_sections(text)
        assert len(sections) >= 1  # fallback always returns something


# ─── Option Segmenter ─────────────────────────────────────────────────────────

class TestOptionSegmenter:

    def test_extracts_options_with_cost(self):
        text = (
            "[100 CP] Super Strength\n"
            "You gain superhuman physical power.\n\n"
            "[200 CP] Flight\n"
            "You can soar through the skies.\n"
        )
        options = segment_options(text, "perks")
        assert len(options) >= 2

    def test_option_cost_parsed(self):
        text = "[150 CP] Genius Intellect\nYour mind works at incredible speed.\n"
        options = segment_options(text, "perks")
        assert options
        assert options[0].cost == 150.0
        assert options[0].currency == "CP"

    def test_free_option(self):
        text = "[Free] Drop-In\nYou arrive with no background.\n"
        options = segment_options(text, "origins")
        assert options
        assert options[0].is_free is True
        assert options[0].cost == 0.0

    def test_drawback_flag(self):
        text = "[+200 CP] Hunted\nA dangerous foe pursues you.\n"
        options = segment_options(text, "drawbacks")
        assert options
        assert options[0].is_drawback is True

    def test_requirement_parsed(self):
        text = (
            "[200 CP] Advanced Technique\n"
            "An upgraded skill.\n"
            "Requires: Basic Training\n"
        )
        options = segment_options(text, "perks")
        assert options
        assert any("Basic Training" in r for r in options[0].requirements)

    def test_quantity_parsed(self):
        text = (
            "[100 CP] Backup\n"
            "A loyal friend. May be taken up to 3 times.\n"
        )
        options = segment_options(text, "companions")
        assert options
        opt = options[0]
        assert opt.quantity is not None
        assert opt.quantity.max == 3

    def test_empty_section_returns_empty(self):
        options = segment_options("", "general")
        assert options == []

    def test_title_extracted(self):
        text = "[100 CP] Mysterious Power\nSomething strange awakens within you.\n"
        options = segment_options(text, "perks")
        assert options
        assert "Mysterious Power" in options[0].title


# ─── Integration: pipeline end-to-end ─────────────────────────────────────────

class TestPipelineIntegration:

    def test_full_pipeline_on_synthetic_text(self):
        """Simulate a minimal parsed PDF going through the full structuring pipeline."""
        from app.parsers.schema import RawDocument, RawDocumentMeta, RawPage
        from app.parsers.structuring.pipeline import structure_document

        synthetic_text = (
            "You begin with 1000 CP.\n\n"
            "ORIGINS\n"
            "[Free] Drop-In\nNo background.\n\n"
            "[Free] Hero\nYou are a champion.\n\n"
            "PERKS\n"
            "[100 CP] Courage\nFear has no hold on you.\n\n"
            "[200 CP] Super Speed\nYou move faster than sound.\n\n"
            "DRAWBACKS\n"
            "[+100 CP] Hunted\nAn enemy pursues you.\n"
        )

        raw = RawDocument(
            pages=[RawPage(raw_text=synthetic_text, page_number=1)],
            metadata=RawDocumentMeta(
                title="Test Jump", page_count=1, has_text=True, has_images=False
            ),
        )

        parsed = structure_document(
            raw=raw,
            doc_id="test001",
            doc_name="Test Jump",
            doc_type="jumpchain",
            parser_used="pymupdf",
        )

        assert parsed.id == "test001"
        assert len(parsed.currencies) >= 1
        assert parsed.currencies[0].starting_budget == 1000.0
        assert len(parsed.sections) >= 2

        all_options = [o for s in parsed.sections for o in s.options]
        assert len(all_options) >= 3


# ─── Regression: signed drawback costs + preamble handling ────────────────────

class TestSignedCostsAndPreamble:

    def test_plus_sign_drawback_title_is_clean(self):
        opts = segment_options("[+300 CP] Nemesis\nAn enemy hunts you.\n", "drawbacks")
        assert opts
        assert opts[0].title == "Nemesis"
        assert opts[0].cost == 300.0
        assert opts[0].is_drawback is True

    def test_plus_sign_without_brackets(self):
        opts = segment_options("+200 CP Hunted\nA foe pursues you.\n", "drawbacks")
        assert opts and opts[0].cost == 200.0 and "+" not in opts[0].title

    def test_multiple_signed_drawbacks_split_into_separate_options(self):
        text = "[+100 CP] Slow\nYou are slow.\n\n[+200 CP] Frail\nYou are frail.\n"
        opts = segment_options(text, "drawbacks")
        assert [o.title for o in opts] == ["Slow", "Frail"]

    def test_budget_preamble_is_not_an_option(self):
        from app.parsers.schema import RawDocument, RawDocumentMeta, RawPage
        from app.parsers.structuring.pipeline import structure_document
        raw = RawDocument(
            pages=[RawPage(raw_text="You begin with 1000 CP.\n\nPERKS\n[100 CP] Courage\nBrave.\n", page_number=1)],
            metadata=RawDocumentMeta(title="t", page_count=1, has_text=True, has_images=False),
        )
        parsed = structure_document(raw, "d1", "D", "jumpchain", "pymupdf")
        titles = [o.title for s in parsed.sections for o in s.options]
        assert titles == ["Courage"]
        assert parsed.currencies[0].starting_budget == 1000.0
        intro = next(s for s in parsed.sections if s.title == "Introduction")
        assert "1000 CP" in intro.section_notes


class TestBudgetDoesNotMistakeWordsForCurrencies:
    """Regression: "have 1 discount" produced a bogus currency "DISC" with a budget of 1."""

    def test_a_lowercase_word_is_not_a_currency(self):
        names = [c.name for c in detect_currencies("As a Jumper you have 1 discount on your first perk. You receive 3 gadgets.")]
        assert names == ["CP"] and "DISC" not in names           # nothing real found: the documented default

    def test_a_real_budget_next_to_such_words_still_wins(self):
        cur = detect_currencies("You have 1 discount to use. You begin with 700 CP.")
        assert [(c.name, c.starting_budget) for c in cur][0] == ("CP", 700.0)

    def test_assemble_budget_ignores_lowercase_words_too(self):
        from app.parsers.structuring.assemble import detect_budget
        warnings: list[str] = []
        cur = detect_budget("You have 5 map pieces. Take 2 gap items.", warnings)
        assert [c.name for c in cur] == ["CP"] and any("No clear starting-budget" in w and "pencil" in w for w in warnings)

    def test_an_all_caps_word_longer_than_a_currency_is_not_one(self):
        assert [c.name for c in detect_currencies("You have 1 DISCOUNT.")] == ["CP"]
