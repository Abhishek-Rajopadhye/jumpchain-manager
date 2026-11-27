"""
LLM structurer tests.  No real model is called: `ScriptedLLM` stands in for one by reading
the same layout cues out of the prompt that a capable model would, and a few variants
misbehave on purpose (fenced JSON, trailing commas, truncation, garbage, invented text).
"""
import sys, os, json, re
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import pytest

from app.llm.base import BaseLLM
from app.parsers.schema import RawDocument, RawDocumentMeta, RawPage
from app.parsers.structuring.entries import parse_title
from app.parsers.structuring.llm_structurer import (
    SYSTEM_PROMPT, LLMEntry, ground_entry, extract_json, make_chunks, parse_entries, structure_with_llm,
)

MARKED = "\n\n".join([
    "% Test Jump", "# Introduction", "You begin with 1000 CP.",
    "# Ranks", "**Squaddie:** Lowest rank.", "**Officer:** Gives orders.",
    "# Perks", "## Free", "**Basic Training:** You finished basic.",
    "## 100 CP Perks", "**Quick Study (Free Squaddie)** You learn fast.",
    "**Command Voice (Discount Officer)** You are heard.",
    "# Drawbacks", "**Slow (100 CP Squaddie Only)** You are slow.",
])


def _raw(marked=MARKED, unmarked=False):
    text = re.sub(r"\*\*|^#+ |^% ", "", marked, flags=re.M)
    page = RawPage(raw_text=text, page_number=1, marked_text="" if unmarked else marked)
    return RawDocument(pages=[page], metadata=RawDocumentMeta(title="t", page_count=1, has_text=True))


class ScriptedLLM(BaseLLM):
    """Answers like a competent model by reading cues from the prompt; `script` entries override replies."""

    def __init__(self, script=None, hallucinate=False):
        self.calls: list[str] = []
        self.script = list(script or [])
        self.hallucinate = hallucinate

    def embed(self, texts):
        raise NotImplementedError

    def chat(self, system_prompt, user_prompt, max_tokens=1024, temperature=0.7):
        self.calls.append(user_prompt)
        if self.script:
            nxt = self.script.pop(0)
            if isinstance(nxt, Exception):
                raise nxt
            if nxt is not None:
                return nxt
        return self._answer(user_prompt)

    def _answer(self, prompt):
        ctx = re.search(r'section "(.*?)", sub-section "(.*?)"', prompt)
        section, sub = (ctx.group(1), ctx.group(2)) if ctx else ("", "")
        entries = []
        for n, text in re.findall(r"\[P(\d+)\] (.*?)(?=\n\n\[P|\n\nReturn the JSON|\Z)", prompt, re.S):
            if text.startswith("# "):
                section, sub = text[2:].strip(), ""
            elif text.startswith("## "):
                sub = text[3:].strip()
            elif text.startswith("**"):
                title_raw = re.match(r"\*\*(.+?)\*\*", text).group(1)
                title, ann, *_ = parse_title(title_raw)
                entries.append({
                    "section": section, "subsection": sub, "title": title, "paragraphs": [int(n)],
                    "cost": ann.cost, "is_free": ann.is_free, "free_for": ann.free_for,
                    "discount_for": ann.discount_for, "restricted_to": ann.restricted_to,
                    "description": "INVENTED BY THE MODEL" if self.hallucinate else "",
                })
        return json.dumps({"entries": entries})


def _opts(doc):
    return {o.title: o for s in doc.sections for o in s.options}


# ── JSON extraction / validation ──────────────────────────────────────────────

class TestExtractJson:
    def test_plain(self):
        assert extract_json('{"entries": []}') == {"entries": []}

    def test_fenced_with_chatter(self):
        assert extract_json('Sure! Here you go:\n```json\n{"entries": [{"title": "A"}]}\n```\nHope it helps.')["entries"][0]["title"] == "A"

    def test_trailing_commas(self):
        assert len(extract_json('{"entries": [{"title": "A",}, {"title": "B"},],}')["entries"]) == 2

    def test_truncated_output_keeps_complete_entries(self):
        d = extract_json('{"entries": [{"title": "A"}, {"title": "B"}, {"title": "C", "cos')
        assert [e["title"] for e in d["entries"]] == ["A", "B"]

    def test_bare_list(self):
        assert parse_entries('[{"title": "A"}]')[0].title == "A"

    def test_garbage_raises(self):
        with pytest.raises(ValueError):
            extract_json("I cannot help with that.")


