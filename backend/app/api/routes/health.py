from fastapi import APIRouter
from fastapi.responses import JSONResponse
import redis as redis_lib
from app.core.config import settings

router = APIRouter()


@router.get("/health", tags=["infra"])
async def health():
    checks = {}

    # Redis
    try:
        r = redis_lib.from_url(settings.redis_url, socket_timeout=2)
        r.ping()
        checks["redis"] = "ok"
    except Exception as e:
        checks["redis"] = f"error: {e}"

    # ChromaDB
    try:
        import httpx
        status = None
        for path in ("/api/v2/heartbeat", "/api/v1/heartbeat"):  # 1.x first, then 0.5.x
            status = httpx.get(f"{settings.chroma_url}{path}", timeout=2).status_code
            if status == 200:
                break
        checks["chroma"] = "ok" if status == 200 else f"http {status}"
    except Exception as e:
        checks["chroma"] = f"error: {e}"

    all_ok = all(v == "ok" for v in checks.values())
    return JSONResponse(
        content={"status": "ok" if all_ok else "degraded", "checks": checks},
        status_code=200 if all_ok else 503,
    )
