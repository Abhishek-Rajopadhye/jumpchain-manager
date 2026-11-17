"""
Layout-aware parsing: annotations, tiers, section types, the layout structurer, assembly
(name -> id resolution), a synthetic PDF with the same conventions as real CYOAs, and
(optionally) a real PDF.

Run the real-PDF checks with:  JUMP_SAMPLE_PDF=/path/Generic_Military_JumpChain.pdf pytest tests/test_layout_structuring.py
"""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import pytest

from app.parsers.structuring.entries import classify_section_title, parse_annotation, parse_tier, parse_title
from app.parsers.structuring.layout_structurer import parse_layout
from app.parsers.structuring.assemble import assemble


# ── annotation parsing ────────────────────────────────────────────────────────

class TestAnnotation:
    @pytest.mark.parametrize("text,expect", [
        ("100 CP",                       dict(cost=100.0, currency="CP")),
        ("100cp",                        dict(cost=100.0, currency="CP")),
        ("Free",                         dict(is_free=True)),
        ("Free Squaddie",                dict(free_for=["Squaddie"])),
        ("Free Non-Com, Officer",        dict(free_for=["Non-Com", "Officer"])),
        ("Free Army, Border Guard, Special Forces", dict(free_for=["Army", "Border Guard", "Special Forces"])),
        ("Discount Non-Com, Officer",    dict(discount_for=["Non-Com", "Officer"])),
        ("Discounted Special Forces",    dict(discount_for=["Special Forces"])),
        ("Undiscounted All Divisions",   dict(undiscounted=True)),
        ("100cp, Free Civilian",         dict(cost=100.0, free_for=["Civilian"])),
        ("400 CP Non-Com Only",          dict(cost=400.0, restricted_to=["Non-Com"])),
        ("600 CP, Officer Only",         dict(cost=600.0, restricted_to=["Officer"])),
        ("Ancient Warfare Only",         dict(restricted_to=["Ancient Warfare"])),
        ("-100",                         dict(cost=100.0, negative=True)),
    ])
    def test_cases(self, text, expect):
        a = parse_annotation(text)
        for k, v in expect.items():
            assert getattr(a, k) == v, (text, k, getattr(a, k))
        assert a.recognized

    def test_free_then_paid(self):
        a = parse_annotation("Free/50 CP")
        assert a.is_free and a.cost == 0 and "50 CP" in a.cost_note

    def test_zero_or_hundred(self):
        a = parse_annotation("0/100 CP")
        assert a.cost == 0.0 and "0/100" in a.cost_note

    def test_leftover_words_become_a_note(self):
        a = parse_annotation("600 CP All Eras")
        assert a.cost == 600.0 and a.cost_note == "All Eras"

    def test_unrecognised_text_is_not_an_annotation(self):
        assert not parse_annotation("the good kind").recognized


class TestTitles:
    def test_strips_annotation_and_colon(self):
        t, a, txt, tags = parse_title("KISS (Discount Non-Com)")
        assert (t, txt, a.discount_for) == ("KISS", "Discount Non-Com", ["Non-Com"])

    def test_plain_title_with_colon(self):
        assert parse_title("Basic Training:")[0] == "Basic Training"

    def test_non_annotation_parens_are_kept(self):
        assert parse_title("Gun Fu (the movie)")[0] == "Gun Fu (the movie)"

    def test_prefix_tag(self):
        t, _, _, tags = parse_title("[Alternate]Undisputed Master (Ancient Warfare Only)")
        assert t == "Undisputed Master" and tags == ["alternate"]

    def test_title_with_ellipsis_and_punctuation(self):
        assert parse_title("Is..What...Can't… (100 CP)")[0] == "Is..What...Can't…"


