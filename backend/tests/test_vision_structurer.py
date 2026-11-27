"""
Image-only documents: page images -> vision model -> options.  No live model: `ScriptedVision` replays golden
readings of the three sample CYOAs (see golden_vision.py).  Set JUMP_IMAGE_PDFS to the folder holding the real
sample PDFs to also run the checks against them.
"""
import sys, os, io, json
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import fitz
import pytest
from PIL import Image

from app.engine.rule_engine import RuleEngine, SessionSnapshot
from app.parsers.base import get_parser
from app.parsers.structuring.pipeline import IMAGE_ONLY_MESSAGE, structure_document
from app.parsers.structuring.vision_structurer import (
    MAX_SIDE, page_images, parse_vision_reply, structure_with_vision,
)
from .golden_vision import GOLDEN, ScriptedVision, bodymod_pages, pokemon_pages


# ── helpers ───────────────────────────────────────────────────────────────────

def make_image_pdf(path, pages, size=(900, 1000), fmt="JPEG"):
    """An image-only PDF: every page is one full-page picture and there is no text layer at all."""
    doc = fitz.open()
    for i in range(pages):
        buf = io.BytesIO()
        Image.new("RGB", size, (30 * (i % 8), 120, 200)).save(buf, fmt)
        page = doc.new_page(width=size[0], height=size[1])
        page.insert_image(page.rect, stream=buf.getvalue())
    doc.save(str(path))
    return str(path)


def parsed(path, key, **kw):
    raw = get_parser("pymupdf").parse(path)
    llm = ScriptedVision(GOLDEN[key]())
    return structure_with_vision(raw, "d", key, "jumpchain", "pymupdf", "scripted", llm=llm, **kw), llm, raw


def by_title(doc):
    return {o.title: o for s in doc.sections for o in s.options}


def sec(doc, title):
    return next(s for s in doc.sections if s.title == title)


@pytest.fixture
def pdfs(tmp_path):
    return {k: make_image_pdf(tmp_path / f"{k}.pdf", len(GOLDEN[k]())) for k in GOLDEN}


# ── page images ───────────────────────────────────────────────────────────────

class TestPageImages:
    def test_image_only_pdf_has_no_text(self, pdfs):
        raw = get_parser("pymupdf").parse(pdfs["pokemon"])
        assert not raw.metadata.has_text and raw.metadata.has_images and raw.source_path == pdfs["pokemon"]

    def test_uses_the_original_embedded_image_untouched(self, pdfs):
        raw = get_parser("pymupdf").parse(pdfs["warehouse"])
        doc = fitz.open(pdfs["warehouse"])
        originals = [doc.extract_image(p.get_images(full=True)[0][0])["image"] for p in doc]
        got = [img for _, img in page_images(raw)]
        assert [g.data for g in got] == originals and {g.mime_type for g in got} == {"image/jpeg"}

    def test_oversized_images_are_scaled_down(self, tmp_path):
        p = make_image_pdf(tmp_path / "big.pdf", 1, size=(4000, 5000))
        (_, img), = list(page_images(get_parser("pymupdf").parse(p)))
        assert max(Image.open(io.BytesIO(img.data)).size) <= MAX_SIDE

    def test_png_pages_keep_their_format(self, tmp_path):
        p = make_image_pdf(tmp_path / "png.pdf", 1, fmt="PNG")
        (_, img), = list(page_images(get_parser("pymupdf").parse(p)))
        assert img.mime_type == "image/png"

    def test_text_pages_are_rendered(self, tmp_path):
        d = fitz.open(); pg = d.new_page(); pg.insert_text((72, 100), "hello"); d.save(str(tmp_path / "t.pdf"))
        (_, img), = list(page_images(get_parser("pymupdf").parse(str(tmp_path / "t.pdf"))))
        assert img.mime_type == "image/jpeg" and Image.open(io.BytesIO(img.data)).size[0] > 800


# ── the golden documents ──────────────────────────────────────────────────────