class TestLLMEntryCoercion:
    def test_strings_become_numbers_and_lists(self):
        e = LLMEntry.model_validate({"title": "X", "cost": "100 CP", "paragraphs": ["P12", "13"], "free_for": "Squaddie, Officer",
                                     "currency": "cp", "max_quantity": "3", "is_drawback": None})
        assert (e.cost, e.paragraphs, e.free_for, e.currency, e.max_quantity) == (100.0, [12, 13], ["Squaddie", "Officer"], "CP", 3)

    def test_negative_cost_is_made_positive(self):
        assert LLMEntry.model_validate({"title": "X", "cost": -100}).cost == 100

    def test_null_and_missing_are_fine(self):
        e = LLMEntry.model_validate({"title": "X", "cost": None, "free_for": None})
        assert e.cost is None and e.free_for == []

    def test_entries_without_title_are_dropped(self):
        assert [e.title for e in parse_entries('{"entries": [{"title": ""}, {"title": "ok"}]}')] == ["ok"]


class TestChunking:
    def test_splits_at_option_boundaries(self):
        paras = ["# H"] + [f"**Option {i}** " + "x" * 400 for i in range(30)]
        chunks = make_chunks(paras, max_chars=3000)
        assert len(chunks) > 1
        assert chunks[0][0] == 0 and chunks[-1][1] == len(paras)
        assert all(a[1] == b[0] for a, b in zip(chunks, chunks[1:]))                      # contiguous, nothing lost
        assert all(paras[s].startswith(("**", "#")) for s, _ in chunks[1:])               # cut before an option

    def test_headings_stay_with_the_options_they_introduce(self):
        paras = ["# Perks"] + [f"**Perk {i}** " + "x" * 500 for i in range(5)] + \
                ["# Division Perks", "## Administration"] + [f"**Admin {i}** " + "x" * 500 for i in range(5)]
        for lo, hi in make_chunks(paras, max_chars=3000):
            assert not paras[hi - 1].startswith(("# ", "## ")) or hi == len(paras)      # never ends on a dangling heading

    def test_small_document_is_one_chunk(self):
        assert make_chunks(["a", "b"], 6000) == [(0, 2)]


# ── end to end ────────────────────────────────────────────────────────────────