class TestTiersAndSections:
    def test_tiers(self):
        assert parse_tier("100 CP Perks") == (100.0, False, "CP")
        assert parse_tier("Free") == (0.0, True, None)
        assert parse_tier("1,000 CP Items")[0] == 1000.0
        assert parse_tier("Administration") is None
        assert parse_tier("CP Vampire Items") is None

    @pytest.mark.parametrize("title,kind", [
        ("Perks", "perks"), ("Division Perks", "perks"), ("Drawbacks", "drawbacks"), ("Items", "items"),
        ("Transportation", "transport"), ("Bases", "warehouse"), ("Companions", "companions"),
        ("Scenarios", "scenarios"), ("Ranks", "origins"), ("Branch", "origins"), ("Division", "origins"),
        ("Race", "origins"), ("Time", "origins"), ("Introduction", "notes"), ("End Options", "notes"),
        ("Age & Gender", "notes"), ("Mysteries of the Deep", "general"),
    ])
    def test_classification(self, title, kind):
        assert classify_section_title(title) == kind


# ── layout structurer ─────────────────────────────────────────────────────────

MARKED = "\n\n".join([
    "% Test Jump",
    "# Introduction",
    "You begin with 1000 CP. Spend wisely.",
    "# Ranks",
    "**Squaddie:** Lowest rank.",
    "**Officer:** Gives orders.",
    "# Perks",
    "Reminder: free perks are optional.",
    "## Free",
    "**Basic Training:** You finished basic.",
    "## 100 CP Perks",
    "**Quick Study (Free Squaddie)** You learn fast and",
    "forget slowly.",
    "**Command Voice (Discount Officer)** You are heard. Requires: Quick Study.",
    "**End Reward:** a medal.",
    "**Gun Nut (200 CP)** Loves guns. May be taken up to 3 times.",
    "[Alternate]",
    "**Gun Hater (Undiscounted All Ranks)** Hates guns.",
    "# Drawbacks",
    "**Slow (100 CP Squaddie Only)** You are slow.",
    "**Reputation (-50)** Everyone knows.",
])


def _assemble(marked=MARKED, **kw):
    res = parse_layout([marked])
    return assemble(res.entries, res.notes, res.section_order, doc_id="t", doc_name="T", doc_type="jumpchain",
                    parser_used="x", structurer_used="layout", full_text="You begin with 1000 CP.", page_count=1, **kw)


def _opts(doc):
    return {o.title: o for s in doc.sections for o in s.options}


class TestLayoutStructurer:
    def test_sections_notes_and_entries(self):
        res = parse_layout([MARKED])
        assert res.doc_title == "Test Jump"
        assert [e.title for e in res.entries] == [
            "Squaddie", "Officer", "Basic Training", "Quick Study", "Command Voice", "Gun Nut", "Gun Hater", "Slow", "Reputation"]
        assert "1000 CP" in res.notes["Introduction"][0]
        assert "free perks are optional" in res.notes["Perks"][0]          # text before the first option = section notes

    def test_continuation_lines_join_the_description(self):
        res = parse_layout([MARKED])
        qs = next(e for e in res.entries if e.title == "Quick Study")
        assert qs.description == "You learn fast and forget slowly."

    def test_label_is_part_of_previous_option_not_a_new_one(self):
        res = parse_layout([MARKED])
        assert "End Reward" not in [e.title for e in res.entries]
        cv = next(e for e in res.entries if e.title == "Command Voice")
        assert "End Reward: a medal." in cv.description

    def test_lone_tag_goes_to_next_option(self):
        res = parse_layout([MARKED])
        gh = next(e for e in res.entries if e.title == "Gun Hater")
        gn = next(e for e in res.entries if e.title == "Gun Nut")
        assert gh.tags == ["alternate"] and gn.tags == []
        assert "[Alternate]" not in gn.description

    def test_paragraph_continues_across_page_break(self):
        res = parse_layout(["# Perks\n\n**A (100 CP)** The sentence starts here and", "keeps going on the next page."])
        assert res.entries[0].description == "The sentence starts here and keeps going on the next page."

    def test_long_bold_run_is_prose_not_a_title(self):
        long_bold = "**" + "x " * 80 + "**"
        res = parse_layout([f"# Perks\n\n**A (100 CP)** text\n\n{long_bold} more"])
        assert [e.title for e in res.entries] == ["A"]


