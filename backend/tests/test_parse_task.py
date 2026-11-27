"""
The Celery parse task, run for real (eagerly): PDF extraction -> structuring -> files on disk -> DB status.
Only Redis and the hand-off to the embedding task are stubbed.

Regression: a function-local `import settings` further down the task made `settings` unbound at the top
(UnboundLocalError), and nothing exercised the task body.
"""
import sys, os, json
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db.database import Base
import app.models as _models  # noqa: F401
from app.models.documents import Document, ParsingJob
from .test_layout_structuring import make_cyoa_pdf
from .test_llm_structurer import ScriptedLLM

TASK = "app.workers.tasks.parse_document"


@pytest.fixture
def env(monkeypatch, tmp_path):
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)
    monkeypatch.setattr(f"{TASK}.SessionLocal", Session)
    monkeypatch.setattr(f"{TASK}.set_parse_status", lambda *a, **k: None)
    monkeypatch.setattr(f"{TASK}.cache_parsed_document", lambda *a, **k: True)
    for name in ("docs_path", "images_path"):
        monkeypatch.setattr(f"app.core.config.settings.{name}", str(tmp_path / name))
    embeds = []
    monkeypatch.setattr("app.workers.tasks.embed_document.embed_document_task.delay", lambda *a: embeds.append(a))

    pdf = tmp_path / "jump.pdf"
    make_cyoa_pdf(str(pdf))
    db = Session()
    db.add(Document(id="doc1", name="Synthetic Jump", filepath=str(pdf), doc_type="jumpchain", status="pending"))
    db.add(ParsingJob(id="job1", doc_id="doc1", status="queued"))
    db.commit(); db.close()

    class Env:
        session = Session
        docs_dir = tmp_path / "docs_path"
        embed_calls = embeds

        def run(self, structurer, parser="pymupdf", llm=""):
            from app.workers.tasks.parse_document import parse_document_task
            return parse_document_task.apply(args=("doc1", parser, structurer, llm)).get()

        def doc(self):
            db = Session()
            try:
                d = db.get(Document, "doc1")
                db.refresh(d)
                return d
            finally:
                db.close()
    return Env()


def test_layout_parse_runs_end_to_end(env):
    result = env.run("layout")
    assert result["status"] == "parsed" and result["options"] == 6
    d = env.doc()
    assert d.status == "parsed" and d.parser_used == "pymupdf+layout"
    saved = json.loads((env.docs_dir / "doc1.json").read_text())
    assert saved["structurer_used"] == "layout" and saved["currencies"][0]["starting_budget"] == 1000.0
    assert env.embed_calls and env.embed_calls[0][0] == "doc1"                      # embedding queued with the configured LLM


def test_auto_is_the_default_choice_and_picks_layout(env):
    assert env.run("auto")["status"] == "parsed"
    assert env.doc().parser_used == "pymupdf+layout"


def test_llm_structurer_gets_the_configured_plugin(env, monkeypatch):
    seen = []
    monkeypatch.setattr("app.llm.base.get_llm", lambda name: (seen.append(name), ScriptedLLM())[1])
    assert env.run("llm")["status"] == "parsed"
    assert seen == [__import__("app.core.config", fromlist=["settings"]).settings.llm_plugin]
    assert env.doc().parser_used == "pymupdf+llm"


def test_per_parse_llm_override_beats_the_configured_default(env, monkeypatch):
    seen = []
    monkeypatch.setattr("app.llm.base.get_llm", lambda name: (seen.append(name), ScriptedLLM())[1])
    assert env.run("llm", llm="gemini")["status"] == "parsed"
    assert seen == ["gemini"]
    assert env.doc().parser_used == "pymupdf+llm"


def test_unusable_choice_fails_cleanly_without_retrying(env):
    result = env.run("not-a-structurer")
    assert result["status"] == "failed" and "Unknown structurer" in result["error"]
    d = env.doc()
    assert d.status == "failed" and "Unknown structurer" in d.error_msg
    assert env.embed_calls == []


def test_layout_on_ocr_output_is_a_clear_failure(env, monkeypatch):
    """Tesseract text has no formatting, so structurer=layout must say so rather than silently return nothing."""
    from app.parsers.schema import RawDocument, RawDocumentMeta, RawPage

    class FakeOcr:
        def parse(self, path):
            return RawDocument(pages=[RawPage(raw_text="some scanned text", page_number=1)],
                               metadata=RawDocumentMeta(title="t", page_count=1, has_text=True))
    monkeypatch.setattr(f"{TASK}.get_parser", lambda name: FakeOcr())
    result = env.run("layout", parser="tesseract")
    assert result["status"] == "failed" and "needs layout information" in result["error"]


# ── the embedding task that parse hands off to ────────────────────────────────

class _EmbedLLM:
    def __init__(self, supports=True):
        self.supports = supports

    def supports_embeddings(self):
        return self.supports

    def embed(self, texts):
        return [[float(len(t)), 1.0] for t in texts]


@pytest.fixture
def embed_env(env, monkeypatch):
    env.run("layout")                                              # produces the parsed JSON the embed task reads
    store = {"upserts": []}

    class FakeStore:
        def __init__(self, doc_id):
            self.doc_id = doc_id

        def reset(self, embedded_with=""):
            store.setdefault("resets", []).append((self.doc_id, embedded_with))

        def upsert(self, ids, embeddings, documents, metadatas):
            assert store.get("resets"), "the collection must be emptied before anything is written"
            store["upserts"].append((self.doc_id, ids, len(embeddings), metadatas))
            return len(ids)
    monkeypatch.setattr("app.workers.tasks.embed_document.SessionLocal", env.session)
    monkeypatch.setattr("app.workers.tasks.embed_document.VectorStore", FakeStore)
    env.store = store
    return env


def _jobs(env):
    from app.models.ai import EmbeddingJob
    db = env.session()
    try:
        return [(j.status, j.llm_plugin) for j in db.query(EmbeddingJob).all()]
    finally:
        db.close()


def test_embed_task_embeds_every_option(embed_env, monkeypatch):
    monkeypatch.setattr("app.workers.tasks.embed_document.get_llm", lambda name: _EmbedLLM())
    from app.workers.tasks.embed_document import embed_document_task
    result = embed_document_task.apply(args=("doc1", "ollama")).get()
    assert result == {"doc_id": "doc1", "status": "done", "chunks": 6}
    doc_id, ids, n_vectors, metas = embed_env.store["upserts"][0]
    assert doc_id == "doc1" and n_vectors == 6 and all(i.startswith("doc1::") for i in ids)
    assert {m["option_title"] for m in metas} >= {"Quick Study", "Slow"}
    assert _jobs(embed_env) == [("done", "ollama")]
    assert embed_env.store["resets"] == [("doc1", "ollama")]        # stale vectors from an earlier parse are dropped first


def test_embed_task_skips_llms_without_embeddings(embed_env, monkeypatch):
    monkeypatch.setattr("app.workers.tasks.embed_document.get_llm", lambda name: _EmbedLLM(supports=False))
    from app.workers.tasks.embed_document import embed_document_task
    assert embed_document_task.apply(args=("doc1", "claude")).get()["status"] == "skipped"
    assert embed_env.store["upserts"] == [] and _jobs(embed_env) == [("skipped", "claude")]
