"""
Phase 3 tests — Rule Engine.

Tests the full rule validation matrix:
  - budget enforcement
  - requirement chains
  - incompatibility guards
  - quantity caps
  - discount resolution
  - drawback refunds
  - remove-with-dependents guard
  - session state enforcement
  - option_states output

Run with:  pytest tests/test_rule_engine.py -v
"""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import pytest
from app.engine.rule_engine import RuleEngine, SessionSnapshot
from app.parsers.schema import (
    CurrencyDef, DiscountRule, ParsedDocument,
    ParsedOption, ParsedSection, QuantityRule,
)


# ── Fixtures ──────────────────────────────────────────────────────────────────

def _opt(id, title, cost=100, currency="CP", is_free=False, is_drawback=False,
         requirements=None, incompatibilities=None, discounts=None, quantity=None):
    return ParsedOption(
        id=id, title=title, cost=cost, currency=currency,
        is_free=is_free, is_drawback=is_drawback,
        requirements=requirements or [],
        incompatibilities=incompatibilities or [],
        discounts=discounts or [],
        quantity=quantity,
    )


def _make_doc(sections=None, currencies=None) -> ParsedDocument:
    return ParsedDocument(
        id="doc001",
        name="Test Jump",
        doc_type="jumpchain",
        parser_used="test",
        currencies=currencies or [CurrencyDef(name="CP", starting_budget=1000.0)],
        sections=sections or [],
    )


def _snap(selected=None, available=None, origin=None, status="in_progress"):
    return SessionSnapshot(
        session_id="sess001",
        character_id="char001",
        doc_id="doc001",
        status=status,
        selected_option_ids=set(selected or []),
        currency_available=available or {"CP": 1000.0},
        origin_option_id=origin,
    )


@pytest.fixture
def basic_doc():
    origins = ParsedSection(
        id="s_origins", title="Origins", type="origins",
        options=[
            _opt("origin_dropin",  "Drop-In",  cost=0,   is_free=True),
            _opt("origin_hero",    "Hero",      cost=0,   is_free=True),
        ],
    )
    perks = ParsedSection(
        id="s_perks", title="Perks", type="perks",
        options=[
            _opt("perk_basic",    "Basic Training",     cost=100),
            _opt("perk_advanced", "Advanced Technique", cost=200,
                 requirements=["perk_basic"]),
            _opt("perk_hero_disc","Hero Exclusive",     cost=200,
                 discounts=[DiscountRule(condition="Hero", pct_off=0.5)]),
            _opt("perk_multi",    "Multi-Perk",         cost=50,
                 quantity=QuantityRule(min=1, max=3)),
        ],
    )
    items = ParsedSection(
        id="s_items", title="Items", type="items",
        options=[
            _opt("item_sword",   "Magic Sword",  cost=150),
            _opt("item_shield",  "Magic Shield", cost=150,
                 incompatibilities=["item_sword"]),
        ],
    )
    drawbacks = ParsedSection(
        id="s_drawbacks", title="Drawbacks", type="drawbacks",
        options=[
            _opt("draw_nemesis", "Nemesis", cost=200, is_drawback=True),
        ],
    )
    return _make_doc(
        sections=[origins, perks, items, drawbacks],
        currencies=[CurrencyDef(name="CP", starting_budget=1000.0)],
    )


# ── Tests: session state ──────────────────────────────────────────────────────

class TestSessionState:

    def test_closed_session_blocks_add(self, basic_doc):
        engine = RuleEngine(basic_doc)
        snap = _snap(status="completed")
        result = engine.validate_add("perk_basic", snap)
        assert not result.ok
        assert "not open" in result.error

    def test_closed_session_blocks_remove(self, basic_doc):
        engine = RuleEngine(basic_doc)
        snap = _snap(selected=["perk_basic"], status="completed")
        result = engine.validate_remove("perk_basic", snap)
        assert not result.ok


# ── Tests: basic add/remove ───────────────────────────────────────────────────

