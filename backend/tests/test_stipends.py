"""
Category stipends: points that may only be spent on one section's options, used before the main
budget; once used up, purchases fall back to the main budget.

Covers the engine (affordability, explanations), the wallet ledger (order independence, removal
rebalancing, abandon), the HTTP flow, the stipend-edit endpoint and the database upgrade.
"""
import sys, os, random
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db.database import Base, get_db
import app.models as _models  # noqa: F401
from app.main import app as fastapi_app
from app.models.documents import Document
from app.engine.rule_engine import RuleEngine, SessionSnapshot
from app.parsers.schema import CurrencyDef, DiscountRule, ParsedDocument, ParsedOption, ParsedSection


def _o(i, title, cost, cur="CP", **kw):
    return ParsedOption(id=i, title=title, cost=cost, currency=cur, **kw)


def make_doc(stipend=400.0, stipend_currency=""):
    return ParsedDocument(
        id="sd", name="Stipend Jump", currencies=[CurrencyDef(name="CP", starting_budget=1000.0)],
        sections=[
            ParsedSection(id="ranks", title="Ranks", type="origins", options=[_o("sq", "Squaddie", 0, is_free=True)]),
            ParsedSection(id="perks", title="Perks", type="perks", options=[
                _o("p100", "Perk 100", 100), _o("p200", "Perk 200", 200), _o("big", "Big Perk", 1000),
                _o("p_sq", "Squaddie Perk", 200, discounts=[DiscountRule(condition="Squaddie", pct_off=0.5, applies_to=["sq"])]),
            ]),
            ParsedSection(id="items", title="Items", type="items", stipend=stipend, stipend_currency=stipend_currency, options=[
                _o("i100a", "Item 100a", 100), _o("i100b", "Item 100b", 100), _o("i250", "Item 250", 250),
                _o("i300", "Item 300", 300), _o("i500", "Item 500", 500),
                _o("i_free", "Free Item", 0, is_free=True),
                _o("i_sq", "Squaddie Item", 400, discounts=[DiscountRule(condition="Squaddie", pct_off=0.5, applies_to=["sq"])]),
                _o("i_wp", "Warehouse Item", 100, cur="WP"),
            ]),
            ParsedSection(id="drawbacks", title="Drawbacks", type="drawbacks", options=[_o("d300", "Drawback 300", 300, is_drawback=True)]),
        ])


def snap(doc, selected=(), cp=1000.0, paid=None):
    """paid: {option_id: cost_paid}; defaults to list price."""
    by_id = {o.id: o for s in doc.sections for o in s.options}
    paid = paid or {}
    sels = [(i, paid.get(i, by_id[i].cost), by_id[i].currency) for i in selected]
    return SessionSnapshot(session_id="s", character_id="c", doc_id="sd", status="in_progress",
                           selected_option_ids=set(selected), currency_available={"CP": cp}, selections=sels,
                           origin_option_ids={i for i in selected if i == "sq"})


# ── engine ────────────────────────────────────────────────────────────────────

class TestEngineStipends:
    def test_status_shows_remaining_and_overflow(self):
        e, d = RuleEngine(make_doc()), make_doc()
        st = e.get_stipends(snap(d, ["i250"]))[0]
        assert (st["section_title"], st["amount"], st["used"], st["remaining"], st["overflow"]) == ("Items", 400, 250, 150, 0)
        st = e.get_stipends(snap(d, ["i250", "i300"]))[0]
        assert (st["used"], st["remaining"], st["overflow"]) == (400, 0, 150)

    def test_fully_covered_costs_the_main_budget_nothing(self):
        d = make_doc(); r = RuleEngine(d).validate_add("i250", snap(d, cp=0.0))
        assert r.ok and (r.stipend_covered, r.global_cost) == (250, 0)          # affordable with an empty main budget

    def test_partial_cover_splits_the_cost(self):
        d = make_doc(); r = RuleEngine(d).validate_add("i300", snap(d, ["i250"], cp=200.0))
        assert r.ok and (r.stipend_covered, r.global_cost) == (150, 150)

    def test_rejected_when_main_budget_cannot_cover_the_overflow(self):
        d = make_doc(); r = RuleEngine(d).validate_add("i300", snap(d, ["i250"], cp=100.0))
        assert not r.ok and "150 from the main budget" in r.error and "Items stipend" in r.error

    def test_only_the_stipend_section_benefits(self):
        d = make_doc(); r = RuleEngine(d).validate_add("p200", snap(d, cp=0.0))
        assert not r.ok                                                         # perks have no stipend

    def test_stipend_applies_to_the_discounted_price(self):
        d = make_doc(); r = RuleEngine(d).validate_add("i_sq", snap(d, ["sq"], cp=0.0))
        assert r.ok and r.effective_cost == 200 and r.stipend_covered == 200

    def test_free_items_and_other_currencies_do_not_touch_the_stipend(self):
        d = make_doc(); e = RuleEngine(d)
        assert e.validate_add("i_free", snap(d)).stipend_covered == 0
        wp = e.get_option_states(snap(d))
        assert next(s for s in wp if s["option_id"] == "i_wp")["cost_info"]["funding"] is None    # WP isn't covered by a CP stipend

    def test_stipend_in_another_currency_only_covers_that_currency(self):
        d = make_doc(stipend=500, stipend_currency="WP"); e = RuleEngine(d)
        r = e.validate_add("i_wp", snap(d, cp=0.0))
        assert r.ok and r.stipend_covered == 100                               # a WP stipend does cover a WP item
        assert e.get_stipends(snap(d))[0]["currency"] == "WP"
        assert e.validate_add("i250", snap(d, cp=0.0)).ok is False             # CP item can't use a WP stipend

    def test_credit_is_independent_of_purchase_and_removal_order(self):
        d = make_doc(); e = RuleEngine(d)
        by_id = {o.id: o for s in d.sections for o in s.options}
        ids = ["i250", "i300", "i100a", "p200"]
        results = set()
        for _ in range(30):
            random.shuffle(ids)
            results.add(e.stipend_credit([(i, by_id[i].cost, "CP") for i in ids]).get("CP"))
        assert results == {400.0}

    def test_no_stipend_no_credit(self):
        d = make_doc(stipend=0)
        assert RuleEngine(d).stipend_credit([("i250", 250.0, "CP")]) == {}


