"""HTTP layer for the graph endpoints and the retrieval-aware AI endpoints."""
import sys, os, json
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db.database import Base, get_db
import app.models as _models  # noqa: F401
from app.llm.base import BaseLLM
from app.main import app as fastapi_app
from .test_kg import make_doc


class EchoLLM(BaseLLM):
    """Returns a recognisable answer and remembers the prompt it was given."""
    last = {}

    def chat(self, system_prompt, user_prompt, max_tokens=1024, temperature=0.7):
        EchoLLM.last = {"system": system_prompt, "user": user_prompt}
        return "ECHO ANSWER"

    def embed(self, texts):
        raise NotImplementedError

    def supports_embeddings(self):
        return False


@pytest.fixture
def client(monkeypatch):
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
    docs = {"g1": make_doc("g1")}

    def load(doc_id):
        from fastapi import HTTPException
        if doc_id not in docs:
            raise HTTPException(status_code=409, detail="not parsed")
        return docs[doc_id]
    for target in ("app.api.routes.graph.load_doc_for_engine", "app.api.routes.ai.load_doc_for_engine"):
        monkeypatch.setattr(target, load)
    monkeypatch.setattr("app.api.routes.ai.get_llm", lambda name: EchoLLM())
    c = TestClient(fastapi_app)
    c.session_factory = Session
    yield c
    fastapi_app.dependency_overrides.clear()


# ── graph ─────────────────────────────────────────────────────────────────────

class TestGraphRoutes:
    def test_full_graph_has_option_nodes_and_relation_edges_only_by_default(self, client):
        r = client.get("/api/graph/g1")
        assert r.status_code == 200
        body = r.json()
        assert {n["kind"] for n in body["nodes"]} == {"option"}
        assert "in_section" not in {e["type"] for e in body["edges"]}
        assert body["doc_id"] == "g1" and body["stats"]["options"] == 12 and body["total_nodes"] == 12

    def test_filters(self, client):
        only = client.get("/api/graph/g1", params={"sections": "perks", "edge_types": "requires"}).json()
        assert {n["section_type"] for n in only["nodes"]} == {"perks"} and {e["type"] for e in only["edges"]} == {"requires"}
        withsec = client.get("/api/graph/g1", params={"include_sections": "true"}).json()
        assert {"option", "section"} == {n["kind"] for n in withsec["nodes"]} and "in_section" in {e["type"] for e in withsec["edges"]}

    def test_focus_returns_the_neighbourhood(self, client):
        r = client.get("/api/graph/g1", params={"focus": "b", "depth": 1}).json()
        assert {n["id"] for n in r["nodes"]} == {"a", "b", "c"} and r["focus"] == "b"
        wide = client.get("/api/graph/g1", params={"focus": "b", "depth": 2}).json()
        assert {"d"} <= {n["id"] for n in wide["nodes"]}

    def test_errors(self, client):
        assert client.get("/api/graph/g1", params={"focus": "nope"}).status_code == 404
        assert client.get("/api/graph/g1", params={"edge_types": "bogus"}).status_code == 400
        assert client.get("/api/graph/missing").status_code == 409

    def test_findings_surface_data_quality_problems(self, client):
        f = client.get("/api/graph/g1").json()["findings"]
        assert [sorted(x["id"] for x in c) for c in f["requirement_cycles"]] == [["x", "y"]]
        assert any(i["title"] == "Camera" for i in f["isolated"])
        assert f["hubs"][0]["degree"] >= f["hubs"][-1]["degree"] > 0

    def test_option_relations(self, client):
        r = client.get("/api/graph/g1/options/b").json()
        assert r["node"]["label"] == "Command Voice"
        assert [x["title"] for x in r["relations"]["requires"]] == ["Quick Study"]
        assert [x["title"] for x in r["relations"]["required_by"]] == ["Battle Tactics"]
        assert [(x["title"], x["depth"]) for x in r["requirement_chain"]] == [("Quick Study", 1)]
        assert "Command Voice requires Quick Study." in r["facts"]
        assert [x["title"] for x in client.get("/api/graph/g1/options/sq").json()["relations"]["affects"]] == ["Army Proof", "Free Ride"]
        assert client.get("/api/graph/g1/options/section:perks").status_code == 404


# ── AI ────────────────────────────────────────────────────────────────────────

