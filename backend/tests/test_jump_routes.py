"""
Route-level tests for the jump engine (/api/jump/...).

These exercise the full FastAPI -> rule engine -> repository -> wallet path against an
in-memory SQLite DB. The unit tests for the rule engine alone could not catch wallet
bugs (e.g. drawbacks cancelling their own payout), so this layer covers them.
"""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db.database import Base, get_db
import app.models as _models  # noqa: F401  (register tables; don't shadow `app`)
from app.main import app as fastapi_app
from app.models.documents import Document
from app.parsers.schema import CurrencyDef, DiscountRule, ParsedDocument, ParsedOption, ParsedSection


def _opt(i, title, cost, **kw):
    return ParsedOption(id=i, title=title, cost=cost, currency="CP", **kw)


DOC = ParsedDocument(
    id="jr_doc", name="Route Test Jump",
    currencies=[CurrencyDef(name="CP", starting_budget=1000.0)],
    sections=[
        ParsedSection(id="s_o", title="Origins", type="origins",
                      options=[_opt("drop", "Drop-In", 0, is_free=True)]),
        ParsedSection(id="s_p", title="Perks", type="perks", options=[
            _opt("basic", "Basic Training", 100),
            _opt("adv", "Advanced", 200, requirements=["basic"]),
            _opt("big", "Big Purchase", 1250),
            _opt("free_drop", "Free For Drop-Ins", 100,
                 discounts=[DiscountRule(condition="Drop-In", pct_off=1.0, applies_to=["drop"])]),
            _opt("half_drop", "Half For Drop-Ins", 200,
                 discounts=[DiscountRule(condition="Drop-In", pct_off=0.5, applies_to=["drop"])]),
        ]),
        ParsedSection(id="s_d", title="Drawbacks", type="drawbacks",
                      options=[_opt("nem", "Nemesis", 300, is_drawback=True)]),
    ],
)


@pytest.fixture
def client(monkeypatch):
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )

    @event.listens_for(engine, "connect")
    def _fk(conn, _):
        conn.execute("PRAGMA foreign_keys=ON")

    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine, autoflush=False)

    def _get_db():
        db = Session()
        try:
            yield db
        finally:
            db.close()

    fastapi_app.dependency_overrides[get_db] = _get_db
    # Avoid Redis / disk: hand the engine and the starting-budget grant the doc directly.
    monkeypatch.setattr("app.services.jump_service.load_doc_for_engine", lambda doc_id: DOC)
    monkeypatch.setattr("app.storage.file_storage.load_parsed_document", lambda doc_id: DOC)

    db = Session()
    db.add(Document(id="jr_doc", name="Route Test Jump", filepath="x.pdf", status="parsed"))
    db.commit()
    db.close()

    c = TestClient(fastapi_app)
    u = c.post("/api/users/", json={"username": "t", "display_name": "T"}).json()
    ch = c.post("/api/characters/", json={"user_id": u["id"], "name": "Hero"}).json()
    sid = c.post("/api/sessions/", json={"character_id": ch["id"], "doc_id": "jr_doc"}).json()["id"]
    c.sid = sid
    yield c
    fastapi_app.dependency_overrides.clear()


def _available(c):
    return c.get(f"/api/jump/{c.sid}/budget").json()["CP"]["available"]


def _toggle(c, opt):
    return c.post(f"/api/jump/{c.sid}/toggle", json={"option_id": opt})


class TestBudgetThroughRoutes:

    def test_starting_budget_granted(self, client):
        assert _available(client) == 1000.0

    def test_purchase_debits_and_removal_refunds(self, client):
        assert _toggle(client, "basic").json()["action"] == "added"
        assert _available(client) == 900.0
        assert _toggle(client, "basic").json()["action"] == "removed"
        assert _available(client) == 1000.0

    def test_unmet_requirement_rejected(self, client):
        r = _toggle(client, "adv")
        assert r.status_code == 422
        assert "requires" in r.json()["detail"].lower()
        assert _available(client) == 1000.0

    def test_cannot_remove_prerequisite_with_dependent(self, client):
        _toggle(client, "basic"); _toggle(client, "adv")
        r = _toggle(client, "basic")
        assert r.status_code == 422
        assert _available(client) == 700.0


class TestDrawbacksThroughRoutes:
    """Regression: drawbacks used to be debited AND granted, netting to zero."""

    def test_drawback_adds_to_budget(self, client):
        assert _toggle(client, "nem").json()["action"] == "added"
        assert _available(client) == 1300.0

    def test_drawback_with_purchases_nets_correctly(self, client):
        _toggle(client, "basic"); _toggle(client, "adv"); _toggle(client, "nem")
        assert _available(client) == 1000.0          # 1000 - 100 - 200 + 300

    def test_removing_drawback_reverses_payout(self, client):
        _toggle(client, "nem")
        assert _toggle(client, "nem").json()["action"] == "removed"
        assert _available(client) == 1000.0

    def test_cannot_remove_drawback_once_points_spent(self, client):
        _toggle(client, "nem")                        # 1300 available
        assert _toggle(client, "big").json()["action"] == "added"   # spend 1250 -> 50 left
        r = _toggle(client, "nem")
        assert r.status_code == 422
        assert "already been spent" in r.json()["detail"]
        assert _available(client) == 50.0

    def test_drawback_removable_after_refunding_purchase(self, client):
        _toggle(client, "nem"); _toggle(client, "big")
        _toggle(client, "big")                        # refund the big purchase
        assert _toggle(client, "nem").json()["action"] == "removed"
        assert _available(client) == 1000.0

    def test_abandon_restores_wallet(self, client):
        _toggle(client, "basic"); _toggle(client, "nem")
        client.post(f"/api/sessions/{client.sid}/abandon")
        wallets = client.get(
            f"/api/characters/{client.get(f'/api/sessions/{client.sid}').json()['character_id']}/currencies"
        ).json()
        assert wallets[0]["available"] == 0.0         # grants + spending all reversed


class TestDiscountsThroughRoutes:
    """Regression: the route used to pass an already-discounted cost to a repository that discounted it again,
    so 'free for X' options paid the player and half-price options cost nothing."""

    def test_no_origin_pays_full_price(self, client):
        _toggle(client, "free_drop")
        assert _available(client) == 900.0

    def test_free_for_my_origin_costs_exactly_zero(self, client):
        _toggle(client, "drop")
        _toggle(client, "free_drop")
        assert _available(client) == 1000.0                          # not 1100

    def test_half_price_is_charged_half(self, client):
        _toggle(client, "drop")
        _toggle(client, "half_drop")
        assert _available(client) == 900.0                           # 200 list, 50% off -> 100

    def test_removing_a_discounted_option_refunds_what_was_paid(self, client):
        _toggle(client, "drop"); _toggle(client, "half_drop")
        _toggle(client, "half_drop")
        assert _available(client) == 1000.0

    def test_the_discount_is_recorded_on_the_selection(self, client):
        _toggle(client, "drop"); _toggle(client, "half_drop")
        sel = next(s for s in client.get(f"/api/sessions/{client.sid}/selections").json() if s["option_id"] == "half_drop")
        assert (sel["cost_paid"], sel["discount_applied"]) == (100.0, 100.0)