class TestBasicAddRemove:

    def test_add_affordable_option(self, basic_doc):
        engine = RuleEngine(basic_doc)
        snap = _snap(available={"CP": 1000.0})
        result = engine.validate_add("perk_basic", snap)
        assert result.ok
        assert result.effective_cost == 100.0

    def test_add_free_option(self, basic_doc):
        engine = RuleEngine(basic_doc)
        snap = _snap(available={"CP": 0.0})
        result = engine.validate_add("origin_dropin", snap)
        assert result.ok
        assert result.effective_cost == 0.0

    def test_remove_selected_option(self, basic_doc):
        engine = RuleEngine(basic_doc)
        snap = _snap(selected=["perk_basic"])
        result = engine.validate_remove("perk_basic", snap)
        assert result.ok

    def test_remove_unselected_option_fails(self, basic_doc):
        engine = RuleEngine(basic_doc)
        snap = _snap()
        result = engine.validate_remove("perk_basic", snap)
        assert not result.ok
        assert "not currently selected" in result.error

    def test_add_nonexistent_option_fails(self, basic_doc):
        engine = RuleEngine(basic_doc)
        snap = _snap()
        result = engine.validate_add("nonexistent_id", snap)
        assert not result.ok
        assert "not found" in result.error


# ── Tests: budget enforcement ─────────────────────────────────────────────────

class TestBudget:

    def test_insufficient_funds_blocked(self, basic_doc):
        engine = RuleEngine(basic_doc)
        snap = _snap(available={"CP": 50.0})
        result = engine.validate_add("perk_basic", snap)
        assert not result.ok
        assert "Insufficient" in result.error

    def test_exact_funds_allowed(self, basic_doc):
        engine = RuleEngine(basic_doc)
        snap = _snap(available={"CP": 100.0})
        result = engine.validate_add("perk_basic", snap)
        assert result.ok

    def test_drawback_ignores_budget(self, basic_doc):
        engine = RuleEngine(basic_doc)
        snap = _snap(available={"CP": 0.0})
        result = engine.validate_add("draw_nemesis", snap)
        assert result.ok

    def test_already_selected_does_not_recheck_budget(self, basic_doc):
        engine = RuleEngine(basic_doc)
        # perk_basic already selected — can remove even with 0 funds
        snap = _snap(selected=["perk_basic"], available={"CP": 0.0})
        result = engine.validate_remove("perk_basic", snap)
        assert result.ok


# ── Tests: requirements ───────────────────────────────────────────────────────

class TestRequirements:

    def test_unmet_requirement_blocks(self, basic_doc):
        engine = RuleEngine(basic_doc)
        snap = _snap(available={"CP": 1000.0})  # perk_basic NOT selected
        result = engine.validate_add("perk_advanced", snap)
        assert not result.ok
        assert "requires" in result.error.lower()

    def test_met_requirement_allows(self, basic_doc):
        engine = RuleEngine(basic_doc)
        snap = _snap(selected=["perk_basic"], available={"CP": 1000.0})
        result = engine.validate_add("perk_advanced", snap)
        assert result.ok

    def test_remove_with_dependent_blocked(self, basic_doc):
        engine = RuleEngine(basic_doc)
        snap = _snap(selected=["perk_basic", "perk_advanced"])
        result = engine.validate_remove("perk_basic", snap)
        assert not result.ok
        assert "depends on it" in result.error

    def test_remove_independent_allowed(self, basic_doc):
        engine = RuleEngine(basic_doc)
        snap = _snap(selected=["perk_basic", "perk_advanced"])
        result = engine.validate_remove("perk_advanced", snap)
        assert result.ok


# ── Tests: incompatibilities ──────────────────────────────────────────────────

class TestIncompatibilities:

    def test_incompatible_option_blocked(self, basic_doc):
        engine = RuleEngine(basic_doc)
        snap = _snap(selected=["item_sword"], available={"CP": 1000.0})
        result = engine.validate_add("item_shield", snap)
        assert not result.ok
        assert "incompatible" in result.error.lower()

    def test_compatible_option_allowed(self, basic_doc):
        engine = RuleEngine(basic_doc)
        snap = _snap(available={"CP": 1000.0})
        result = engine.validate_add("item_sword", snap)
        assert result.ok


