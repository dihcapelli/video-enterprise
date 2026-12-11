from __future__ import annotations

import json

from sqlalchemy.orm import Session

from ..models import Channel, ChannelCollaborator, ChannelPlatform, ProductionItem
from ..repositories import (
    ChannelRepo,
    CollaboratorRepo,
    DirectorRepo,
    ItemRepo,
    PlatformRepo,
)
from . import alerts as alerts_svc
from . import pipelines as pipelines_svc
from . import platforms as platforms_svc
from . import stage_ai
from .errors import Invalid, NotFound


def tags_of(c: Channel) -> list[str]:
    return [t for t in c.tags.split(",") if t]


def preload(session: Session, channel_ids: list[int]) -> dict:
    """Carrega de uma vez o que to_out precisa de cada time (evita 3 consultas por time na lista)."""
    from ..repositories import PipelineRepo

    pipes = {p.id: p for p in PipelineRepo(session).list()}
    default = next((p for p in pipes.values() if p.is_default), None)
    items: dict[int, list] = {cid: [] for cid in channel_ids}
    plats: dict[int, list] = {cid: [] for cid in channel_ids}
    if channel_ids:
        for it in ItemRepo(session).list(ProductionItem.channel_id.in_(channel_ids), order_by=ProductionItem.id):
            items[it.channel_id].append(it)
        for pl in PlatformRepo(session).list(ChannelPlatform.channel_id.in_(channel_ids),
                                             order_by=[ChannelPlatform.position, ChannelPlatform.id]):
            plats[pl.channel_id].append(pl)
    return {"pipes": pipes, "default": default, "items": items, "plats": plats}


def _effective(session: Session, c: Channel, pre: dict | None):
    if pre is None:
        return pipelines_svc.effective_for(session, c)
    p = pre["pipes"].get(c.pipeline_id) if c.pipeline_id else None
    return p or pre["default"] or pipelines_svc.default(session)


def to_out(session: Session, c: Channel, alerts: list[dict] | None = None, collaborators: list[int] | None = None,
           pre: dict | None = None) -> dict:
    eff = _effective(session, c, pre)
    items = pre["items"].get(c.id, []) if pre else ItemRepo(session).list(ProductionItem.channel_id == c.id)
    if alerts is None:
        alerts = alerts_svc.channel_alerts(session, c)
    plats = []
    for pl in (pre["plats"].get(c.id, []) if pre else platforms_svc.list_for(session, c.id)):
        o = platforms_svc.to_out(pl)
        o["active_items"] = sum(1 for i in items if i.status == "active" and i.platform_id == pl.id)
        plats.append(o)
    return {
        "id": c.id,
        "name": c.name,
        "platform": c.platform,
        "niche": c.niche,
        "status": c.status,
        "priority": c.priority,
        "tags": tags_of(c),
        "notes": c.notes,
        "briefing": stage_ai.parse_briefing(c.briefing),
        "director_id": c.director_id,
        "collaborators": collaborators if collaborators is not None else CollaboratorRepo(session).of_channel(c.id),
        "pipeline_id": c.pipeline_id,
        "effective_pipeline_id": eff.id,
        "effective_pipeline_name": eff.name,
        "uses_custom_pipeline": c.pipeline_id is not None,
        "active_items": sum(1 for i in items if i.status == "active"),
        "done_items": sum(1 for i in items if i.status == "done"),
        "alerts": len(alerts),
        "worst_alert": alerts_svc.worst(alerts),
        "platforms": plats,
        "created_at": c.created_at,
    }


def get(session: Session, channel_id: int) -> Channel:
    c = ChannelRepo(session).get(channel_id)
    if not c:
        raise NotFound("Canal/perfil não encontrado")
    return c


def _check_director(session: Session, director_id: int | None) -> None:
    if director_id is not None and not DirectorRepo(session).get(director_id):
        raise Invalid("Diretor responsável inválido")


PRIORITY_ORDER = {"critical": 0, "high": 1, "medium": 2, "low": 3}


