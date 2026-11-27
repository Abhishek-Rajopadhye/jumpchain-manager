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
    doc_id, parser, structurer, llm = client.calls[0]
    assert (parser, structurer, llm) == ("pymupdf", "auto", "")


def test_explicit_structurer_is_passed_to_the_task(client):
    assert _upload(client, structurer="llm", parser="tesseract").status_code == 201
    assert client.calls[0][1:] == ("tesseract", "llm", "")


def test_unknown_structurer_is_rejected_before_anything_is_queued(client):
    r = _upload(client, structurer="magic")
    assert r.status_code == 400 and "Unknown structurer" in r.json()["detail"]
    assert client.calls == []


def test_reparse_with_a_different_structurer(client):
    doc_id = _upload(client).json()["id"]
    client.calls.clear()
    assert client.post(f"/api/documents/{doc_id}/reparse", data={"structurer": "layout"}).status_code == 202
    assert client.calls[0][1:] == ("pymupdf", "layout", "")


# ── LLM provider override ─────────────────────────────────────────────────────

def test_llm_choice_is_passed_on_upload_and_reparse(client):
    doc_id = _upload(client, structurer="vision", llm="gemini").json()["id"]
    assert client.calls[0][1:] == ("pymupdf", "vision", "gemini")
    client.calls.clear()
    assert client.post(f"/api/documents/{doc_id}/reparse", data={"structurer": "llm", "llm": "claude"}).status_code == 202
    assert client.calls[0][1:] == ("pymupdf", "llm", "claude")


def test_unknown_llm_is_rejected_before_anything_is_queued(client):
    r = _upload(client, llm="skynet")
    assert r.status_code == 400 and "Unknown LLM provider" in r.json()["detail"]
    assert client.calls == []
    doc_id = _upload(client).json()["id"]
    client.calls.clear()
    assert client.post(f"/api/documents/{doc_id}/reparse", data={"llm": "skynet"}).status_code == 400
    assert client.calls == []


# ── image uploads ─────────────────────────────────────────────────────────────

def _img(fmt="PNG", size=(300, 400), color=(200, 30, 30), mode="RGB"):
    import io
    from PIL import Image
    buf = io.BytesIO()
    Image.new(mode, size, color).save(buf, format=fmt)
    return buf.getvalue()


def _post_images(c, items, **form):
    return c.post("/api/documents/upload", data=form,
                  files=[("files", (n, d, "application/octet-stream")) for n, d in items])


def _saved_pdf(client, doc_id):
    import fitz
    from app.models.documents import Document
    from app.db.database import get_db
    from app.main import app as fastapi_app
    db = next(fastapi_app.dependency_overrides[get_db]())
    try:
        return fitz.open(db.get(Document, doc_id).filepath)
    finally:
        db.close()


def test_single_png_becomes_an_image_only_pdf(client):
    r = _post_images(client, [("page one.png", _img())])
    assert r.status_code == 201 and r.json()["name"] == "page one"
    pdf = _saved_pdf(client, r.json()["id"])
    assert len(pdf) == 1 and pdf[0].get_text().strip() == "" and len(pdf[0].get_images()) == 1
    assert (round(pdf[0].rect.width), round(pdf[0].rect.height)) == (300, 400)
    assert client.calls[0][1:] == ("pymupdf", "auto", "")


def test_several_images_merge_in_the_order_given(client):
    items = [("a.jpg", _img("JPEG", (100, 200))), ("b.jpeg", _img("JPEG", (110, 210))), ("c.png", _img("PNG", (120, 220)))]
    r = _post_images(client, items, name="Merged")
    assert r.status_code == 201 and r.json()["name"] == "Merged"
    pdf = _saved_pdf(client, r.json()["id"])
    assert [(round(p.rect.width), round(p.rect.height)) for p in pdf] == [(100, 200), (110, 210), (120, 220)]


def test_webp_gif_and_transparent_png_are_accepted(client):
    items = [("a.webp", _img("WEBP")), ("b.gif", _img("GIF", mode="P", color=1)),
             ("c.png", _img("PNG", mode="RGBA", color=(0, 0, 0, 0)))]
    r = _post_images(client, items)
    assert r.status_code == 201 and len(_saved_pdf(client, r.json()["id"])) == 3


def test_a_single_image_can_also_come_through_the_file_field(client):
    r = client.post("/api/documents/upload", files={"file": ("x.jpg", _img("JPEG"), "image/jpeg")})
    assert r.status_code == 201 and len(_saved_pdf(client, r.json()["id"])) == 1