# ── Tests: quantity cap ───────────────────────────────────────────────────────

class TestQuantityCap:

    def test_within_quantity_cap(self, basic_doc):
        engine = RuleEngine(basic_doc)
        snap = _snap(available={"CP": 1000.0})
        result = engine.validate_add("perk_multi", snap, quantity=1)
        assert result.ok

    def test_already_selected_once_blocks_single_purchase(self, basic_doc):
        # perk_basic has no quantity rule → max=1 → can't add twice
        engine = RuleEngine(basic_doc)
        snap = _snap(selected=["perk_basic"], available={"CP": 1000.0})
        result = engine.validate_add("perk_basic", snap)
        assert not result.ok
        assert "already selected" in result.error


# ── Tests: discounts ──────────────────────────────────────────────────────────

class TestDiscounts:

    def test_origin_discount_applied(self, basic_doc):
        engine = RuleEngine(basic_doc)
        # Set Hero as origin — perk_hero_disc has 50% off for Hero
        snap = _snap(
            selected=["origin_hero"],
            available={"CP": 1000.0},
            origin="origin_hero",
        )
        result = engine.validate_add("perk_hero_disc", snap)
        assert result.ok
        assert result.discount_applied == 100.0    # 50% of 200
        assert result.effective_cost == 100.0

    def test_no_origin_no_discount(self, basic_doc):
        engine = RuleEngine(basic_doc)
        snap = _snap(available={"CP": 1000.0}, origin=None)
        result = engine.validate_add("perk_hero_disc", snap)
        assert result.ok
        assert result.discount_applied == 0.0
        assert result.effective_cost == 200.0

    def test_discount_cannot_exceed_cost(self, basic_doc):
        # Create an option with 200% discount — should be capped at cost
        doc = _make_doc(sections=[ParsedSection(
            id="s", title="Perks", type="perks",
            options=[_opt("over_disc", "Over Discounted", cost=100,
                         discounts=[DiscountRule(condition="any", pct_off=2.0)])],
        )])
        engine = RuleEngine(doc)
        snap = _snap(available={"CP": 1000.0})
        result = engine.validate_add("over_disc", snap)
        assert result.effective_cost >= 0.0


# ── Tests: option_states ──────────────────────────────────────────────────────

class TestOptionStates:

    def test_option_states_returns_all_options(self, basic_doc):
        engine = RuleEngine(basic_doc)
        snap = _snap(available={"CP": 1000.0})
        states = engine.get_option_states(snap)
        ids = {s["option_id"] for s in states}
        assert "perk_basic" in ids
        assert "draw_nemesis" in ids
        assert "origin_dropin" in ids

    def test_selected_option_marked(self, basic_doc):
        engine = RuleEngine(basic_doc)
        snap = _snap(selected=["perk_basic"], available={"CP": 900.0})
        states = engine.get_option_states(snap)
        state = next(s for s in states if s["option_id"] == "perk_basic")
        assert state["selected"] is True

    def test_req_not_met_marked_unavailable(self, basic_doc):
        engine = RuleEngine(basic_doc)
        snap = _snap(available={"CP": 1000.0})  # perk_basic not selected
        states = engine.get_option_states(snap)
        adv = next(s for s in states if s["option_id"] == "perk_advanced")
        assert adv["req_met"] is False
        assert adv["available"] is False

    def test_incompat_clear_false_when_conflict(self, basic_doc):
        engine = RuleEngine(basic_doc)
        snap = _snap(selected=["item_sword"], available={"CP": 850.0})
        states = engine.get_option_states(snap)
        shield = next(s for s in states if s["option_id"] == "item_shield")
        assert shield["incompat_clear"] is False

    def test_drawback_always_affordable(self, basic_doc):
        engine = RuleEngine(basic_doc)
        snap = _snap(available={"CP": 0.0})
        states = engine.get_option_states(snap)
        drawback = next(s for s in states if s["option_id"] == "draw_nemesis")
        assert drawback["affordable"] is True