class TestPokemonTrainer:
    @pytest.fixture(scope="class")
    @classmethod
    def doc(cls, tmp_path_factory):
        p = make_image_pdf(tmp_path_factory.mktemp("p") / "pokemon.pdf", 7)
        return parsed(p, "pokemon")[0]

    def test_counts_and_budget(self, doc):
        assert {s.title: len(s.options) for s in doc.sections if s.options} == {
            "Region": 8, "Identity": 7, "Starter": 9, "Skills & Abilities": 13, "Gear": 24, "Flaws & Future": 9}
        assert doc.currencies[0].name == "CP" and doc.currencies[0].starting_budget == 1000
        assert doc.structurer_used == "vision:scripted" and doc.parser_used == "pymupdf+vision"

    def test_section_types(self, doc):
        assert {s.title: s.type for s in doc.sections if s.options} == {
            "Region": "origins", "Identity": "origins", "Starter": "general", "Skills & Abilities": "perks",
            "Gear": "items", "Flaws & Future": "drawbacks"}

    def test_identity_discounts_resolve_to_the_identity_options(self, doc):
        o = by_title(doc)
        free = o["Physical Fitness"].discounts[0]
        assert (free.pct_off, free.applies_to) == (1.0, [o["Small Town"].id])
        half = o["Combat Training"].discounts[0]
        assert (half.pct_off, half.applies_to) == (0.5, [o["Drop In"].id])
        assert not any("could not be matched" in w for w in doc.parse_warnings)

    def test_flaws_give_points(self, doc):
        flaws = sec(doc, "Flaws & Future").options
        assert all(o.is_drawback for o in flaws) and sorted(o.cost for o in flaws) == [100] * 3 + [200] * 3 + [300] * 3

    def test_moneybags_gear(self, doc):
        o = by_title(doc)
        assert o["Bicycle"].discounts[0].pct_off == 1.0 and o["Helicopter"].discounts[0].pct_off == 0.5
        assert o["Helicopter"].cost == 400 and o["50K Pokedollars"].cost_note == "400K free for Moneybags"

    def test_region_choice_costs_100_and_free_pick_is_free(self, doc):
        o = by_title(doc)
        assert o["Kanto"].cost == 100 and o["Kanto"].cost_note == "free if rolled"
        assert o["Free Pick"].is_free

    def test_rule_text_becomes_section_notes(self, doc):
        assert "50% off" in sec(doc, "Skills & Abilities").section_notes
        assert "two flaws" in sec(doc, "Flaws & Future").section_notes

    def test_playing_it_through_the_rule_engine(self, doc):
        o, eng = by_title(doc), RuleEngine(doc)

        def price(title, *picked):
            ids = {o[t].id for t in picked}
            s = SessionSnapshot(session_id="s", character_id="c", doc_id="d", status="in_progress", selected_option_ids=ids,
                                currency_available={"CP": 1000.0}, origin_option_ids=ids)
            r = eng.validate_add(o[title].id, s)
            assert r.ok, r.error
            return r.effective_cost
        assert price("Physical Fitness") == 100                      # nobody's discount yet
        assert price("Physical Fitness", "Small Town") == 0          # free for Small Town
        assert price("Aura", "Small Town") == 300                    # 600, half price
        assert price("Aura", "Hermit") == 600                        # Hermit gets a different discount
        assert price("Helicopter", "Moneybags") == 200


class TestWarehouse:
    @pytest.fixture(scope="class")
    @classmethod
    def doc(cls, tmp_path_factory):
        return parsed(make_image_pdf(tmp_path_factory.mktemp("w") / "w.pdf", 3), "warehouse")[0]

    def test_counts_and_budget(self, doc):
        assert {s.title: len(s.options) for s in doc.sections if s.options} == {"Utilities": 6, "Structures": 6, "Miscellaneous": 8}
        assert doc.currencies[0].starting_budget == 100

    def test_prices_requirements_and_limits(self, doc):
        o = by_title(doc)
        assert o["Local Net"].cost == 30 and o["Shelving"].is_free
        assert o["Link"].requirements == [o["Portal"].id]
        assert o["Free Space"].quantity.max == 1

    def test_link_is_locked_until_portal_is_picked(self, doc):
        o, eng = by_title(doc), RuleEngine(doc)
        s = SessionSnapshot(session_id="s", character_id="c", doc_id="d", status="in_progress", selected_option_ids=set(),
                            currency_available={"CP": 100.0})
        assert "requires" in eng.validate_add(o["Link"].id, s).error.lower()
        s.selected_option_ids = {o["Portal"].id}
        assert eng.validate_add(o["Link"].id, s).ok


class TestBodyMod:
    @pytest.fixture(scope="class")
    @classmethod
    def doc(cls, tmp_path_factory):
        return parsed(make_image_pdf(tmp_path_factory.mktemp("b") / "b.pdf", 3), "bodymod")[0]

    def test_counts_and_budget(self, doc):
        assert {s.title: len(s.options) for s in doc.sections if s.options} == {"Build": 3, "Body Type": 4, "Stats": 28, "Perks": 8}
        assert doc.currencies[0].starting_budget == 600

    def test_stat_levels_must_be_bought_in_order(self, doc):
        o, eng = by_title(doc), RuleEngine(doc)
        assert o["Strength 3"].requirements == [o["Strength 2"].id] and o["Strength 1"].requirements == []

        def snap(*titles):
            return SessionSnapshot(session_id="s", character_id="c", doc_id="d", status="in_progress",
                                   selected_option_ids={o[t].id for t in titles}, currency_available={"CP": 600.0})
        assert not eng.validate_add(o["Strength 2"].id, snap()).ok
        assert eng.validate_add(o["Strength 2"].id, snap("Strength 1")).ok
        # taking Strength 1 away while Strength 2 depends on it is refused
        assert not eng.validate_remove(o["Strength 1"].id, snap("Strength 1", "Strength 2")).ok

    def test_purchase_limits_and_types(self, doc):
        o = by_title(doc)
        assert o["Height"].quantity.max == 2 and o["Winged"].quantity.max == 1 and o["Evercleansed"].cost == 100
        assert [s.type for s in doc.sections if s.title in ("Build", "Body Type", "Stats", "Perks")] == ["origins", "origins", "perks", "perks"]

    def test_stat_levels_group_under_their_stat(self, doc):
        assert {o.subsection for o in sec(doc, "Stats").options} == {"Strength", "Endurance", "Speed", "Dexterity", "Appeal", "Shape", "Sense"}


