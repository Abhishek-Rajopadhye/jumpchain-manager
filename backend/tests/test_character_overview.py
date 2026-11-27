"""
Character summary (card chips) and overview (character page): counts update when a jump is completed,
picks are grouped by section with titles/descriptions from the parsed document, gained vs budget,
drawbacks, in-progress vs completed, abandoned jumps, and the fallback when the document is gone.
"""
import sys, os
from datetime import datetime, timedelta
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db.database import Base, get_db
import app.models as _models  # noqa: F401
from app.main import app as fastapi_app
from app.models.documents import Document
from app.models.sessions import JumpSession
from app.parsers.schema import CurrencyDef, DiscountRule, ParsedDocument, ParsedOption, ParsedSection


def _o(i, title, cost, **kw):
    return ParsedOption(id=i, title=title, cost=cost, currency="CP", **kw)


DOC = ParsedDocument(
    id="od", name="Overview Jump (parsed name)", currencies=[CurrencyDef(name="CP", starting_budget=1000.0)],
    sections=[
        ParsedSection(id="origins", title="Origins", type="origins", options=[_o("drop", "Drop-In", 0, is_free=True)]),
        ParsedSection(id="perks", title="Perks", type="perks", options=[
            _o("p100", "Quick Study", 100, subsection="100 CP Perks", description="You learn fast."),
            _o("p200", "Iron Will", 200, subsection="200 CP Perks", description="Hard to break."),
            _o("p_drop", "Drifter", 200, discounts=[DiscountRule(condition="Drop-In", pct_off=0.5, applies_to=["drop"])]),
        ]),
        ParsedSection(id="items", title="Items", type="items", options=[_o("cam", "Camera", 100, description="Takes photos.")]),
        ParsedSection(id="transport", title="Transportation", type="transport", options=[_o("car", "Fast Car", 150)]),
        ParsedSection(id="companions", title="Companions", type="companions", options=[_o("buddy", "Buddy", 100)]),
        ParsedSection(id="drawbacks", title="Drawbacks", type="drawbacks",
                      options=[_o("nem", "Nemesis", 300, is_drawback=True, description="An enemy hunts you.")]),
    ])


@pytest.fixture
def env(monkeypatch):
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
    state = {"doc": DOC}
    loader = lambda _id: state["doc"]                                      # noqa: E731
    monkeypatch.setattr("app.services.jump_service.load_doc_for_engine", loader)
    monkeypatch.setattr("app.engine.doc_loader.load_doc_for_engine", loader)
    monkeypatch.setattr("app.storage.file_storage.load_parsed_document", loader)
    db = Session()
    db.add(Document(id="od", name="Overview Jump", filepath="x.pdf", status="parsed"))
    db.add(Document(id="od2", name="Second Jump", filepath="y.pdf", status="parsed"))
    db.commit(); db.close()

    c = TestClient(fastapi_app)
    u = c.post("/api/users/", json={"username": "u", "display_name": "U"}).json()
    ch = c.post("/api/characters/", json={"user_id": u["id"], "name": "Hero", "description": "A brave soul"}).json()

    class E:
        client, Session_, char = c, Session, ch["id"]
        docstate = state

        def open(self, doc_id="od"):
            return c.post("/api/sessions/", json={"character_id": ch["id"], "doc_id": doc_id}).json()["id"]

        def pick(self, sid, *ids):
            for i in ids:
                r = c.post(f"/api/jump/{sid}/toggle", json={"option_id": i})
                assert r.status_code == 200, (i, r.json())

        def complete(self, sid):
            r = c.post(f"/api/jump/{sid}/complete")
            assert r.status_code == 200, r.json()

        def summary(self):
            row = next(x for x in c.get("/api/characters/").json() if x["id"] == ch["id"])
            return row["summary"]

        def overview(self):
            r = c.get(f"/api/characters/{ch['id']}/overview")
            assert r.status_code == 200, r.text
            return r.json()
    yield E()
    fastapi_app.dependency_overrides.clear()


ALL = ("drop", "p100", "p200", "cam", "car", "buddy", "nem")


class TestSummary:
    def test_a_fresh_character_has_zeros(self, env):
        s = env.summary()
        assert (s["completed_jumps"], s["in_progress_jumps"], s["perks"], s["items"], s["companions"], s["drawbacks"]) == (0,) * 6
        assert s["cp_available"] == 0 and s["currencies"] == []

    def test_an_open_jump_shows_budget_but_picks_only_count_once_completed(self, env):
        sid = env.open()
        s = env.summary()
        assert s["in_progress_jumps"] == 1 and s["completed_jumps"] == 0 and s["cp_available"] == 1000
        env.pick(sid, *ALL)
        s = env.summary()
        assert s["perks"] == 0 and s["items"] == 0 and s["cp_available"] == 650        # 1000 + 300 - 650

    def test_chips_update_after_the_jump_is_completed(self, env):
        sid = env.open(); env.pick(sid, *ALL); env.complete(sid)
        s = env.summary()
        assert s["completed_jumps"] == 1 and s["in_progress_jumps"] == 0
        assert s["perks"] == 2 and s["companions"] == 1 and s["drawbacks"] == 1
        assert s["items"] == 3                                                           # camera, car (transport), buddy
        assert s["cp_available"] == 650
        assert s["currencies"] == [{"name": "CP", "total": 1300.0, "spent": 650.0, "available": 650.0}]

    def test_transport_becomes_inventory(self, env):
        sid = env.open(); env.pick(sid, "car"); env.complete(sid)
        names = [i["name"] for i in env.client.get(f"/api/characters/{env.char}/items").json()]
        assert names == ["Fast Car"]

    def test_counts_accumulate_across_jumps(self, env):
        a = env.open(); env.pick(a, "p100"); env.complete(a)
        b = env.open("od2"); env.pick(b, "p200", "cam"); env.complete(b)
        s = env.summary()
        assert (s["completed_jumps"], s["perks"], s["items"]) == (2, 2, 1)

    def test_abandoned_jumps_do_not_count(self, env):
        sid = env.open(); env.pick(sid, "p100")
        env.client.post(f"/api/sessions/{sid}/abandon")
        s = env.summary()
        assert (s["completed_jumps"], s["in_progress_jumps"], s["perks"]) == (0, 0, 0)
        assert env.overview()["jumps"] == []