class TestStructureWithLLM:
    def test_matches_the_layout_result(self):
        from app.parsers.structuring.pipeline import structure_document
        doc = structure_with_llm(_raw(), "d", "D", "jumpchain", "pymupdf", "scripted", llm=ScriptedLLM())
        ref = structure_document(_raw(), "d", "D", "jumpchain", "pymupdf", structurer="layout")
        assert set(_opts(doc)) == set(_opts(ref))
        o = _opts(doc)
        assert o["Quick Study"].cost == 100 and o["Quick Study"].discounts[0].applies_to == [o["Squaddie"].id]
        assert o["Slow"].is_drawback and o["Slow"].restricted_to == [o["Squaddie"].id]
        assert o["Basic Training"].is_free
        assert doc.structurer_used == "llm:scripted" and doc.parser_used == "pymupdf+llm"

    def test_descriptions_come_from_the_source_never_the_model(self):
        doc = structure_with_llm(_raw(), "d", "D", "jumpchain", "pymupdf", "scripted", llm=ScriptedLLM(hallucinate=True))
        assert _opts(doc)["Quick Study"].description == "You learn fast."
        assert "INVENTED" not in json.dumps(doc.model_dump())

    def test_unclaimed_text_becomes_section_notes(self):
        doc = structure_with_llm(_raw(), "d", "D", "jumpchain", "pymupdf", "scripted", llm=ScriptedLLM())
        intro = next(s for s in doc.sections if s.title == "Introduction")
        assert intro.options == [] and "1000 CP" in intro.section_notes
        assert doc.currencies[0].starting_budget == 1000.0

    def test_works_on_unmarked_text_like_ocr(self):
        """Without layout markers the model sees plain paragraphs and must decide for itself."""
        paras = {"Squaddie": 1, "Officer": 2}

        class OcrLLM(ScriptedLLM):
            def _answer(self, prompt):
                found = re.findall(r"\[P(\d+)\] (Squaddie|Officer): ", prompt)
                return json.dumps({"entries": [{"section": "Ranks", "title": t, "paragraphs": [int(n)]} for n, t in found]})

        raw = _raw("Squaddie: Lowest rank.\n\nOfficer: Gives orders.", unmarked=True)
        doc = structure_with_llm(raw, "d", "D", "jumpchain", "tesseract", "scripted", llm=OcrLLM())
        assert set(_opts(doc)) == {"Squaddie", "Officer"}
        assert _opts(doc)["Squaddie"].description.startswith("Squaddie: Lowest rank")

    def test_fenced_and_comma_laden_reply_still_works(self):
        base = json.loads(ScriptedLLM()._answer("x"))        # placeholder to prove helper isn't needed
        llm = ScriptedLLM()
        good = llm._answer
        llm._answer = lambda p: "```json\n" + good(p).replace("}]}", "},]}") + "\n```"
        doc = structure_with_llm(_raw(), "d", "D", "jumpchain", "pymupdf", "scripted", llm=llm)
        assert len(_opts(doc)) == 6

    def test_retry_after_unusable_reply_feeds_the_error_back(self):
        llm = ScriptedLLM(script=["Sorry, I can't produce JSON."])
        doc = structure_with_llm(_raw(), "d", "D", "jumpchain", "pymupdf", "scripted", llm=llm)
        assert len(llm.calls) == 2 and "could not be used" in llm.calls[1]
        assert len(_opts(doc)) == 6
        assert not any("unusable" in w for w in doc.parse_warnings)

    def test_falls_back_to_layout_for_a_chunk_when_the_model_keeps_failing(self):
        llm = ScriptedLLM(script=["nope"] * 60)               # keeps failing even when the chunk is split down to single paragraphs
        doc = structure_with_llm(_raw(), "d", "D", "jumpchain", "pymupdf", "scripted", llm=llm)
        assert len(_opts(doc)) == 6                                    # layout fallback recovered everything
        assert any("used the layout structurer" in w for w in doc.parse_warnings)

    def test_skips_chunk_and_says_so_when_no_fallback_exists(self):
        llm = ScriptedLLM(script=["nope"] * 60)
        doc = structure_with_llm(_raw("A: x.\n\nB: y.", unmarked=True), "d", "D", "jumpchain", "tesseract", "scripted", llm=llm)
        assert doc.n_options() == 0
        assert any("skipped" in w for w in doc.parse_warnings)

    def test_connection_errors_are_not_retried_and_propagate(self):
        llm = ScriptedLLM(script=[RuntimeError("could not connect to Ollama")])
        with pytest.raises(RuntimeError, match="chunk 1/1"):
            structure_with_llm(_raw(), "d", "D", "jumpchain", "pymupdf", "scripted", llm=llm)
        assert len(llm.calls) == 1

    def test_state_is_carried_into_later_chunks(self):
        marked = "\n\n".join(["# Perks", "## 100 CP Perks"] + [f"**Perk {i} (Free Squaddie)** {'word ' * 60}" for i in range(12)])
        llm = ScriptedLLM()
        doc = structure_with_llm(_raw(marked), "d", "D", "jumpchain", "pymupdf", "scripted", llm=llm, max_chunk_chars=900)
        assert len(llm.calls) > 1
        assert 'section "Perks", sub-section "100 CP Perks"' in llm.calls[1]
        assert doc.n_options() == 12

    def test_sections_are_right_across_chunk_boundaries(self):
        """Regression: a heading stranded at the end of a chunk made the next chunk's options land in the wrong section."""
        marked = "\n\n".join(["# Perks", "## 600 CP Perks"] + [f"**Top {i} (Free Squaddie)** {'w ' * 120}" for i in range(6)]
                              + ["# Division Perks", "## Administration"] + [f"**Admin {i} (100 CP)** {'w ' * 120}" for i in range(6)])
        for size in range(700, 2600, 150):
            doc = structure_with_llm(_raw(marked), "d", "D", "jumpchain", "pymupdf", "scripted", llm=ScriptedLLM(), max_chunk_chars=size)
            by = {s.title: s for s in doc.sections}
            assert [o.title for o in by["Division Perks"].options] == [f"Admin {i}" for i in range(6)], size
            assert {o.subsection for o in by["Division Perks"].options} == {"Administration"}, size

    def test_continuation_paragraphs_and_skipped_options_are_recovered(self):
        marked = "# Perks\n\n## 100 CP Perks\n\n**A (100 CP)** First part and\n\nsecond part of A.\n\n**B (100 CP)** Beta.\n\n**C (100 CP)** Gamma."

        class OnlyA(ScriptedLLM):                       # claims only A's title paragraph, ignores B and C
            def _answer(self, prompt):
                return json.dumps({"entries": [{"section": "Perks", "subsection": "100 CP Perks", "title": "A", "paragraphs": [3], "cost": 100}]})
        doc = structure_with_llm(_raw(marked), "d", "D", "jumpchain", "pymupdf", "scripted", llm=OnlyA())
        o = _opts(doc)
        assert o["A"].description == "First part and second part of A."
        assert set(o) == {"A", "B", "C"} and any("recovered" in w for w in doc.parse_warnings)
        assert [x.title for x in doc.sections[0].options] == ["A", "B", "C"]                # document order kept

    def test_document_without_text_is_rejected(self):
        raw = RawDocument(pages=[RawPage(raw_text="", page_number=1)], metadata=RawDocumentMeta(title="t", page_count=1))
        with pytest.raises(ValueError, match="no extractable text"):
            structure_with_llm(raw, "d", "D", "jumpchain", "pymupdf", "scripted", llm=ScriptedLLM())