# ── what the model is asked, and how it can misbehave ─────────────────────────

class TestPromptsAndPlumbing:
    def test_every_page_is_sent_as_an_image_in_json_mode(self, pdfs):
        doc, llm, raw = parsed(pdfs["bodymod"], "bodymod")
        assert [c["page"] for c in llm.calls] == [1, 2, 3]
        assert all(c["json"] and len(c["images"]) == 1 and c["images"][0].data[:2] == b"\xff\xd8" for c in llm.calls)
        assert "+100CP" in llm.calls[0]["system"] and "CAN BE BOUGHT TWICE" in llm.calls[0]["system"]

    def test_context_is_carried_from_page_to_page(self, pdfs):
        _, llm, _ = parsed(pdfs["pokemon"], "pokemon")
        assert 'previous page ended in section "Identity"' in llm.calls[3]["prompt"]        # page 4 follows the Identity page
        assert '"Region", "Identity"' in llm.calls[4]["prompt"]                              # sections seen so far

    def test_unusable_reply_is_retried_with_the_error(self, pdfs):
        raw = get_parser("pymupdf").parse(pdfs["warehouse"])
        llm = ScriptedVision(warehouse := GOLDEN["warehouse"](), behaviours=[None, "I can't read that image.", None])
        doc = structure_with_vision(raw, "d", "w", "jumpchain", "pymupdf", "scripted", llm=llm)
        assert len(llm.calls) == 4 and "could not be used" in llm.calls[2]["prompt"]
        assert doc.n_options() == 20 and not any("skipped" in w for w in doc.parse_warnings)

    def test_a_page_the_model_cannot_read_is_skipped_and_reported(self, pdfs):
        raw = get_parser("pymupdf").parse(pdfs["warehouse"])
        llm = ScriptedVision(GOLDEN["warehouse"](), behaviours=[None, None, "no", "no", "no"])
        doc = structure_with_vision(raw, "d", "w", "jumpchain", "pymupdf", "scripted", llm=llm)
        assert doc.n_options() == 0 and any("Page 3 was skipped" in w for w in doc.parse_warnings)

    def test_connection_failures_stop_with_the_page_number(self, pdfs):
        raw = get_parser("pymupdf").parse(pdfs["warehouse"])
        llm = ScriptedVision(GOLDEN["warehouse"](), behaviours=[None, RuntimeError("quota exceeded")])
        with pytest.raises(RuntimeError, match=r"page 2/3.*quota exceeded"):
            structure_with_vision(raw, "d", "w", "jumpchain", "pymupdf", "scripted", llm=llm)

    def test_a_provider_without_vision_is_rejected_clearly(self, pdfs):
        class TextOnly(ScriptedVision):
            def supports_vision(self):
                return False
        raw = get_parser("pymupdf").parse(pdfs["warehouse"])
        with pytest.raises(ValueError, match="cannot read images"):
            structure_with_vision(raw, "d", "w", "jumpchain", "pymupdf", "claude", llm=TextOnly([]))

    def test_several_budgets_use_the_largest_and_say_so(self, pdfs):
        pages = [{"budget": {"amount": 100, "currency": "CP"}, "notes": [], "entries": []},
                 {"budget": {"amount": "1,000", "currency": "cp"}, "notes": [], "entries": [{"section": "Perks", "title": "A", "cost": 10}]}, {}]
        raw = get_parser("pymupdf").parse(pdfs["warehouse"])
        doc = structure_with_vision(raw, "d", "w", "jumpchain", "pymupdf", "scripted", llm=ScriptedVision(pages))
        assert doc.currencies[0].starting_budget == 1000 and any("Several budgets" in w for w in doc.parse_warnings)

    def test_stipend_sentences_in_notes_are_picked_up(self, pdfs):
        pages = [{"entries": [{"section": "Items", "title": "Sword", "cost": 100}],
                  "notes": [{"section": "Items", "text": "You get a 400 CP stipend to spend in this section."}]}, {}, {}]
        raw = get_parser("pymupdf").parse(pdfs["warehouse"])
        doc = structure_with_vision(raw, "d", "w", "jumpchain", "pymupdf", "scripted", llm=ScriptedVision(pages))
        assert sec(doc, "Items").stipend == 400


