"""Ponto de entrada FastAPI: API em /api, frontend estático em /."""
from __future__ import annotations

import threading
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from . import __version__
from .api import agents as agents_api
from .api import (
    calendar,
    clips,
    core,
    enterprise,
    ideas,
    integrations,
    llm,
    management,
    production,
    radar,
    results,
)
from .api import notifications as notifications_api
from .api.deps import require_login
from .config import FRONTEND_DIR, settings
from .db import SessionLocal, init_db
from .services import agents, performance, platforms, seed, stage_ai
from .services import calendar as calendar_svc
from .services import radar as radar_svc
from .services.errors import DomainError

# Só scripts do próprio Studio; estilos inline (tema) e fontes do Google; imagens externas (thumbs do YouTube);
# conexões externas liberadas para a API configurável em Ajustes → Conexão; nada de ser embutido em outro site.
CSP = ("default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
       "font-src 'self' https://fonts.gstatic.com data:; img-src 'self' data: blob: https:; connect-src 'self' https: http:; "
       "worker-src 'self'; manifest-src 'self'; object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'none'")

def bootstrap(session_factory=SessionLocal, demo: bool | None = None) -> None:
    with session_factory() as session:
        seed.seed_base(session)
        if settings.seed_demo if demo is None else demo:
            seed.seed_demo(session)
        platforms.ensure_platforms(session)
        agents.seed_examples(session, demo=settings.seed_demo if demo is None else demo)
        stage_ai.link_edicao_room(session)


async def agent_scheduler(session_factory=SessionLocal, every: float = 30.0) -> None:
    """Dispara agentes com execução automática (intervalo em minutos) quando vencem."""
    import asyncio
    import logging

    log = logging.getLogger("studio.scheduler")

    def tick() -> None:
        with session_factory() as session:
            # Desempenho no YouTube: 1 coleta por dia (a primeira volta depois da meia-noite de Brasília).
            try:
                if performance.daily_due(session):
                    performance.run_daily(session)
            except Exception:
                log.exception("Falha na coleta diária do YouTube")
            # Calendário: constância e publicações em risco, 1 vez por dia.
            try:
                if calendar_svc.daily_due(session):
                    calendar_svc.run_daily(session)
            except Exception:
                session.rollback()
                log.exception("Falha na conferência diária do calendário")
            # Radar: retoma pesquisas na fila, interrompidas (Studio fechado) ou pausadas por cota que já zerou.
            try:
                todo = radar_svc.pending(session) if performance.yt_svc.api_key() else []
            except Exception:
                log.exception("Falha ao listar pesquisas do Radar")
                todo = []
        for sid in todo:  # cada pesquisa numa thread: não trava os agentes agendados
            threading.Thread(target=radar_svc.run_search, args=(session_factory.kw["bind"], sid), daemon=True).start()
        with session_factory() as session:
            due = agents.due_agents(session)
        for agent_id in due:
            with session_factory() as session:
                try:
                    agents.execute(session, agent_id, "", None, "interval")
                except Exception:
                    log.exception("Falha ao executar agente %s", agent_id)

    while True:
        try:
            await asyncio.to_thread(tick)
        except Exception:
            log.exception("Falha no agendador de agentes")
        await asyncio.sleep(every)


@asynccontextmanager
async def lifespan(app: FastAPI):
    import asyncio
    import os

    task = None
    if app.state.auto_init:
        init_db()
        bootstrap()
        if os.getenv("AGENT_SCHEDULER", "1") == "1":
            task = asyncio.create_task(agent_scheduler())
    yield
    if task:
        task.cancel()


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

    @app.middleware("http")
    async def _security_headers(request: Request, call_next):
        """Cabeçalhos de segurança (auditoria de 11/12/2026, B-06). A CSP vale para o app, não para /api/docs."""
        resp = await call_next(request)
        h = resp.headers
        h.setdefault("X-Content-Type-Options", "nosniff")
        h.setdefault("Referrer-Policy", "same-origin")
        h.setdefault("X-Frame-Options", "DENY")
        h.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        if request.headers.get("x-forwarded-proto", request.url.scheme) == "https":
            h.setdefault("Strict-Transport-Security", "max-age=15552000")
        path = request.url.path
        if not path.startswith(("/api/docs", "/api/redoc", "/docs", "/redoc")):
            h.setdefault("Content-Security-Policy", CSP)
        return resp

    @app.exception_handler(DomainError)
    async def _domain_error(_: Request, exc: DomainError):
        body = {"detail": exc.message}
        if exc.code:
            body["code"] = exc.code
        return JSONResponse(status_code=exc.status, content=body)

    @app.get("/api/health", tags=["sistema"])
    def health():
        return {"status": "ok", "version": __version__}

    # core: rotas públicas (escritório, login, lista de salas) + protegidas rota a rota.
    # Demais módulos exigem diretor logado em todas as rotas (visualização inclusive).
    app.include_router(core.router, prefix="/api")
    for r in (production.router, results.router, ideas.router, radar.router, management.router, agents_api.router, llm.router,
              notifications_api.router, enterprise.router, integrations.router, calendar.router, clips.router):
        app.include_router(r, prefix="/api", dependencies=[Depends(require_login)])

    if settings.serve_frontend and FRONTEND_DIR.exists():
        app.mount("/", StaticFiles(directory=FRONTEND_DIR, html=True), name="frontend")
    return app


app = create_app()
