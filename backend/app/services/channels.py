from __future__ import annotations

from sqlalchemy.orm import Session

from ..models import Channel, ChannelPlatform, ProductionItem
from ..repositories import ChannelRepo, DirectorRepo, ItemRepo, PlatformRepo
from . import alerts as alerts_svc
from . import pipelines as pipelines_svc
from . import platforms as platforms_svc
from .errors import Invalid, NotFound


def tags_of(c: Channel) -> list[str]:
    return [t for t in c.tags.split(",") if t]


def to_out(session: Session, c: Channel, alerts: list[dict] | None = None) -> dict:
    eff = pipelines_svc.effective_for(session, c)
    items = ItemRepo(session).list(ProductionItem.channel_id == c.id)
    if alerts is None:
        alerts = alerts_svc.channel_alerts(session, c)
    plats = []
    for pl in platforms_svc.list_for(session, c.id):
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
        "director_id": c.director_id,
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
                  tag: str | None = None, q: str | None = None, platform: str | None = None) -> list[dict]:
    rows = ChannelRepo(session).list(
        Channel.niche == niche if niche else None,
        Channel.status == status if status else None,
        Channel.director_id == director_id if director_id else None,
        Channel.priority == priority if priority else None,
        order_by=Channel.name,
    )
    if tag:
        rows = [c for c in rows if tag.lower() in tags_of(c)]
    if platform:
        ids = {pl.channel_id for pl in PlatformRepo(session).list(ChannelPlatform.platform == platform)}
        rows = [c for c in rows if c.id in ids]
    if q:
        ql = q.lower()
        rows = [c for c in rows if ql in c.name.lower() or ql in c.niche.lower()]
    all_alerts = alerts_svc.all_alerts(session)
    out = [to_out(session, c, [a for a in all_alerts if a.get("channel_id") == c.id]) for c in rows]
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
    data["tags"] = ",".join(data.get("tags") or [])
    if platforms:
        data["platform"] = platforms[0]["platform"]
    c = ChannelRepo(session).create(**data)
    for pl in platforms or [{"platform": data.get("platform") or "youtube"}]:
        platforms_svc.create(session, c.id, pl, commit=False)
    if pipeline_id:
        pipelines_svc.assign(session, c, pipeline_id)
    session.commit()
    return to_out(session, c)


def update(session: Session, channel_id: int, data: dict, fields_set: set[str]) -> dict:
    c = get(session, channel_id)
    changes = {k: v for k, v in data.items() if k in fields_set}
    if "director_id" in changes:
        _check_director(session, changes["director_id"])
    if "tags" in changes:
        changes["tags"] = ",".join(changes["tags"] or [])
    for k in ("name", "platform", "niche", "status", "priority", "notes"):
        if k in changes and changes[k] is None:
            changes.pop(k)
    ChannelRepo(session).update(c, **changes)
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
