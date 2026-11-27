from fastapi import APIRouter
from fastapi.responses import JSONResponse

from app.core.probes import probe_chroma, probe_redis

router = APIRouter()


@router.get("/health", tags=["infra"])
def health():   # plain def: FastAPI runs it in a worker thread, so the blocking probes don't stall the event loop
    checks = {"redis": probe_redis()["detail"], "chroma": probe_chroma()["detail"]}
    all_ok = all(v == "ok" for v in checks.values())
    return JSONResponse(
        content={"status": "ok" if all_ok else "degraded", "checks": checks},
        status_code=200 if all_ok else 503,
    )