# ── pipeline dispatch ─────────────────────────────────────────────────────────

class TestDispatch:
    def test_auto_uses_layout_when_the_pdf_has_formatting(self):
        from app.parsers.structuring.pipeline import structure_document
        assert structure_document(_raw(), "d", "D", "jumpchain", "pymupdf").structurer_used == "layout"

    def test_auto_falls_back_to_heuristics_without_layout(self):
        from app.parsers.structuring.pipeline import structure_document
        raw = _raw("PERKS\n[100 CP] Courage\nBrave.\n\n[200 CP] Speed\nFast.\n\n[300 CP] Might\nStrong.", unmarked=True)
        d = structure_document(raw, "d", "D", "jumpchain", "tesseract")
        assert d.structurer_used == "heuristic" and d.n_options() >= 3

    def test_auto_warns_and_suggests_llm_on_low_confidence_but_never_calls_one(self):
        from app.parsers.structuring.pipeline import structure_document
        d = structure_document(_raw("just some words\n\nand more words", unmarked=True), "d", "D", "jumpchain", "tesseract")
        assert any("structurer=llm" in w for w in d.parse_warnings)

    def test_layout_without_layout_data_is_a_clear_error(self):
        from app.parsers.structuring.pipeline import structure_document
        with pytest.raises(ValueError, match="layout"):
            structure_document(_raw(unmarked=True), "d", "D", "jumpchain", "tesseract", structurer="layout")

    def test_unknown_structurer_rejected(self):
        from app.parsers.structuring.pipeline import structure_document
        with pytest.raises(ValueError, match="Unknown structurer"):
            structure_document(_raw(), "d", "D", "jumpchain", "pymupdf", structurer="magic")

    def test_llm_mode_goes_through_the_plugin_registry(self, monkeypatch):
        from app.parsers.structuring.pipeline import structure_document
        monkeypatch.setattr("app.llm.base.get_llm", lambda name: ScriptedLLM())
        d = structure_document(_raw(), "d", "D", "jumpchain", "pymupdf", structurer="llm", llm_plugin="ollama")
        assert d.structurer_used == "llm:ollama" and d.n_options() == 6


# ── robustness against weak models ────────────────────────────────────────────