class TestExplanations:
    """The data behind the hover details on each price."""

    def state(self, d, option, **kw):
        return next(s for s in RuleEngine(d).get_option_states(snap(d, **kw)) if s["option_id"] == option)

    def test_applied_discount_names_what_caused_it(self):
        d = make_doc()
        ci = self.state(d, "p_sq", selected=["sq"])["cost_info"]
        assert ci["list_price"] == 200 and ci["effective_cost"] == 100
        assert ci["discounts"] == [{"label": "50% off", "amount": 100.0, "via": ["Squaddie"], "applied": True}]
        assert ci["potential_discounts"] == []

    def test_unmet_discount_is_listed_as_potential(self):
        d = make_doc()
        ci = self.state(d, "p_sq")["cost_info"]
        assert ci["discounts"] == [] and ci["effective_cost"] == 200
        assert ci["potential_discounts"][0]["requires_any"] == ["Squaddie"]

    def test_funding_preview_for_stipend_sections(self):
        d = make_doc()
        f = self.state(d, "i300", selected=["i250"])["cost_info"]["funding"]
        assert f == {"pool": "Items", "stipend_remaining": 150, "stipend_covered": 150, "main": 150}

    def test_selected_option_reports_what_was_paid(self):
        d = make_doc()
        s = self.state(d, "i250", selected=["i250"], paid={"i250": 250.0})
        assert s["cost_info"]["paid"] == 250 and s["cost_info"]["funding"] is None

    def test_affordability_counts_the_stipend(self):
        d = make_doc()
        assert self.state(d, "i250", cp=0.0)["affordable"] is True
        assert self.state(d, "p100", cp=0.0)["affordable"] is False

    def test_lock_reasons_are_spelled_out(self):
        d = make_doc()
        assert "Not enough CP" in self.state(d, "p100", cp=0.0)["lock_reason"]
        d.sections[1].options[0].requirements = ["p200"]
        assert self.state(d, "p100")["lock_reason"] == "Requires Perk 200"
        d.sections[1].options[0].requirements, d.sections[1].options[0].restricted_to = [], ["sq"]
        assert self.state(d, "p100")["lock_reason"] == "Only available to: Squaddie"

    def test_descriptions_travel_with_the_state(self):
        d = make_doc(); d.sections[1].options[0].description = "Does a thing."; d.sections[1].options[0].annotation = "Free Squaddie"
        s = self.state(d, "p100")
        assert s["description"] == "Does a thing." and s["annotation"] == "Free Squaddie"


# ── HTTP flow ─────────────────────────────────────────────────────────────────

