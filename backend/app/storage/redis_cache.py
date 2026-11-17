"""
Redis cache helpers for the parsing pipeline.

Cached keys:
  doc:<doc_id>          → full ParsedDocument JSON  (TTL: 1 hour)
  doc_status:<doc_id>   → parsing status string      (TTL: 24 hours)

All operations are safe to call when Redis is unavailable — they log a
warning and return None / False rather than crashing the request.
"""
from __future__ import annotations

import json
import logging
from typing import Optional

from app.core.config import settings

logger = logging.getLogger(__name__)

_redis_client = None  # lazy singleton


def _get_client():
    global _redis_client
    if _redis_client is None:
        import redis
        _redis_client = redis.from_url(settings.redis_url, decode_responses=True)
    return _redis_client


# ── Document JSON cache ───────────────────────────────────────────────────────

def cache_parsed_document(doc_id: str, doc_json: str) -> bool:
    """Store ParsedDocument JSON in Redis. Returns True on success."""
    try:
        r = _get_client()
        r.set(f"doc:{doc_id}", doc_json, ex=settings.doc_cache_ttl)
        logger.debug("[Cache] Cached doc_id=%s (TTL=%ds)", doc_id, settings.doc_cache_ttl)
        return True
    except Exception as exc:
        logger.warning("[Cache] Failed to cache doc_id=%s: %s", doc_id, exc)
        return False


def get_cached_document(doc_id: str) -> Optional[str]:
    """
    Retrieve a cached ParsedDocument JSON string.
    Returns None on cache miss or Redis failure.
    """
    try:
        r = _get_client()
        data = r.get(f"doc:{doc_id}")
        if data:
            logger.debug("[Cache] HIT doc_id=%s", doc_id)
        else:
            logger.debug("[Cache] MISS doc_id=%s", doc_id)
        return data
    except Exception as exc:
        logger.warning("[Cache] Redis read error for doc_id=%s: %s", doc_id, exc)
        return None


def invalidate_document_cache(doc_id: str) -> None:
    """Remove a document from the cache (e.g. when re-parsed)."""
    try:
        _get_client().delete(f"doc:{doc_id}")
        logger.debug("[Cache] Invalidated doc_id=%s", doc_id)
    except Exception as exc:
        logger.warning("[Cache] Failed to invalidate doc_id=%s: %s", doc_id, exc)


# ── Parse status cache ────────────────────────────────────────────────────────

def set_parse_status(doc_id: str, status: str, progress: float = 0.0) -> None:
    """Cache a quick status string for polling. TTL: 24h."""
    try:
        payload = json.dumps({"status": status, "progress": progress})
        _get_client().set(f"doc_status:{doc_id}", payload, ex=86400)
    except Exception as exc:
        logger.warning("[Cache] Failed to set status for doc_id=%s: %s", doc_id, exc)


def get_parse_status(doc_id: str) -> Optional[dict]:
    """Return cached status dict or None."""
    try:
        raw = _get_client().get(f"doc_status:{doc_id}")
        return json.loads(raw) if raw else None
    except Exception as exc:
        logger.warning("[Cache] Failed to get status for doc_id=%s: %s", doc_id, exc)
        return None