class TestAiRoutes:
    def test_build_defaults_to_graph_mode_and_puts_relations_in_the_prompt(self, client):
        r = client.post("/api/ai/build", json={"query": "What do I need before taking Command Voice?", "doc_ids": ["g1"]})
        assert r.status_code == 200
        body = r.json()
        assert body["response"] == "ECHO ANSWER" and body["retrieval"]["mode"] == "graph"
        reasons = {s["option_id"]: s["reason"] for s in body["sources"]}
        assert reasons["b"] == "named in the question" and reasons["a"] == "prerequisite of Command Voice"
        assert "RELATIONS (rules from the document):" in EchoLLM.last["user"]
        assert "- Command Voice requires Quick Study." in EchoLLM.last["user"]
        assert "included because: prerequisite of Command Voice" in EchoLLM.last["user"]
        assert body["retrieval"]["timings_ms"]["llm"] >= 0

    def test_keyword_mode_sends_no_relations(self, client):
        client.post("/api/ai/build", json={"query": "Command Voice", "doc_ids": ["g1"], "retrieval_mode": "keyword"})
        assert "RELATIONS" not in EchoLLM.last["user"]

    def test_every_answer_stores_how_it_was_grounded(self, client):
        u = client.post("/api/users/", json={"username": "u", "display_name": "U"}).json()
        ch = client.post("/api/characters/", json={"user_id": u["id"], "name": "H"}).json()
        client.post("/api/ai/build", json={"query": "Command Voice", "doc_ids": ["g1"], "character_id": ch["id"]})
        run = client.get(f"/api/ai/sessions/{ch['id']}").json()["sessions"][0]["run"]
        assert run["mode"] == "graph" and run["intent"]["named"] == ["b"] and run["sources"][0]["option_id"] == "b"

    def test_unparsed_documents_and_bad_modes(self, client):
        assert client.post("/api/ai/build", json={"query": "x", "doc_ids": ["nope"]}).status_code == 409
        assert client.post("/api/ai/build", json={"query": "x", "doc_ids": ["g1"], "retrieval_mode": "magic"}).status_code == 422
        assert client.post("/api/ai/build", json={"query": "x", "doc_ids": []}).status_code == 400

    def test_retrieve_compares_modes_without_calling_the_llm(self, client):
        EchoLLM.last = {}
        r = client.post("/api/ai/retrieve", json={"query": "What do I need before taking Command Voice?", "doc_ids": ["g1"],
                                                  "modes": ["keyword", "graph"], "top_k": 3})
        assert r.status_code == 200 and EchoLLM.last == {}
        res = r.json()["results"]
        assert set(res) == {"keyword", "graph"}
        gr = {s["option_id"] for s in res["graph"]["sources"]}
        assert {"b", "a"} <= gr                                  # the named option and its prerequisite, guaranteed in graph mode
        assert res["graph"]["facts"] and res["keyword"]["facts"] == []

    def test_eval_endpoint(self, client):
        r = client.post("/api/ai/eval", json={"doc_id": "g1", "modes": ["keyword", "graph"], "k": 4, "per_kind": 2})
        assert r.status_code == 200
        rep = r.json()
        assert [m["mode"] for m in rep["modes"]] == ["keyword", "graph"] and rep["questions"] > 0
        assert client.post("/api/ai/eval", json={"doc_id": "nope"}).status_code == 409

    def test_critique_reports_what_is_missing_from_the_build(self, client, monkeypatch):
        from app.models.currencies import Currency
        from app.models.documents import Document
        from app.models.sessions import JumpSession
        from app.models.selections import Selection
        db = client.session_factory()
        db.add(Document(id="g1", name="G", filepath="x.pdf", status="parsed"))
        u = client.post("/api/users/", json={"username": "u2", "display_name": "U"}).json()
        ch = client.post("/api/characters/", json={"user_id": u["id"], "name": "H"}).json()
        db.add(JumpSession(id="s1", character_id=ch["id"], doc_id="g1", status="in_progress"))
        db.add(Selection(id="x1", session_id="s1", option_id="c", currency_used="CP", cost_paid=400))
        db.add(Currency(id="w", character_id=ch["id"], currency_name="CP", total_amount=1000))
        db.commit(); db.close()
        r = client.post("/api/ai/critique", json={"session_id": "s1"})
        assert r.status_code == 200, r.text
        assert "Battle Tactics is selected but its prerequisite Command Voice is not" in EchoLLM.last["user"]
        assert r.json()["retrieval"]["mode"] == "graph"
