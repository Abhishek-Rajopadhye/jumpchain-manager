"""
System status for the Settings page (read-only).

  GET /api/system/status   service health, the effective configuration (never secrets, only whether a key
                           is set) and, when an Ollama model is configured, which models are actually pulled.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends
from fastapi.concurrency import run_in_threadpool
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.probes import probe_chroma, probe_ollama, probe_redis
from app.db.database import get_db

router = APIRouter(prefix="/api/system", tags=["system"])


@router.get("/status")
async def system_status(db: Session = Depends(get_db)):
    try:
        db.execute(text("SELECT 1"))
        database = {"ok": True, "detail": "ok"}
    except Exception as exc:                                    # noqa: BLE001
        database = {"ok": False, "detail": f"error: {exc}"}

    redis_s = await run_in_threadpool(probe_redis)
    chroma_s = await run_in_threadpool(probe_chroma)
    ollama_s = await run_in_threadpool(probe_ollama) if settings.llm_plugin == "ollama" else None

    return {
        "services": {"database": database, "redis": redis_s, "chroma": chroma_s},
        "ollama": ollama_s,
        "config": {
            "parser_plugin": settings.parser_plugin,
            "structurer": settings.structurer,
            "llm_plugin": settings.llm_plugin,
            "ollama_base_url": settings.ollama_base_url,
            "ollama_model": settings.ollama_model,
            "ollama_embed_model": settings.ollama_embed_model,
            "ollama_vision_model": settings.ollama_vision_model,
            "gemini_model": settings.gemini_model,
            "gemini_embed_model": settings.gemini_embed_model,
            "anthropic_key_set": bool(settings.anthropic_api_key),
            "gemini_key_set": bool(settings.gemini_api_key),
            "doc_cache_ttl": settings.doc_cache_ttl,
        },
    }
