from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from app.core.config import settings
from app.services.errors import DomainError
from app.api.routes import health, documents, characters, sessions, ai
from app.api.routes import users, jumpchains, jump, system, graph

@asynccontextmanager
async def lifespan(_app: FastAPI):
    from app.db.database import engine
    from app.db.schema_upgrade import ensure_schema
    ensure_schema(engine)
    yield


app = FastAPI(
    lifespan=lifespan,
    title="Jumpchain / CYOA Management Platform",
    version="5.0.0",
    description="Full-stack platform for parsing, managing, and AI-assisted Jumpchain adventures.",
)

@app.exception_handler(DomainError)
async def domain_error_handler(_request: Request, exc: DomainError):
    """Services raise DomainError; every route gets the same {detail} body the old HTTPExceptions produced."""
    return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})


app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(health.router)
app.include_router(users.router)
app.include_router(documents.router)
app.include_router(characters.router)
app.include_router(jumpchains.router)
app.include_router(sessions.router)
app.include_router(jump.router)
app.include_router(ai.router)
app.include_router(system.router)
app.include_router(graph.router)


@app.get("/", tags=["infra"])
async def root():
    return {"name": "Jumpchain API", "version": "5.0.0", "docs": "/docs"}