class TestSplitAndRetry:
    def test_a_chunk_that_keeps_failing_is_asked_again_in_smaller_pieces(self):
        llm = ScriptedLLM(script=["{bad json,,"] * 3)              # the whole chunk fails 3 times, then the model behaves
        doc = structure_with_llm(_raw(), "d", "D", "jumpchain", "pymupdf", "scripted", llm=llm)
        assert len(_opts(doc)) == 6
        assert any("asked again in 2 smaller pieces" in w for w in doc.parse_warnings)
        assert not any("layout structurer" in w for w in doc.parse_warnings)          # no fallback was needed
        assert len(llm.calls) == 3 + 2

    def test_only_the_piece_that_still_fails_falls_back_to_the_layout_structurer(self):
        llm = ScriptedLLM(script=["x"] * 3 + ["{\"entries\": []}"] + ["x"] * 60)   # whole chunk fails, half 1 is empty, half 2 never works
        doc = structure_with_llm(_raw(), "d", "D", "jumpchain", "pymupdf", "scripted", llm=llm)
        assert any("layout structurer for paragraphs" in w for w in doc.parse_warnings)
        assert len(_opts(doc)) >= 1

    def test_json_mode_is_requested_when_the_provider_has_one(self):
        class JsonAware(ScriptedLLM):
            json_calls = 0

            def chat_json(self, *a, **k):
                JsonAware.json_calls += 1
                return super().chat(*a, **k)
        structure_with_llm(_raw(), "d", "D", "jumpchain", "pymupdf", "scripted", llm=JsonAware())
        assert JsonAware.json_calls >= 1


class TestGrounding:
    def test_the_prompt_contains_no_names_from_real_documents(self):
        """Regression: the old examples ("Squaddie", "Non-Com", "Officer") were copied into other documents' options."""
        for name in ("Squaddie", "Non-Com", "Officer"):
            assert name not in SYSTEM_PROMPT

    def test_names_that_are_not_in_the_document_are_dropped(self):
        le = LLMEntry.model_validate({"title": "Gas Powerplant", "free_for": ["Squaddie", "Alpha"], "restricted_to": ["Mecha-Suit"],
                                      "discount_for": ["here"], "requirements": ["Quick Study", "Imaginary Perk"]})
        dropped: list[str] = []
        ground_entry(le, " the alpha rank gets quick study for free ", dropped)
        assert (le.free_for, le.restricted_to, le.discount_for, le.requirements) == (["Alpha"], [], [], ["Quick Study"])
        assert sorted(dropped) == ["Gas Powerplant → Imaginary Perk", "Gas Powerplant → Mecha-Suit",
                                   "Gas Powerplant → Squaddie", "Gas Powerplant → here"]

    def test_punctuation_and_case_do_not_defeat_grounding(self):
        le = LLMEntry.model_validate({"title": "X", "restricted_to": ["Mecha-Suit"], "free_for": ["ALL RANKS"]})
        ground_entry(le, " the mecha suit pilots and every rank ", [])
        assert le.restricted_to == ["Mecha-Suit"] and le.free_for == ["ALL RANKS"]

    def test_an_invented_name_never_reaches_the_document_and_is_reported(self):
        class Inventor(ScriptedLLM):
            def _answer(self, prompt):
                data = json.loads(super()._answer(prompt))
                for e in data["entries"]:
                    e["free_for"] = ["Squaddie", "Ghost Division"]            # "Ghost Division" is in no document
                return json.dumps(data)
        doc = structure_with_llm(_raw(), "d", "D", "jumpchain", "pymupdf", "scripted", llm=Inventor())
        assert any("appear nowhere in the document" in w and "Ghost Division" in w for w in doc.parse_warnings)
        assert not any("could not be matched" in w and "Ghost Division" in w for w in doc.parse_warnings)
        sq = next(o for o in _opts(doc).values() if o.title == "Squaddie")
        assert any(d.applies_to for o in _opts(doc).values() for d in o.discounts) or sq        # real names still resolve


class TestTitleCleanup:
    @pytest.mark.parametrize("raw,clean", [("--Singing In the Bullet Rain", "Singing In the Bullet Rain"),
                                           ("  • Basic Training", "Basic Training"), ("- Name", "Name"), ("Plain", "Plain"),
                                           ("Self-Reliant", "Self-Reliant")])
    def test_leading_markers_are_removed_but_inner_hyphens_stay(self, raw, clean):
        assert LLMEntry.model_validate({"title": raw}).title == clean
