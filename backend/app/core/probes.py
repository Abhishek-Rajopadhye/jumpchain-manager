"""
Blocking health probes for the services the app depends on. Each returns quickly (short timeouts) and
never raises; callers run them in a worker thread (`run_in_threadpool`) so they cannot stall the event loop.
"""
from __future__ import annotations

import httpx

from app.core.config import settings


def probe_redis() -> dict:
    try:
        import redis
        redis.from_url(settings.redis_url, socket_timeout=2).ping()
        return {"ok": True, "detail": "ok"}
    except Exception as exc:                                    # noqa: BLE001 - report, don't raise
        return {"ok": False, "detail": f"error: {exc}"}


def probe_chroma() -> dict:
    try:
        status = None
        for path in ("/api/v2/heartbeat", "/api/v1/heartbeat"):  # 1.x first, then 0.5.x
            status = httpx.get(f"{settings.chroma_url}{path}", timeout=2).status_code
            if status == 200:
                break
        return {"ok": status == 200, "detail": "ok" if status == 200 else f"http {status}"}
    except Exception as exc:                                    # noqa: BLE001
        return {"ok": False, "detail": f"error: {exc}"}


def model_installed(installed: list[str], wanted: str) -> bool:
    """'llama3' is satisfied by 'llama3:latest'; a name with an explicit tag must match exactly."""
    if wanted in installed:
        return True
    return ":" not in wanted and f"{wanted}:latest" in installed


def probe_ollama() -> dict:
    """Is Ollama reachable, and are the chat / embedding / vision models the app is configured for pulled?"""
    wanted = {"chat": settings.ollama_model, "embed": settings.ollama_embed_model, "vision": settings.ollama_vision_model}
    try:
        resp = httpx.get(f"{settings.ollama_base_url.rstrip('/')}/api/tags", timeout=2)
        resp.raise_for_status()
        installed = [m.get("name", "") for m in resp.json().get("models", [])]
    except Exception as exc:                                    # noqa: BLE001
        return {"ok": False, "detail": f"unreachable: {exc}", "installed": [],
                "models": {k: {"name": v, "installed": False} for k, v in wanted.items()}}
    models = {k: {"name": v, "installed": model_installed(installed, v)} for k, v in wanted.items()}
    missing = [m["name"] for m in models.values() if not m["installed"]]
    return {"ok": not missing, "detail": "ok" if not missing else "missing: " + ", ".join(missing),
            "installed": installed, "models": models}