class TestAssemble:
    def test_budget_and_section_types(self):
        d = _assemble()
        assert d.currencies[0].starting_budget == 1000.0
        types = {s.title: s.type for s in d.sections}
        assert types == {"Introduction": "notes", "Ranks": "origins", "Perks": "perks", "Drawbacks": "drawbacks"}
        assert next(s for s in d.sections if s.title == "Introduction").options == []

    def test_tier_costs(self):
        o = _opts(_assemble())
        assert o["Basic Training"].is_free and o["Basic Training"].cost == 0
        assert o["Quick Study"].cost == 100 and not o["Quick Study"].is_free      # from "100 CP Perks"
        assert o["Gun Nut"].cost == 200                                            # explicit cost wins over tier
        assert o["Quick Study"].subsection == "100 CP Perks"

    def test_discounts_resolve_to_origin_ids(self):
        d, o = _assemble(), None
        o = _opts(d)
        sq, off = o["Squaddie"].id, o["Officer"].id
        qs = o["Quick Study"].discounts[0]
        assert (qs.pct_off, qs.applies_to) == (1.0, [sq])
        cv = o["Command Voice"].discounts[0]
        assert (cv.pct_off, cv.applies_to) == (0.5, [off])

    def test_group_reference_all_ranks(self):
        o = _opts(_assemble())
        assert o["Gun Hater"].discounts == []                      # "Undiscounted" = no rules

    def test_drawback_restriction_and_negative_notation(self):
        d = _assemble()
        o = _opts(d)
        assert o["Slow"].is_drawback and o["Slow"].cost == 100
        assert o["Slow"].restricted_to == [o["Squaddie"].id]
        assert o["Reputation"].cost == 50
        assert any("negative" in w for w in d.parse_warnings)

    def test_requirement_text_resolves_to_id_and_quantity_parsed(self):
        o = _opts(_assemble())
        assert o["Command Voice"].requirements == [o["Quick Study"].id]
        assert o["Gun Nut"].quantity.max == 3

    def test_unresolvable_references_are_reported_not_enforced(self):
        marked = "# Perks\n\n**A (100 CP, Free Nobody)** x. Requires: Imaginary Perk.\n\n**B (Nowhere Only)** y"
        d = _assemble(marked)
        a = _opts(d)["A"]
        assert a.requirements == [] and a.discounts == []          # an unresolved requirement must never lock an option
        assert _opts(d)["B"].restricted_to == []
        assert any("could not be matched" in w for w in d.parse_warnings)

    def test_ids_are_deterministic_and_unique(self):
        marked = "# Items\n\n## Basic\n\n**Civilian (100 CP)** a\n\n## Advanced\n\n**Civilian (200 CP)** b"
        a, b = _assemble(marked), _assemble(marked)
        ids = [o.id for s in a.sections for o in s.options]
        assert ids == [o.id for s in b.sections for o in s.options]
        assert len(set(ids)) == 2

    def test_perks_free_for_matching_division_when_section_says_for_free(self):
        marked = ("# Division\n\n**Armor:** tanks\n\n**Cavalry:** horses\n\n"
                  "# Division Perks\n\nYou get the perks from your chosen Division for free.\n\n"
                  "## Armor\n\n**Treads (200 CP)** x\n\n## Cavalry\n\n**Horse (100 CP)** y")
        o = _opts(_assemble(marked))
        assert o["Treads"].discounts[0].applies_to == [o["Armor"].id]
        assert o["Horse"].discounts[0].applies_to == [o["Cavalry"].id]

    def test_multiple_budgets_warn_and_pick_largest(self):
        res = parse_layout(["# Perks\n\n**A (100 CP)** x"])
        d = assemble(res.entries, res.notes, res.section_order, doc_id="t", doc_name="T", doc_type="j", parser_used="x",
                     structurer_used="layout", full_text="As a supplement take the standard 1000 CP. Otherwise take 2000 CP.", page_count=1)
        assert d.currencies[0].starting_budget == 2000.0
        assert any("1000" in w and "2000" in w for w in d.parse_warnings)

    @pytest.mark.parametrize("sentence,amount", [
        ("You get a 400 CP stipend to spend in this section.", 400.0),
        ("You get 400 CP to spend in this section.", 400.0),
        ("Receive a stipend of 1,200 CP for this category.", 1200.0),
        ("You get the perks from your chosen Division for free and a 400 CP stipend to spend on any others.", 400.0),
    ])
    def test_stipend_is_detected_from_the_section_intro(self, sentence, amount):
        d = _assemble(f"# Items\n\n{sentence}\n\n**A (100 CP)** x")
        items = next(s for s in d.sections if s.title == "Items")
        assert items.stipend == amount and items.stipend_currency == ""      # same currency as the main budget

    def test_stipend_in_another_currency_is_kept(self):
        d = _assemble("# Items\n\nYou get a 50 WP stipend to spend in this section.\n\n**A (10 WP)** x")
        assert next(s for s in d.sections if s.title == "Items").stipend_currency == "WP"

    def test_no_stipend_when_none_is_mentioned(self):
        assert all(s.stipend == 0 for s in _assemble().sections)

    def test_unreadable_stipend_is_reported(self):
        d = _assemble("# Items\n\nA generous stipend applies here, spend it wisely.\n\n**A (100 CP)** x")
        assert any("stipend" in w and "could not be read" in w for w in d.parse_warnings)

    def test_budget_mentions_in_the_introduction_are_not_section_stipends(self):
        d = _assemble("# Introduction\n\nTake the standard 1000 CP.\n\n# Perks\n\n**A (100 CP)** x")
        assert all(s.stipend == 0 for s in d.sections)


