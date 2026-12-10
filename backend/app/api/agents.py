"""Rotas do hub de TI & IA: agentes, modelos, execuções e conexões."""
from __future__ import annotations

from fastapi import APIRouter

from .. import schemas as s
from ..services import agents as agents_svc
from ..services import events as ev
from ..services import permissions as perm
from .deps import DB, Me

router = APIRouter(tags=["ti-ia"])


@router.get("/agents")
def list_agents(db: DB, me: Me, kind: str | None = None, status: str | None = None,
                channel_id: int | None = None, q: str | None = None):
    return perm.mark_agents(db, me, agents_svc.list_agents(db, kind, status, channel_id, q))


@router.get("/agents/meta")
def agents_meta(db: DB):
    """Modelos prontos, ações internas, variáveis de prompt e estado das conexões."""
    from ..services import workers

    return {"templates": agents_svc.TEMPLATES, "stats": agents_svc.stats(db), **agents_svc.environment(db),
            "worker_tools": workers.tools_catalog()}


@router.post("/agents", status_code=201)
def create_agent(body: s.AgentIn, db: DB, me: Me):
    data = body.model_dump()
    perm.require_channel(db, me, data.get("channel_id") or perm.channel_of_platform(db, data.get("platform_id")))
    data["director_id"] = me
    out = agents_svc.create(db, data, me)
    if out.get("channel_id"):
        ev.channel(db, "agent_created", out["channel_id"], me, f'criou o agente "{out["name"]}" no time')
    return perm.mark_agents(db, me, [out])[0]


@router.post("/agents/from-template", status_code=201)
def create_from_template(body: s.FromTemplateIn, db: DB, me: Me):
    perm.require_channel(db, me, body.channel_id or perm.channel_of_platform(db, body.platform_id))
    over = {**body.model_dump(exclude={"template"}), "director_id": me}
    out = agents_svc.create_from_template(db, body.template, me, over)
    if out.get("channel_id"):
        ev.channel(db, "agent_created", out["channel_id"], me, f'criou o agente "{out["name"]}" no time')
    return perm.mark_agents(db, me, [out])[0]


@router.get("/agents/runs")
def recent_runs(db: DB, limit: int = 30):
    return agents_svc.list_runs(db, None, limit)


@router.get("/agents/{agent_id}")
def get_agent(agent_id: int, db: DB, me: Me):
    return perm.mark_agents(db, me, [agents_svc.to_out(db, agents_svc.get(db, agent_id))])[0]


@router.patch("/agents/{agent_id}")
def update_agent(agent_id: int, body: s.AgentPatch, db: DB, me: Me):
    a = perm.require_agent(db, me, agent_id)
    changes = body.model_dump(include=body.model_fields_set)
    new_channel = changes.get("channel_id") or perm.channel_of_platform(db, changes.get("platform_id"))
    if new_channel and new_channel != a.channel_id:
        perm.require_channel(db, me, new_channel)
    if changes.get("director_id") not in (None, me, a.director_id):
        raise perm.Forbidden("Você só pode definir a si mesmo como dono do agente.")
    return perm.mark_agents(db, me, [agents_svc.update(db, agent_id, body.model_dump(), body.model_fields_set)])[0]


@router.delete("/agents/{agent_id}", status_code=204)
def delete_agent(agent_id: int, db: DB, me: Me):
    perm.require_agent(db, me, agent_id)
    agents_svc.delete(db, agent_id)


@router.post("/agents/{agent_id}/duplicate", status_code=201)
def duplicate_agent(agent_id: int, db: DB, me: Me):
    """Qualquer diretor pode copiar um agente; a cópia é dele (sem o time, se não puder editar o time)."""
    copy = agents_svc.duplicate(db, agent_id, me)
    a = agents_svc.get(db, copy["id"])
    a.director_id = me
    ch = perm.ChannelRepo(db).get(a.channel_id) if a.channel_id else None
    if ch and not perm.access_of(db, ch).ok(me):
        a.channel_id, a.platform_id = None, None
    db.commit()
    return perm.mark_agents(db, me, [agents_svc.to_out(db, a)])[0]


@router.post("/agents/{agent_id}/run")
def run_agent(agent_id: int, body: s.RunIn, db: DB, me: Me):
    """Executa agora (síncrono). A resposta traz a execução registrada, com saída ou erro."""
    perm.require_agent(db, me, agent_id)
    return agents_svc.execute(db, agent_id, body.input, me, "manual")


@router.get("/agents/{agent_id}/runs")
def agent_runs(agent_id: int, db: DB, limit: int = 30):
    agents_svc.get(db, agent_id)
    return agents_svc.list_runs(db, agent_id, limit)


@router.delete("/agents/{agent_id}/runs", status_code=204)
def clear_agent_runs(agent_id: int, db: DB, me: Me):
    perm.require_agent(db, me, agent_id)
    agents_svc.clear_runs(db, agent_id)