class TestReplyParsing:
    def test_fenced_json_with_chatter(self):
        r = parse_vision_reply('Here you go:\n```json\n{"budget": null, "notes": [], "entries": [{"title": "A", "cost": "50 CP"}]}\n```')
        assert r.entries[0].title == "A" and r.entries[0].cost == 50

    def test_bare_list_of_entries(self):
        assert parse_vision_reply('[{"title": "A"}, {"title": "B"}]').entries[1].title == "B"

    def test_malformed_entries_are_dropped_not_fatal(self):
        r = parse_vision_reply(json.dumps({"entries": [{"title": "Good", "cost": 5}, {"title": "", "cost": 1}, "garbage", {"cost": 3}]}))
        assert [e.title for e in r.entries] == ["Good"]

    def test_only_junk_entries_is_an_error(self):
        with pytest.raises(ValueError, match="no valid entries"):
            parse_vision_reply('{"entries": ["x", 5]}')

    def test_empty_page(self):
        r = parse_vision_reply('{"budget": null, "notes": [], "entries": []}')
        assert r.entries == [] and r.budget is None

    def test_budget_variants(self):
        assert parse_vision_reply('{"budget": {"amount": "+1000", "currency": "choice points"}}').budget.amount == 1000
        assert parse_vision_reply('{"budget": {"amount": null}}').budget is None


# ── dispatch ──────────────────────────────────────────────────────────────────

class TestDispatch:
    def test_text_based_modes_explain_what_to_do_for_image_only_pdfs(self, pdfs):
        raw = get_parser("pymupdf").parse(pdfs["pokemon"])
        for mode in ("auto", "layout", "heuristic"):
            with pytest.raises(ValueError, match="only images"):
                structure_document(raw, "d", "D", "jumpchain", "pymupdf", structurer=mode)
        assert "AI vision" in IMAGE_ONLY_MESSAGE

    def test_vision_mode_goes_through_the_plugin_registry(self, pdfs, monkeypatch):
        monkeypatch.setattr("app.llm.base.get_llm", lambda name: ScriptedVision(GOLDEN["bodymod"]()))
        raw = get_parser("pymupdf").parse(pdfs["bodymod"])
        d = structure_document(raw, "d", "D", "jumpchain", "pymupdf", structurer="vision", llm_plugin="gemini")
        assert d.structurer_used == "vision:gemini" and d.n_options() == 43

    def test_llm_mode_on_an_image_only_pdf_points_to_vision(self, pdfs):
        raw = get_parser("pymupdf").parse(pdfs["pokemon"])
        with pytest.raises(ValueError, match="structurer=vision"):
            structure_document(raw, "d", "D", "jumpchain", "pymupdf", structurer="llm", llm_plugin="ollama")

    def test_ordinary_text_pdfs_are_unaffected(self, tmp_path):
        from .test_layout_structuring import make_cyoa_pdf
        p = tmp_path / "text.pdf"; make_cyoa_pdf(str(p))
        raw = get_parser("pymupdf").parse(str(p))
        assert structure_document(raw, "d", "D", "jumpchain", "pymupdf").structurer_used == "layout"


# ── the real sample PDFs (optional) ───────────────────────────────────────────

REAL = os.environ.get("JUMP_IMAGE_PDFS", "")
real_pdfs = {"pokemon": "Pokemon_JumpChain.pdf", "warehouse": "Jumpchain_Warehouse.pdf", "bodymod": "Jumpchain_Body_Mod.pdf"}


@pytest.mark.skipif(not REAL or not os.path.isdir(REAL), reason="set JUMP_IMAGE_PDFS to the folder with the sample PDFs")
class TestRealImageDocuments:
    @pytest.mark.parametrize("key,pages,count", [("pokemon", 7, 70), ("warehouse", 3, 20), ("bodymod", 3, 43)])
    def test_whole_pipeline(self, key, pages, count):
        path = os.path.join(REAL, real_pdfs[key])
        raw = get_parser("pymupdf").parse(path)
        assert len(raw.pages) == pages and not raw.metadata.has_text            # genuinely image-only
        doc = fitz.open(path)
        originals = [doc.extract_image(p.get_images(full=True)[0][0])["image"] for p in doc]
        llm = ScriptedVision(GOLDEN[key]())
        result = structure_with_vision(raw, "d", key, "jumpchain", "pymupdf", "scripted", llm=llm)
        assert [c["images"][0].data for c in llm.calls] == originals             # the model gets the exact page images
        assert result.n_options() == count