# ── a synthetic PDF with the same conventions as real CYOAs ────────────────────

def make_cyoa_pdf(path):
    import fitz
    doc = fitz.open()
    page = doc.new_page(width=595, height=842)
    reg, bold = fitz.Font("helv"), fitz.Font("hebo")
    y = [60.0]

    def centered(text, size, is_bold, gap=30):
        font = bold if is_bold else reg
        tw = fitz.TextWriter(page.rect)
        tw.append(((595 - font.text_length(text, size)) / 2, y[0]), text, font=font, fontsize=size)
        tw.write_text(page)
        y[0] += gap

    def para(runs, gap=28):
        tw, x = fitz.TextWriter(page.rect), 72.0
        for text, is_bold in runs:
            tw.append((x, y[0]), text, font=bold if is_bold else reg, fontsize=10)
            x = tw.last_point.x
        tw.write_text(page)
        y[0] += gap

    centered("Test Jump", 22, True, 40)
    centered("Introduction", 13, True)
    para([("You begin with 1000 CP to spend.", False)])
    centered("Ranks", 13, True)
    para([("Squaddie:", True), (" The lowest rank.", False)], 20)
    para([("Officer:", True), (" Gives the orders.", False)])
    centered("Perks", 13, True)
    centered("Free", 11, False, 22)
    para([("Basic Training:", True), (" You finished basic.", False)])
    centered("100 CP Perks", 11, False, 22)
    para([("Quick Study (Free Squaddie)", True), (" You learn quickly.", False)], 20)
    para([("Command Voice (Discount Officer)", True), (" You are heard.", False)])
    centered("Drawbacks", 13, True)
    para([("Slow (100 CP Squaddie Only)", True), (" You are slow.", False)])
    doc.save(path)


@pytest.fixture(scope="module")
def synthetic_pdf(tmp_path_factory):
    p = tmp_path_factory.mktemp("pdf") / "synthetic.pdf"
    make_cyoa_pdf(str(p))
    return str(p)