def list_channels(session: Session, niche: str | None = None, status: str | None = None,
                  director_id: int | None = None, priority: str | None = None,
                  tag: str | None = None, q: str | None = None, platform: str | None = None,
                  member_id: int | None = None) -> list[dict]:
    """member_id: times em que o diretor é responsável ou collab."""
    collabs = CollaboratorRepo(session).by_channel()
    rows = ChannelRepo(session).list(
        Channel.niche == niche if niche else None,
        Channel.status == status if status else None,
        Channel.director_id == director_id if director_id else None,
        Channel.priority == priority if priority else None,
        order_by=Channel.name,
    )
    if member_id:
        rows = [c for c in rows if c.director_id == member_id or member_id in collabs.get(c.id, [])]
    if tag:
        rows = [c for c in rows if tag.lower() in tags_of(c)]
    if platform:
        ids = {pl.channel_id for pl in PlatformRepo(session).list(ChannelPlatform.platform == platform)}
        rows = [c for c in rows if c.id in ids]
    if q:
        ql = q.lower()
        rows = [c for c in rows if ql in c.name.lower() or ql in c.niche.lower()]
    all_alerts = alerts_svc.all_alerts(session)
    pre = preload(session, [c.id for c in rows])
    out = [to_out(session, c, [a for a in all_alerts if a.get("channel_id") == c.id], collabs.get(c.id, []), pre)
           for c in rows]
    out.sort(key=lambda c: (c["status"] == "archived", PRIORITY_ORDER.get(c["priority"], 9), c["name"].lower()))
    return out


def facets(session: Session) -> dict:
    rows = ChannelRepo(session).list()
    return {
        "niches": sorted({c.niche for c in rows if c.niche}),
        "tags": sorted({t for c in rows for t in tags_of(c)}),
        "platforms": sorted({pl.platform for pl in PlatformRepo(session).list()}),
    }


def create(session: Session, data: dict) -> dict:
    _check_director(session, data.get("director_id"))
    pipeline_id = data.pop("pipeline_id", None)
    platforms = data.pop("platforms", None) or []
    collaborators = data.pop("collaborators", None) or []
    data["tags"] = ",".join(data.get("tags") or [])
    data["briefing"] = json.dumps(stage_ai.clean_briefing(data.get("briefing")), ensure_ascii=False)
    if platforms:
        data["platform"] = platforms[0]["platform"]
    c = ChannelRepo(session).create(**data)
    for pl in platforms or [{"platform": data.get("platform") or "youtube"}]:
        platforms_svc.create(session, c.id, pl, commit=False)
    if pipeline_id:
        pipelines_svc.assign(session, c, pipeline_id)
    if collaborators:
        _set_collaborators(session, c, collaborators)
    session.commit()
    return to_out(session, c)


def update(session: Session, channel_id: int, data: dict, fields_set: set[str]) -> dict:
    c = get(session, channel_id)
    changes = {k: v for k, v in data.items() if k in fields_set}
    if "director_id" in changes:
        _check_director(session, changes["director_id"])
    if "tags" in changes:
        changes["tags"] = ",".join(changes["tags"] or [])
    if "briefing" in changes:
        changes["briefing"] = json.dumps(stage_ai.clean_briefing(changes["briefing"]), ensure_ascii=False)
    for k in ("name", "platform", "niche", "status", "priority", "notes"):
        if k in changes and changes[k] is None:
            changes.pop(k)
    ChannelRepo(session).update(c, **changes)
    if changes.get("director_id"):
        # O novo responsável deixa de ser collab (já edita tudo).
        repo = CollaboratorRepo(session)
        link = repo.get((c.id, changes["director_id"]))
        if link:
            repo.delete(link)
    session.commit()
    return to_out(session, c)


# ---------------------------------------------------------------- collab
def _set_collaborators(session: Session, c: Channel, director_ids: list[int]) -> None:
    wanted = []
    for did in director_ids:
        if did == c.director_id or did in wanted:
            continue
        if not DirectorRepo(session).get(did):
            raise Invalid(f"Diretor {did} não existe")
        wanted.append(did)
    repo = CollaboratorRepo(session)
    current = {r.director_id: r for r in repo.list(ChannelCollaborator.channel_id == c.id)}
    for did, row in current.items():
        if did not in wanted:
            repo.delete(row)
    for did in wanted:
        if did not in current:
            repo.create(channel_id=c.id, director_id=did)


