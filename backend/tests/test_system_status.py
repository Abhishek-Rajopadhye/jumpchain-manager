"""System status endpoint and the probes behind /health and the Settings page."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core import probes
from app.db.database import Base, get_db
import app.models as _models  # noqa: F401
from app.main import app as fastapi_app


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
    yield TestClient(fastapi_app)
    fastapi_app.dependency_overrides.clear()


class Resp:
    def __init__(self, payload=None, status=200):
        self._p, self.status_code = payload or {}, status

    def json(self):
        return self._p

    def raise_for_status(self):
        if self.status_code >= 400:
            raise httpx.HTTPStatusError("x", request=httpx.Request("GET", "http://x"), response=httpx.Response(self.status_code))


def test_model_matching_handles_the_implicit_latest_tag():
    assert probes.model_installed(["llama3:latest"], "llama3")
    assert probes.model_installed(["nomic-embed-text:latest"], "nomic-embed-text")
    assert not probes.model_installed(["llama3:8b"], "llama3")                 # a different tag is not "the same" model
    assert probes.model_installed(["llama3:8b"], "llama3:8b")
    assert not probes.model_installed([], "llama3")


def test_ollama_probe_names_the_models_that_still_need_pulling(monkeypatch):
    monkeypatch.setattr(probes.settings, "ollama_model", "llama3")
    monkeypatch.setattr(probes.settings, "ollama_embed_model", "nomic-embed-text")
    monkeypatch.setattr(probes.settings, "ollama_vision_model", "llama3.2-vision")
    monkeypatch.setattr(probes.httpx, "get", lambda url, **kw: Resp({"models": [{"name": "llama3:latest"}]}))
    r = probes.probe_ollama()
    assert r["ok"] is False and r["detail"] == "missing: nomic-embed-text, llama3.2-vision"
    assert r["models"]["chat"]["installed"] is True and r["models"]["embed"]["installed"] is False


def test_ollama_probe_when_unreachable(monkeypatch):
    def boom(url, **kw):
        raise httpx.ConnectError("refused")
    monkeypatch.setattr(probes.httpx, "get", boom)
    r = probes.probe_ollama()
    assert r["ok"] is False and r["detail"].startswith("unreachable") and r["installed"] == []


def test_status_reports_services_config_and_hides_secrets(client, monkeypatch):
    monkeypatch.setattr("app.api.routes.system.probe_redis", lambda: {"ok": True, "detail": "ok"})
    monkeypatch.setattr("app.api.routes.system.probe_chroma", lambda: {"ok": False, "detail": "http 410"})
    monkeypatch.setattr("app.api.routes.system.probe_ollama", lambda: {"ok": True, "detail": "ok", "installed": [], "models": {}})
    monkeypatch.setattr("app.api.routes.system.settings.llm_plugin", "ollama")
    monkeypatch.setattr("app.api.routes.system.settings.gemini_api_key", "SECRET-KEY-123")
    monkeypatch.setattr("app.api.routes.system.settings.anthropic_api_key", "")
    r = client.get("/api/system/status")
    assert r.status_code == 200
    body = r.json()
    assert body["services"]["database"]["ok"] is True
    assert body["services"]["redis"]["ok"] is True and body["services"]["chroma"]["detail"] == "http 410"
    assert body["ollama"]["ok"] is True
    assert body["config"]["gemini_key_set"] is True and body["config"]["anthropic_key_set"] is False
    assert "SECRET-KEY-123" not in r.text
    assert body["config"]["gemini_model"] == "gemini-3.8-flash"


def test_status_skips_the_ollama_probe_when_another_provider_is_the_default(client, monkeypatch):
    monkeypatch.setattr("app.api.routes.system.probe_redis", lambda: {"ok": True, "detail": "ok"})
    monkeypatch.setattr("app.api.routes.system.probe_chroma", lambda: {"ok": True, "detail": "ok"})
    monkeypatch.setattr("app.api.routes.system.probe_ollama", lambda: pytest.fail("should not be probed"))
    monkeypatch.setattr("app.api.routes.system.settings.llm_plugin", "gemini")
    assert client.get("/api/system/status").json()["ollama"] is None


def test_health_endpoint_uses_the_probes(client, monkeypatch):
    monkeypatch.setattr("app.api.routes.health.probe_redis", lambda: {"ok": True, "detail": "ok"})
    monkeypatch.setattr("app.api.routes.health.probe_chroma", lambda: {"ok": False, "detail": "error: down"})
    r = client.get("/health")
    assert r.status_code == 503 and r.json() == {"status": "degraded", "checks": {"redis": "ok", "chroma": "error: down"}}
    monkeypatch.setattr("app.api.routes.health.probe_chroma", lambda: {"ok": True, "detail": "ok"})
    assert client.get("/health").status_code == 200