class TestSyntheticPdfEndToEnd:
    def test_pymupdf_emits_layout_markers(self, synthetic_pdf):
        from app.parsers.base import get_parser
        marked = get_parser("pymupdf").parse(synthetic_pdf).pages[0].marked_text
        assert "# Perks" in marked and "## 100 CP Perks" in marked and "**Quick Study (Free Squaddie)**" in marked
        assert "% Test Jump" in marked

    def test_full_pipeline(self, synthetic_pdf):
        from app.parsers.base import get_parser
        from app.parsers.structuring.pipeline import structure_document
        raw = get_parser("pymupdf").parse(synthetic_pdf)
        d = structure_document(raw, "s", "Synthetic", "jumpchain", "pymupdf", structurer="layout")
        o = _opts(d)
        assert set(o) == {"Squaddie", "Officer", "Basic Training", "Quick Study", "Command Voice", "Slow"}
        assert d.currencies[0].starting_budget == 1000.0
        assert o["Quick Study"].cost == 100 and o["Quick Study"].discounts[0].applies_to == [o["Squaddie"].id]
        assert o["Slow"].is_drawback and o["Slow"].restricted_to == [o["Squaddie"].id]
        assert d.structurer_used == "layout" and d.parser_used == "pymupdf+layout"

    def test_auto_picks_layout(self, synthetic_pdf):
        from app.parsers.base import get_parser
        from app.parsers.structuring.pipeline import structure_document
        raw = get_parser("pymupdf").parse(synthetic_pdf)
        assert structure_document(raw, "s", "S", "jumpchain", "pymupdf").structurer_used == "layout"

    def test_zero_width_characters_are_removed(self, tmp_path):
        import fitz
        from app.parsers.base import get_parser
        p = tmp_path / "zw.pdf"
        d = fitz.open(); pg = d.new_page(); pg.insert_text((72, 100), "Hello\u200b World"); d.save(str(p))
        raw = get_parser("pymupdf").parse(str(p))
        assert "\u200b" not in raw.pages[0].raw_text and "\u200b" not in raw.pages[0].marked_text


# ── the real document (optional) ──────────────────────────────────────────────

REAL = os.environ.get("JUMP_SAMPLE_PDF", "")


@pytest.mark.skipif(not REAL or not os.path.exists(REAL), reason="set JUMP_SAMPLE_PDF to run")
class TestRealGenericMilitaryJump:
    @pytest.fixture(scope="class")
    def doc(self):
        from app.parsers.base import get_parser
        from app.parsers.structuring.pipeline import structure_document
        return structure_document(get_parser("pymupdf").parse(REAL), "gm", "GM", "jumpchain", "pymupdf", structurer="layout")

    def test_counts_match_the_document(self, doc):
        by = {s.title: s for s in doc.sections}
        sub = lambda s: {k: sum(1 for o in by[s].options if o.subsection == k) for k in {o.subsection for o in by[s].options}}
        assert doc.n_options() == 246
        assert sub("Perks") == {"Free": 9, "100 CP Perks": 14, "200 CP Perks": 14, "400 CP Perks": 14, "600 CP Perks": 14}
        assert len(by["Division Perks"].options) == 48
        assert [len(by[t].options) for t in ("Time", "Race", "Ranks", "Branch", "Division")] == [3, 3, 5, 5, 16]
        assert len(by["Transportation"].options) == 31 and len(by["Bases"].options) == 7
        assert sub("Items") == {"Free": 8, "CP Vampire Items": 18}
        assert [len(by[t].options) for t in ("Companions", "Scenarios", "Drawbacks")] == [3, 9, 25]
        assert doc.currencies[0].starting_budget == 2000.0

    def test_section_stipends_are_found(self, doc):
        found = {s.title: (s.stipend, s.stipend_currency) for s in doc.sections if s.stipend}
        assert found == {"Division Perks": (400.0, ""), "Transportation": (400.0, ""), "Bases": (400.0, ""), "Items": (400.0, "")}

    def test_meaning_of_a_few_options(self, doc):
        o = _opts(doc)
        ids = {x.id: x.title for s in doc.sections for x in s.options}
        assert o["Non-existent Hardware"].cost == 100 and o["Non-existent Hardware"].discounts[0].pct_off == 1.0
        assert [ids[i] for r in o["Exploits In Confusion"].discounts for i in r.applies_to] == ["Non-Com", "Officer"]
        assert [ids[i] for i in o["Army Proof"].restricted_to] == ["Squaddie"]
        assert [ids[i] for i in o["Jumper The Great"].restricted_to] == ["Ancient Warfare"]
        assert not any(len(x.title) > 60 for s in doc.sections for x in s.options)
        assert not any("\u200b" in x.description for s in doc.sections for x in s.options)