@pytest.fixture
def play(monkeypatch):
    doc = make_doc()
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)

    @event.listens_for(engine, "connect")
    def _fk(conn, _):
        conn.execute("PRAGMA foreign_keys=ON")
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine, autoflush=False)

    def _db():
        db = Session()
        try:
            yield db
        finally:
            db.close()

    fastapi_app.dependency_overrides[get_db] = _db
    monkeypatch.setattr("app.services.jump_service.load_doc_for_engine", lambda _id: doc)
    monkeypatch.setattr("app.engine.doc_loader.load_doc_for_engine", lambda _id: doc)
    monkeypatch.setattr("app.storage.file_storage.load_parsed_document", lambda _id: doc)
    monkeypatch.setattr("app.api.routes.documents.load_parsed_document", lambda _id: doc)
    monkeypatch.setattr("app.api.routes.documents.save_parsed_document", lambda d: None)
    monkeypatch.setattr("app.storage.redis_cache.invalidate_document_cache", lambda *_: None)
    db = Session(); db.add(Document(id="sd", name="SD", filepath="x.pdf", status="parsed")); db.commit(); db.close()

    c = TestClient(fastapi_app)
    u = c.post("/api/users/", json={"username": "u", "display_name": "U"}).json()
    ch = c.post("/api/characters/", json={"user_id": u["id"], "name": "H"}).json()
    sid = c.post("/api/sessions/", json={"character_id": ch["id"], "doc_id": "sd"}).json()["id"]

    class P:
        doc_ = doc
        client = c
        session_id = sid
        character_id = ch["id"]

        def pick(self, *ids):
            for i in ids:
                r = c.post(f"/api/jump/{sid}/toggle", json={"option_id": i})
                assert r.status_code == 200, (i, r.json())

        def try_pick(self, i):
            return c.post(f"/api/jump/{sid}/toggle", json={"option_id": i})

        @property
        def cp(self):
            return c.get(f"/api/jump/{sid}/budget").json()["CP"]["available"]

        def wallet(self):
            return c.get(f"/api/characters/{ch['id']}/currencies").json()[0]

        def stipend(self):
            return c.get(f"/api/jump/{sid}/state").json()["stipends"][0]

        def state(self, oid):
            return next(o for o in c.get(f"/api/jump/{sid}/state").json()["option_states"] if o["option_id"] == oid)
    yield P()
    fastapi_app.dependency_overrides.clear()


class TestStipendFlow:
    def test_state_exposes_the_stipend_pool(self, play):
        st = play.stipend()
        assert (st["section_title"], st["amount"], st["remaining"], st["currency"]) == ("Items", 400, 400, "CP")

    def test_spending_within_the_stipend_leaves_the_main_budget_alone(self, play):
        play.pick("i250")
        assert play.cp == 1000 and play.stipend()["remaining"] == 150

    def test_overflow_falls_back_to_the_main_budget(self, play):
        play.pick("i250", "i300")
        assert play.cp == 850                                     # 150 of the 300 came from the main budget
        st = play.stipend()
        assert (st["remaining"], st["used"], st["overflow"]) == (0, 400, 150)

    def test_the_response_says_how_a_purchase_was_funded(self, play):
        play.pick("i250")
        r = play.try_pick("i300").json()
        assert r["stipend_covered"] == 150 and r["main_budget_cost"] == 150

    def test_removing_a_stipend_item_moves_later_purchases_onto_the_stipend(self, play):
        play.pick("i250", "i300")                                 # main budget paid 150
        play.pick("i250")                                         # remove the first
        assert play.cp == 1000                                    # i300 is now fully inside the 400 stipend
        assert play.stipend()["remaining"] == 100

    def test_stipend_still_works_when_the_main_budget_is_empty(self, play):
        play.pick("big")                                          # main budget -> 0
        assert play.cp == 0
        play.pick("i250")
        assert play.cp == 0 and play.stipend()["remaining"] == 150
        r = play.try_pick("i300")
        assert r.status_code == 422 and "main budget" in r.json()["detail"]

    def test_discounts_and_stipends_combine(self, play):
        play.pick("sq", "i_sq")                                   # 400 list, 50% off = 200, from the stipend
        assert play.cp == 1000 and play.stipend()["remaining"] == 200

    def test_a_drawback_does_not_disturb_the_stipend(self, play):
        play.pick("d300", "i500")
        assert play.cp == 1000 + 300 - 100 and play.stipend()["remaining"] == 0

    def test_abandoning_returns_everything(self, play):
        play.pick("i250", "i300", "p100")
        assert play.client.post(f"/api/sessions/{play.session_id}/abandon").status_code == 200
        w = play.wallet()
        assert (w["total"], w["spent"]) == (0, 0)                 # no stipend credit left behind

    def test_removing_everything_restores_the_budget_exactly(self, play):
        order = ["i250", "i300", "p100", "i500"]
        play.pick(*order)
        play.pick(*order)                                         # toggling again removes each
        assert play.cp == 1000 and play.wallet()["spent"] == 0

    def test_low_level_selection_endpoint_keeps_the_wallet_consistent(self, play):
        c, sid = play.client, play.session_id
        a = c.post(f"/api/sessions/{sid}/selections", json={"option_id": "i250", "cost": 250, "currency": "CP"}).json()
        b = c.post(f"/api/sessions/{sid}/selections", json={"option_id": "i300", "cost": 300, "currency": "CP"}).json()
        assert play.cp == 850
        c.delete(f"/api/sessions/{sid}/selections/{a['id']}")
        assert play.cp == 1000

    def test_wallet_always_matches_the_formula_for_any_sequence(self, play):
        """Property test: after every toggle, available = budget + drawbacks - main-budget spend."""
        c, sid = play.client, play.session_id
        section_of = {o.id: s.id for s in play.doc_.sections for o in s.options}
        rng = random.Random(1234)
        options = ["p100", "p200", "i100a", "i100b", "i250", "i300", "i500", "d300", "i_free"]
        for _ in range(250):
            play.try_pick(rng.choice(options))
            sels = c.get(f"/api/sessions/{sid}/selections").json()
            spent_items = sum(s["cost_paid"] for s in sels if section_of[s["option_id"]] == "items")
            spent_other = sum(s["cost_paid"] for s in sels if section_of[s["option_id"]] != "items")
            granted = 300 if any(s["option_id"] == "d300" for s in sels) else 0
            expected = 1000 + granted - spent_other - max(0.0, spent_items - 400)
            assert play.cp == pytest.approx(expected), sels
            assert play.cp >= -1e-9


