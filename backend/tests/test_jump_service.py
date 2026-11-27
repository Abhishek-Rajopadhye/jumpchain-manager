"""JumpService without HTTP: one definition of 'rules broken', domain errors, and the HTTP mapping of those errors."""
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
from app.services.errors import Conflict, DomainError, NotFound, RuleViolation
from app.services.jump_service import JumpService
from .test_kg import make_doc


@pytest.fixture
def env(monkeypatch):
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine, autoflush=False)

    def _db():
        db = Session()
        try:
            yield db
        finally:
            db.close()
    fastapi_app.dependency_overrides[get_db] = _db
    doc = make_doc("js")
    for target in ("app.services.jump_service.load_doc_for_engine", "app.storage.file_storage.load_parsed_document"):
        monkeypatch.setattr(target, lambda _id: doc)
    db = Session()
    db.add(Document(id="js", name="JS", filepath="x.pdf", status="parsed"))
    db.commit()
    c = TestClient(fastapi_app)
    u = c.post("/api/users/", json={"username": "u", "display_name": "U"}).json()
    ch = c.post("/api/characters/", json={"user_id": u["id"], "name": "H"}).json()
    sid = c.post("/api/sessions/", json={"character_id": ch["id"], "doc_id": "js"}).json()["id"]

    class E:
        service = JumpService(db)
        client, session_id, document = c, sid, doc

        def rules(self):
            return self.service.violations(sid)["violations"]
    yield E()
    db.close()
    fastapi_app.dependency_overrides.clear()


def test_a_valid_build_has_no_violations_and_completes(env):
    s, sid = env.service, env.session_id
    for o in ("sq", "a", "b"):
        s.toggle(sid, o)
    assert env.rules() == []
    done = s.complete(sid)
    assert done["status"] == "completed" and done["selections"] == 3


def test_domain_errors_carry_their_status():
    assert NotFound("x").status_code == 404 and Conflict("x").status_code == 409
    assert RuleViolation("x").status_code == 422 and DomainError("x").status_code == 400
    assert str(RuleViolation("because")) == "because" and RuleViolation("because").detail == "because"


def test_unknown_and_closed_sessions(env):
    with pytest.raises(NotFound):
        env.service.state("nope")
    env.service.toggle(env.session_id, "sq")
    env.service.complete(env.session_id)
    with pytest.raises(Conflict, match="already 'completed'"):
        env.service.complete(env.session_id)
    with pytest.raises(Conflict, match="not open"):
        env.service.toggle(env.session_id, "a")


def test_a_broken_restriction_is_reported_and_blocks_completion(env):
    """Used to be invisible: complete only looked at requirements."""
    s, sid = env.service, env.session_id
    s.toggle(sid, "sq"); s.toggle(sid, "e")                 # Army Proof: Squaddies only
    s.toggle(sid, "sq")                                      # the player un-picks the rank afterwards
    v = env.rules()
    assert [(x["option_title"], x["rule"], x["detail"]) for x in v] == [("Army Proof", "restriction", "Only available to: Squaddie")]
    with pytest.raises(RuleViolation, match="Army Proof: Only available to: Squaddie"):
        s.complete(sid)


def test_rules_changed_by_a_re_parse_are_caught(env):
    s, sid = env.service, env.session_id
    for o in ("a", "i"):
        s.toggle(sid, o)
    opts = {o.id: o for sec in env.document.sections for o in sec.options}
    opts["a"].incompatibilities = ["i"]                      # a later parse decides these cannot be combined
    opts["i"].requirements = ["b"]                           # ...and that the camera needs Command Voice
    rules = {(x["option_title"], x["rule"]) for x in env.rules()}
    assert rules == {("Quick Study", "incompatibility"), ("Camera", "requirement")}
    with pytest.raises(RuleViolation, match="2 rule violation"):
        s.complete(sid)


def test_http_layer_maps_domain_errors_to_the_same_bodies_as_before(env):
    c, sid = env.client, env.session_id
    assert c.get("/api/jump/nope/state").json() == {"detail": "Session not found."}
    r = c.post(f"/api/jump/{sid}/toggle", json={"option_id": "b"})
    assert r.status_code == 422 and "requires 'Quick Study'" in r.json()["detail"]
    assert c.post(f"/api/jump/{sid}/set-origin", json={"origin_option_id": "a"}).status_code == 400
    assert c.post(f"/api/jump/{sid}/set-origin", json={"origin_option_id": "zzz"}).status_code == 404
    assert c.post(f"/api/jump/{sid}/set-origin", json={"origin_option_id": "sq"}).json() == {"origin_set": "sq", "title": "Squaddie"}
    assert c.get(f"/api/jump/{sid}/violations").json() == {"violations": [], "count": 0}


def test_changing_origin_replaces_the_previous_one(env):
    s, sid = env.service, env.session_id
    s.set_origin(sid, "sq"); s.set_origin(sid, "off")
    picked = {o["option_id"] for o in env.client.get(f"/api/sessions/{sid}/selections").json()}
    assert picked == {"off"}
