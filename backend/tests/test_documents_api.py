"""Upload / re-parse endpoints accept and validate the structurer choice."""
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


@pytest.fixture
def client(monkeypatch, tmp_path):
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
    monkeypatch.setattr("app.core.config.settings.uploads_path", str(tmp_path))
    monkeypatch.setattr("app.storage.redis_cache.invalidate_document_cache", lambda *_: None)
    calls = []
    monkeypatch.setattr("app.workers.tasks.parse_document.parse_document_task.delay", lambda *a: calls.append(a))
    c = TestClient(fastapi_app)
    c.calls = calls
    yield c
    fastapi_app.dependency_overrides.clear()


def _upload(c, **form):
    return c.post("/api/documents/upload", files={"file": ("a.pdf", b"%PDF-1.4 fake", "application/pdf")}, data=form)


def test_default_structurer_comes_from_settings(client):
    assert _upload(client).status_code == 201
    doc_id, parser, structurer = client.calls[0]
    assert (parser, structurer) == ("pymupdf", "auto")


def test_explicit_structurer_is_passed_to_the_task(client):
    assert _upload(client, structurer="llm", parser="tesseract").status_code == 201
    assert client.calls[0][1:] == ("tesseract", "llm")


def test_unknown_structurer_is_rejected_before_anything_is_queued(client):
    r = _upload(client, structurer="magic")
    assert r.status_code == 400 and "Unknown structurer" in r.json()["detail"]
    assert client.calls == []


def test_reparse_with_a_different_structurer(client):
    doc_id = _upload(client).json()["id"]
    client.calls.clear()
    assert client.post(f"/api/documents/{doc_id}/reparse", data={"structurer": "layout"}).status_code == 202
    assert client.calls[0][1:] == ("pymupdf", "layout")
