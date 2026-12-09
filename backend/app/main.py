"""Ponto de entrada FastAPI: API em /api, frontend estático em /."""
from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from . import __version__
from .api import core, management, production
from .config import FRONTEND_DIR, settings
from .db import SessionLocal, init_db
from .services import seed
from .services.errors import DomainError


def bootstrap(session_factory=SessionLocal, demo: bool | None = None) -> None:
    with session_factory() as session:
        seed.seed_base(session)
        if settings.seed_demo if demo is None else demo:
            seed.seed_demo(session)


@asynccontextmanager
async def lifespan(app: FastAPI):
    if app.state.auto_init:
        init_db()
        bootstrap()
    yield


def create_app(auto_init: bool = True) -> FastAPI:
    app = FastAPI(title="Studio 16-bit", version=__version__, lifespan=lifespan,
                  docs_url="/api/docs", openapi_url="/api/openapi.json")
    app.state.auto_init = auto_init

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.exception_handler(DomainError)
    async def _domain_error(_: Request, exc: DomainError):
        return JSONResponse(status_code=exc.status, content={"detail": exc.message})

    @app.get("/api/health", tags=["sistema"])
    def health():
        return {"status": "ok", "version": __version__}

    for r in (core.router, production.router, management.router):
        app.include_router(r, prefix="/api")

    if settings.serve_frontend and FRONTEND_DIR.exists():
        app.mount("/", StaticFiles(directory=FRONTEND_DIR, html=True), name="frontend")
    return app


app = create_app()