class TestOverview:
    def test_unknown_character_is_404(self, env):
        assert env.client.get("/api/characters/nope/overview").status_code == 404

    def test_header_wallets_and_inventory(self, env):
        sid = env.open(); env.pick(sid, "cam", "nem"); env.complete(sid)
        o = env.overview()
        assert o["character"]["name"] == "Hero" and o["character"]["description"] == "A brave soul"
        assert o["summary"]["items"] == 1 and o["currencies"] == o["summary"]["currencies"]
        assert [i["name"] for i in o["items"]] == ["Camera"] and o["items"][0]["source_option_id"] == "cam"

    def test_picks_are_grouped_by_section_in_document_order_with_descriptions(self, env):
        sid = env.open(); env.pick(sid, "nem", "cam", "p200", "p100", "drop"); env.complete(sid)
        jump = env.overview()["jumps"][0]
        assert [(s["title"], s["type"]) for s in jump["sections"]] == [
            ("Origins", "origins"), ("Perks", "perks"), ("Items", "items"), ("Drawbacks", "drawbacks")]
        perks = next(s for s in jump["sections"] if s["type"] == "perks")["selections"]
        assert [p["title"] for p in perks] == ["Quick Study", "Iron Will"]               # in the document's own order
        qs = next(p for p in perks if p["title"] == "Quick Study")
        assert qs["description"] == "You learn fast." and qs["subsection"] == "100 CP Perks"
        assert (qs["cost_paid"], qs["list_price"], qs["currency"], qs["quantity"], qs["is_drawback"]) == (100.0, 100.0, "CP", 1, False)
        assert jump["document_name"] == "Overview Jump" and jump["document_available"] is True
        assert jump["selection_count"] == 5

    def test_budget_spent_and_gained(self, env):
        sid = env.open(); env.pick(sid, "p100", "p200", "nem"); env.complete(sid)
        jump = env.overview()["jumps"][0]
        assert jump["budget"] == {"CP": 1000.0}
        assert jump["spent"] == {"CP": 300.0}
        assert jump["gained"] == {"CP": 300.0}                                           # the drawback, not the starting budget

    def test_drawbacks_are_flagged_and_show_their_payout_not_a_cost(self, env):
        sid = env.open(); env.pick(sid, "nem"); env.complete(sid)
        nem = env.overview()["jumps"][0]["sections"][0]["selections"][0]
        assert nem["is_drawback"] is True and nem["cost_paid"] == 0 and nem["list_price"] == 300

    def test_discounts_are_visible_on_the_pick(self, env):
        sid = env.open(); env.pick(sid, "drop", "p_drop"); env.complete(sid)
        perk = next(s for s in env.overview()["jumps"][0]["sections"] if s["type"] == "perks")["selections"][0]
        assert (perk["list_price"], perk["cost_paid"], perk["discount_applied"]) == (200.0, 100.0, 100.0)

    def test_in_progress_and_completed_jumps_are_both_listed_oldest_first(self, env):
        first = env.open(); env.pick(first, "p100"); env.complete(first)
        second = env.open("od2"); env.pick(second, "cam")
        db = env.Session_()
        base = datetime(2026, 1, 1)
        db.get(JumpSession, first).started_at = base
        db.get(JumpSession, second).started_at = base + timedelta(days=1)
        db.commit(); db.close()
        jumps = env.overview()["jumps"]
        assert [(j["session_id"], j["status"], j["document_name"]) for j in jumps] == [
            (first, "completed", "Overview Jump"), (second, "in_progress", "Second Jump")]
        assert jumps[0]["completed_at"] and jumps[1]["completed_at"] is None

    def test_missing_document_falls_back_to_option_ids(self, env):
        sid = env.open(); env.pick(sid, "p100", "nem"); env.complete(sid)
        env.docstate["doc"] = None                                                      # parsed JSON deleted afterwards
        o = env.overview()
        jump = o["jumps"][0]
        assert jump["document_available"] is False and jump["document_name"] == "Overview Jump"   # name from the documents table
        assert [s["title"] for s in jump["sections"]] == ["Unknown section"]
        assert {p["title"] for p in jump["sections"][0]["selections"]} == {"p100", "nem"}
        nem = next(p for p in jump["sections"][0]["selections"] if p["option_id"] == "nem")
        assert nem["is_drawback"] is True                                               # still known from its payout grant
        assert o["summary"]["drawbacks"] == 1 and o["summary"]["perks"] == 0

    def test_document_row_and_json_both_gone_uses_the_id(self, env):
        sid = env.open("od2"); env.pick(sid, "p100"); env.complete(sid)
        db = env.Session_()
        db.execute(_models.Document.__table__.update().where(Document.id == "od2").values(name=""))
        db.commit(); db.close()
        env.docstate["doc"] = None
        assert env.overview()["jumps"][0]["document_name"] == "od2"
