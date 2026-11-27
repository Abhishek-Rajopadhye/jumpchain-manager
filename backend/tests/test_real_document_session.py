"""
Play a jump on the REAL Generic Military Jump, parsed from the PDF, through the HTTP API:
discounts from several origins, restrictions, drawbacks.  Runs only when JUMP_SAMPLE_PDF is set.
"""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db.database import Base, get_db
import app.models as _models  # noqa: F401
from app.main import app as fastapi_app
from app.models.documents import Document

REAL = os.environ.get("JUMP_SAMPLE_PDF", "")
pytestmark = pytest.mark.skipif(not REAL or not os.path.exists(REAL), reason="set JUMP_SAMPLE_PDF to run")


@pytest.fixture(scope="module")
def parsed():
    from app.parsers.base import get_parser
    from app.parsers.structuring.pipeline import structure_document
    return structure_document(get_parser("pymupdf").parse(REAL), "gm", "Generic Military Jump", "jumpchain", "pymupdf", structurer="layout")


@pytest.fixture
def play(parsed, monkeypatch):
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)

    def _db():
        db = Session()
        try:
            yield db
        finally:
            db.close()

    fastapi_app.dependency_overrides[get_db] = _db
    monkeypatch.setattr("app.services.jump_service.load_doc_for_engine", lambda _id: parsed)
    monkeypatch.setattr("app.storage.file_storage.load_parsed_document", lambda _id: parsed)
    db = Session(); db.add(Document(id="gm", name="GM", filepath="x.pdf", status="parsed")); db.commit(); db.close()

    c = TestClient(fastapi_app)
    u = c.post("/api/users/", json={"username": "u", "display_name": "U"}).json()
    ch = c.post("/api/characters/", json={"user_id": u["id"], "name": "Hero"}).json()
    sid = c.post("/api/sessions/", json={"character_id": ch["id"], "doc_id": "gm"}).json()["id"]
    ids = {o.title: o.id for s in parsed.sections for o in s.options if o.title not in ("Civilian", "Carrier", "Submarine")}

    class P:
        def pick(self, *titles):
            for t in titles:
                r = c.post(f"/api/jump/{sid}/toggle", json={"option_id": ids[t]})
                assert r.status_code == 200, (t, r.json())

        def try_pick(self, title):
            return c.post(f"/api/jump/{sid}/toggle", json={"option_id": ids[title]})

        @property
        def cp(self):
            return c.get(f"/api/jump/{sid}/budget").json()["CP"]["available"]

        def state(self, title):
            return next(o for o in c.get(f"/api/jump/{sid}/state").json()["option_states"] if o["option_id"] == ids[title])
    yield P()
    fastapi_app.dependency_overrides.clear()


def test_starts_with_the_standalone_budget(play):
    assert play.cp == 2000


def test_free_for_my_rank_costs_nothing_but_others_pay(play):
    assert play.state("Non-existent Hardware")["effective_cost"] == 100        # no rank chosen yet
    play.pick("Squaddie", "Non-existent Hardware")
    assert play.cp == 2000                                                       # "Free Squaddie" at the 100 CP tier
    play.pick("Intimidation")                                                    # "Free Non-Com": Squaddie pays full
    assert play.cp == 1900


def test_half_price_for_either_of_two_ranks(play):
    play.pick("Officer")
    assert play.state("Exploits In Confusion")["effective_cost"] == 200          # "Discount Non-Com, Officer": 400 -> 200
    play.pick("Exploits In Confusion")
    assert play.cp == 1800


def test_rank_and_division_discounts_stack_from_different_sections(play):
    play.pick("Squaddie", "Armor")
    assert play.state("Dura Plated Treads")["effective_cost"] == 0               # Division Perks are free for your Division
    assert play.state("Gun Fu Boogie")["effective_cost"] == 200                  # an Artillery perk is not
    assert play.state("Cover Hog")["effective_cost"] == 200                      # "Discount Squaddie": 400 -> 200


def test_restricted_drawback_needs_the_right_rank(play):
    r = play.try_pick("Army Proof")
    assert r.status_code == 422 and "Squaddie" in r.json()["detail"]
    assert play.state("Army Proof")["available"] is False
    play.pick("Squaddie")
    play.pick("Army Proof")
    assert play.cp == 2100                                                       # drawback pays +100


def test_scenario_is_locked_until_its_era_is_chosen(play):
    assert play.try_pick("Jumper The Great").status_code == 422
    play.pick("Ancient Warfare", "Jumper The Great")


def test_buying_everything_free_for_me_keeps_the_budget_intact(play):
    play.pick("Squaddie")
    free_for_squaddie = ["Non-existent Hardware", "Quick On The Uptake", "Basic Training"]
    play.pick(*free_for_squaddie)
    assert play.cp == 2000


def test_items_stipend_is_used_first_then_the_main_budget(play):
    """Items has a 400 CP stipend: three 200 CP items cost 400 stipend + 200 main budget, in any order."""
    items = ["Advanced Armor", "Advanced Tools", "Advanced Explosives"]
    play.pick(items[0], items[1])
    assert play.cp == 2000                                        # both inside the 400 CP stipend
    play.pick(items[2])
    assert play.cp == 1800                                        # the third comes from the main budget
    play.pick(items[0])                                           # remove one: the third now fits the stipend
    assert play.cp == 2000


def test_each_section_has_its_own_stipend(play):
    play.pick("Camera")                                           # Items: 100 of 400
    play.pick("Standard Military Base")                           # Bases: 200 of its own 400
    assert play.cp == 2000
    play.pick("Basic Training")                                   # perks have no stipend and this is free
    play.pick("Cover Hog")                                        # a 400 CP perk: main budget
    assert play.cp == 1600
