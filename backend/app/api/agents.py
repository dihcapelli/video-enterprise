"""Rotas do hub de TI & IA: agentes, modelos, execuções e conexões."""
from __future__ import annotations

from fastapi import APIRouter

from .. import schemas as s
from ..services import agents as agents_svc
from .deps import DB, Actor

router = APIRouter(tags=["ti-ia"])


@router.get("/agents")
def list_agents(db: DB, kind: str | None = None, status: str | None = None,
                channel_id: int | None = None, q: str | None = None):
    return agents_svc.list_agents(db, kind, status, channel_id, q)


@router.get("/agents/meta")
def agents_meta(db: DB):
    """Modelos prontos, ações internas, variáveis de prompt e estado das conexões."""
    from ..services import workers

    return {"templates": agents_svc.TEMPLATES, "stats": agents_svc.stats(db), **agents_svc.environment(db),
            "worker_tools": workers.tools_catalog()}


@router.post("/agents", status_code=201)
def create_agent(body: s.AgentIn, db: DB, actor: Actor):
    return agents_svc.create(db, body.model_dump(), actor)


@router.post("/agents/from-template", status_code=201)
def create_from_template(body: s.FromTemplateIn, db: DB, actor: Actor):
    return agents_svc.create_from_template(db, body.template, actor, body.model_dump(exclude={"template"}))


@router.get("/agents/runs")
def recent_runs(db: DB, limit: int = 30):
    return agents_svc.list_runs(db, None, limit)


@router.get("/agents/{agent_id}")
def get_agent(agent_id: int, db: DB):
    return agents_svc.to_out(db, agents_svc.get(db, agent_id))


@router.patch("/agents/{agent_id}")
def update_agent(agent_id: int, body: s.AgentPatch, db: DB):
    return agents_svc.update(db, agent_id, body.model_dump(), body.model_fields_set)


@router.delete("/agents/{agent_id}", status_code=204)
def delete_agent(agent_id: int, db: DB):
    agents_svc.delete(db, agent_id)


@router.post("/agents/{agent_id}/duplicate", status_code=201)
def duplicate_agent(agent_id: int, db: DB, actor: Actor):
    return agents_svc.duplicate(db, agent_id, actor)


@router.post("/agents/{agent_id}/run")
def run_agent(agent_id: int, body: s.RunIn, db: DB, actor: Actor):
    """Executa agora (síncrono). A resposta traz a execução registrada, com saída ou erro."""
    return agents_svc.execute(db, agent_id, body.input, actor, "manual")


@router.get("/agents/{agent_id}/runs")
def agent_runs(agent_id: int, db: DB, limit: int = 30):
    agents_svc.get(db, agent_id)
    return agents_svc.list_runs(db, agent_id, limit)


@router.delete("/agents/{agent_id}/runs", status_code=204)
def clear_agent_runs(agent_id: int, db: DB):
    agents_svc.clear_runs(db, agent_id)
