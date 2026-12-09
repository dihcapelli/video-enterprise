from __future__ import annotations

from sqlalchemy.orm import Session

from ..models import Channel, ProductionItem
from ..repositories import ChannelRepo, DirectorRepo, ItemRepo
from . import alerts as alerts_svc
from . import pipelines as pipelines_svc
from .errors import Invalid, NotFound


def tags_of(c: Channel) -> list[str]:
    return [t for t in c.tags.split(",") if t]


def to_out(session: Session, c: Channel, alerts: list[dict] | None = None) -> dict:
    eff = pipelines_svc.effective_for(session, c)
    items = ItemRepo(session).list(ProductionItem.channel_id == c.id)
    if alerts is None:
        alerts = alerts_svc.channel_alerts(session, c)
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
                  tag: str | None = None, q: str | None = None) -> list[dict]:
    rows = ChannelRepo(session).list(
        Channel.niche == niche if niche else None,
        Channel.status == status if status else None,
        Channel.director_id == director_id if director_id else None,
        Channel.priority == priority if priority else None,
        order_by=Channel.name,
    )
    if tag:
        rows = [c for c in rows if tag.lower() in tags_of(c)]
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
        "platforms": sorted({c.platform for c in rows if c.platform}),
    }


def create(session: Session, data: dict) -> dict:
    _check_director(session, data.get("director_id"))
    pipeline_id = data.pop("pipeline_id", None)
    data["tags"] = ",".join(data.get("tags") or [])
    c = ChannelRepo(session).create(**data)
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