def set_collaborators(session: Session, channel_id: int, director_ids: list[int]) -> dict:
    c = get(session, channel_id)
    _set_collaborators(session, c, director_ids)
    session.commit()
    return to_out(session, c)


def remove_collaborator(session: Session, channel_id: int, director_id: int) -> dict:
    c = get(session, channel_id)
    repo = CollaboratorRepo(session)
    link = repo.get((channel_id, director_id))
    if link:
        repo.delete(link)
        session.commit()
    return to_out(session, c)


def delete(session: Session, channel_id: int) -> None:
    c = get(session, channel_id)
    custom = c.pipeline_id
    ChannelRepo(session).delete(c)
    # Remove o pipeline específico se ninguém mais o usa.
    if custom:
        p = pipelines_svc.get(session, custom)
        if not p.is_default and not ChannelRepo(session).count(Channel.pipeline_id == custom):
            pipelines_svc.delete(session, custom)
    session.commit()


def overview(session: Session, channel_id: int) -> dict:
    """Visão de departamento: tudo do time num único bloco, separado por plataforma."""
    from datetime import date

    from ..models import Agent, FinanceEntry, Snapshot
    from ..repositories import AgentRepo, FinanceRepo, SnapshotRepo
    from . import kpis as kpis_svc
    from . import production as production_svc
    from . import tasks as tasks_svc

    c = get(session, channel_id)
    plats = platforms_svc.list_for(session, c.id)
    items = production_svc.list_items(session, channel_id=c.id, status="active")
    done = production_svc.list_items(session, channel_id=c.id, status="done")
    tasks = tasks_svc.list_tasks(session, channel_id=c.id)
    alerts = alerts_svc.channel_alerts(session, c)
    stage_names = {s.id: s.name for s in pipelines_svc.effective_for(session, c).stages}
    for it in items:
        it["stage_name"] = stage_names.get(it["stage_id"], "")
    names = {c.id: c.name}

    def latest(platform_id: int | None):
        key = f"channel:{c.id}:platform:{platform_id}" if platform_id else f"channel:{c.id}"
        rows = SnapshotRepo(session).list(Snapshot.scope_key == key, order_by=Snapshot.date.desc())
        return kpis_svc.to_out(session, rows[0], names) if rows else None

    def block(pl):
        pid = pl.id if pl else None
        its = [i for i in items if i["platform_id"] == pid]
        item_ids = {i["id"] for i in its}
        task_ids = {t["id"] for t in tasks if t["platform_id"] == pid}
        return {
            "platform": platforms_svc.to_out(pl) if pl else None,
            "items": its,
            "done_count": sum(1 for i in done if i["platform_id"] == pid),
            "tasks_open": [t for t in tasks if t["platform_id"] == pid and t["status"] == "open"],
            "tasks_done": [t for t in tasks if t["platform_id"] == pid and t["status"] == "done"][:5],
            "alerts": [a for a in alerts if a.get("item_id") in item_ids or a.get("task_id") in task_ids],
            "latest_snapshot": latest(pid),
        }

    month_start = date.today().replace(day=1)
    fin = FinanceRepo(session).list(FinanceEntry.channel_id == c.id, FinanceEntry.date >= month_start)
    agents = AgentRepo(session).list(Agent.channel_id == c.id)
    return {
        "channel": to_out(session, c, alerts),
        "platforms": [block(pl) for pl in plats],
        "general": block(None),
        "alerts": alerts,
        "finance_month": {
            "income": round(sum(e.amount for e in fin if e.kind == "income"), 2),
            "expense": round(sum(e.amount for e in fin if e.kind == "expense"), 2),
        },
        "agents": [{"id": a.id, "name": a.name, "status": a.status, "kind": a.kind,
                    "platform_id": a.platform_id, "last_status": a.last_status} for a in agents],
        "tasks_open_total": sum(1 for t in tasks if t["status"] == "open"),
        "done_total": len(done),
    }