def test_mixing_a_pdf_with_images_is_rejected(client):
    r = client.post("/api/documents/upload", files=[
        ("file", ("a.pdf", b"%PDF-1.4 fake", "application/pdf")), ("files", ("b.png", _img(), "image/png"))])
    assert r.status_code == 400 and "not both" in r.json()["detail"]
    assert client.calls == []


def test_two_pdfs_are_rejected(client):
    r = client.post("/api/documents/upload", files=[
        ("files", ("a.pdf", b"%PDF-1.4 a", "application/pdf")), ("files", ("b.pdf", b"%PDF-1.4 b", "application/pdf"))])
    assert r.status_code == 400 and "one PDF" in r.json()["detail"]


def test_unsupported_extension_is_rejected(client):
    r = _post_images(client, [("notes.txt", b"hello")])
    assert r.status_code == 400 and "notes.txt" in r.json()["detail"] and client.calls == []


def test_a_corrupt_image_is_rejected_with_its_name(client):
    r = _post_images(client, [("ok.png", _img()), ("broken.png", b"not an image")])
    assert r.status_code == 400 and "broken.png" in r.json()["detail"] and client.calls == []


def test_nothing_uploaded_is_a_clear_error(client):
    r = client.post("/api/documents/upload", data={})
    assert r.status_code == 400 and "Upload a PDF" in r.json()["detail"]


def test_an_image_pdf_is_flagged_so_the_user_can_choose_vision(client):
    """The merged PDF has no text layer, so structurer=auto must refuse with the 'AI vision' message."""
    from app.parsers.base import get_parser
    from app.parsers.structuring.pipeline import IMAGE_ONLY_MESSAGE, structure_document
    r = _post_images(client, [("a.png", _img(size=(400, 500))), ("b.png", _img(size=(400, 500)))])
    path = _saved_pdf(client, r.json()["id"]).name
    raw = get_parser("pymupdf").parse(path)
    assert raw.metadata.has_images and not raw.metadata.has_text
    with pytest.raises(ValueError) as exc:
        structure_document(raw, "d", "D", "jumpchain", "pymupdf", structurer="auto")
    assert str(exc.value) == IMAGE_ONLY_MESSAGE


# ── deleting documents ────────────────────────────────────────────────────────

def test_delete_removes_the_files_and_the_vector_collection(client, monkeypatch, tmp_path):
    from pathlib import Path
    docs, images = tmp_path / "docs", tmp_path / "images"
    monkeypatch.setattr("app.core.config.settings.docs_path", str(docs))
    monkeypatch.setattr("app.core.config.settings.images_path", str(images))
    dropped = []
    monkeypatch.setattr("app.rag.vector_store.VectorStore.delete_collection", lambda self: dropped.append(self.doc_id))
    doc_id = _upload(client).json()["id"]
    upload = next(Path(tmp_path).glob(f"{doc_id}_*"))
    (docs).mkdir(); (docs / f"{doc_id}.json").write_text("{}")
    (images / doc_id).mkdir(parents=True); (images / doc_id / "a.png").write_bytes(b"x")
    assert client.delete(f"/api/documents/{doc_id}").status_code == 204
    assert not upload.exists() and not (docs / f"{doc_id}.json").exists() and not (images / doc_id).exists()
    assert dropped == [doc_id]
    assert client.get(f"/api/documents/{doc_id}").status_code == 404


def test_delete_tolerates_files_that_are_already_gone(client, monkeypatch):
    monkeypatch.setattr("app.rag.vector_store.VectorStore.delete_collection", lambda self: None)
    doc_id = _upload(client).json()["id"]
    assert client.delete(f"/api/documents/{doc_id}").status_code == 204


def test_a_document_that_has_been_played_cannot_be_deleted(client, monkeypatch):
    """Used to be an unhandled foreign-key error (HTTP 500) that also left the files half-deleted."""
    doc_id = _upload(client).json()["id"]
    u = client.post("/api/users/", json={"username": "u", "display_name": "U"}).json()
    ch = client.post("/api/characters/", json={"user_id": u["id"], "name": "H"}).json()
    sid = client.post("/api/sessions/", json={"character_id": ch["id"], "doc_id": doc_id}).json()["id"]
    r = client.delete(f"/api/documents/{doc_id}")
    assert r.status_code == 409 and "1 jump session(s)" in r.json()["detail"]
    assert client.get(f"/api/documents/{doc_id}").status_code == 200          # still there
    client.post(f"/api/sessions/{sid}/abandon")                                # abandoned sessions still reference it
    assert client.delete(f"/api/documents/{doc_id}").status_code == 409