class TestBudgetEditing:
    def test_set_budget_changes_the_next_jump_and_clears_the_warning(self, play):
        play.doc_.parse_warnings = ["No clear starting-budget statement found; assumed 1000 CP.", "something else"]
        r = play.client.put("/api/documents/sd/budget", json={"amount": 700})
        assert r.status_code == 200 and r.json() == {"currency": "CP", "starting_budget": 700.0}
        assert play.doc_.currencies[0].starting_budget == 700 and play.doc_.parse_warnings == ["something else"]

    def test_bad_input_and_unknown_document(self, play):
        assert play.client.put("/api/documents/sd/budget", json={"amount": -1}).status_code == 422
        assert play.client.put("/api/documents/missing/budget", json={"amount": 5}).status_code == 404


class TestStipendEditing:
    def test_set_stipend_updates_sessions_in_progress(self, play):
        play.pick("i250", "i300")                                  # main budget paid 150 under the 400 stipend
        r = play.client.put("/api/documents/sd/sections/items/stipend", json={"amount": 1000})
        assert r.status_code == 200 and r.json()["sessions_updated"] == 1 and r.json()["stipend"] == 1000
        assert play.cp == 1000                                     # 550 now sits inside the bigger stipend

    def test_clearing_the_stipend_charges_the_main_budget(self, play):
        play.pick("i250")
        assert play.cp == 1000
        play.client.put("/api/documents/sd/sections/items/stipend", json={"amount": 0})
        assert play.cp == 750

    def test_unknown_section_and_bad_input(self, play):
        c = play.client
        assert c.put("/api/documents/sd/sections/nope/stipend", json={"amount": 5}).status_code == 404
        assert c.put("/api/documents/sd/sections/items/stipend", json={"amount": -5}).status_code == 422
        assert c.put("/api/documents/sd/sections/items/stipend", json={"amount": 5, "currency": "C P!"}).status_code == 422
        assert c.put("/api/documents/missing/sections/items/stipend", json={"amount": 5}).status_code == 404


# ── database upgrade ──────────────────────────────────────────────────────────

def test_schema_upgrade_adds_the_column_to_an_existing_database(tmp_path):
    from app.db.schema_upgrade import ensure_schema
    eng = create_engine(f"sqlite:///{tmp_path / 'old.db'}")
    with eng.begin() as conn:                                      # a jump_sessions table as created by the previous version
        conn.execute(text("CREATE TABLE jump_sessions (id TEXT PRIMARY KEY, character_id TEXT, doc_id TEXT, status TEXT)"))
        conn.execute(text("INSERT INTO jump_sessions VALUES ('s1', 'c1', 'd1', 'in_progress')"))
    assert ensure_schema(eng) == ["jump_sessions.stipend_credit_json"]
    assert ensure_schema(eng) == []                                # idempotent
    with eng.begin() as conn:
        assert conn.execute(text("SELECT id, stipend_credit_json FROM jump_sessions")).all() == [("s1", None)]


def test_schema_upgrade_ignores_a_database_without_tables(tmp_path):
    from app.db.schema_upgrade import ensure_schema
    assert ensure_schema(create_engine(f"sqlite:///{tmp_path / 'empty.db'}")) == []
