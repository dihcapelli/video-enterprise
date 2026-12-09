"""Avisos visuais: itens bloqueados, atrasados, parados ou estourando SLA de etapa."""
from __future__ import annotations

from datetime import date, datetime

from sqlalchemy.orm import Session

from ..models import Channel, PipelineStage, ProductionItem, Task
from ..models import now as utcnow
from ..repositories import ChannelRepo, ItemRepo, StageRepo, TaskRepo
from . import settings as settings_svc

SEVERITY = {"critical": 3, "warning": 2, "info": 1}


def worst(alerts: list[dict]) -> str | None:
    if not alerts:
        return None
    return max(alerts, key=lambda a: SEVERITY[a["level"]])["level"]


def item_alerts(item: ProductionItem, stage: PipelineStage | None, cfg: dict,
                today: date | None = None, now: datetime | None = None) -> list[dict]:
    if item.status != "active":
        return []
    today = today or date.today()
    now = now or utcnow()
    base = {"item_id": item.id, "channel_id": item.channel_id, "director_id": item.director_id}
    out: list[dict] = []
    if item.blocked:
        reason = f": {item.blocked_reason}" if item.blocked_reason else ""
        out.append({**base, "level": "critical", "type": "blocked", "message": f"Bloqueado{reason}"})
    if item.due_date:
        days = (item.due_date - today).days
        if days < 0:
            out.append({**base, "level": "critical", "type": "overdue",
                        "message": f"Prazo vencido há {-days} dia(s)"})
        elif days <= cfg["due_soon_days"]:
            msg = "Prazo vence hoje" if days == 0 else f"Prazo vence em {days} dia(s)"
            out.append({**base, "level": "warning", "type": "due_soon", "message": msg})
    in_stage = (now - item.stage_entered_at).days
    if stage and stage.sla_days and in_stage > stage.sla_days:
        out.append({**base, "level": "warning", "type": "sla",
                    "message": f"{in_stage} dia(s) em '{stage.name}' (SLA {stage.sla_days})"})
    if in_stage >= cfg["stall_days"] and not item.blocked:
        out.append({**base, "level": "warning", "type": "stalled",
                    "message": f"Parado: sem movimentação há {in_stage} dia(s)"})
    return out


def task_alerts(task: Task, cfg: dict, today: date | None = None) -> list[dict]:
    if task.status != "open" or not task.due_date:
        return []
    today = today or date.today()
    days = (task.due_date - today).days
    base = {"task_id": task.id, "channel_id": task.channel_id, "director_id": task.director_id,
            "module": task.module}
    if days < 0:
        return [{**base, "level": "critical", "type": "task_overdue",
                 "message": f"Tarefa '{task.title}' atrasada {-days} dia(s)"}]
    if days <= cfg["due_soon_days"]:
        return [{**base, "level": "info", "type": "task_due_soon",
                 "message": f"Tarefa '{task.title}' vence em {days} dia(s)"}]
    return []


def all_alerts(session: Session, director_id: int | None = None, channel_id: int | None = None) -> list[dict]:
    cfg = settings_svc.get_all(session)
    stages = {s.id: s for s in StageRepo(session).list()}
    from ..repositories import PlatformRepo
    from . import platforms as platforms_svc

    plats = {p.id: platforms_svc.label(p) for p in PlatformRepo(session).list()}
    channels = {c.id: c for c in ChannelRepo(session).list()}
    out: list[dict] = []

    items = ItemRepo(session).list(
        ProductionItem.status == "active",
        ProductionItem.channel_id == channel_id if channel_id else None,
    )
    active_by_channel: dict[int, int] = {}
    for it in items:
        active_by_channel[it.channel_id] = active_by_channel.get(it.channel_id, 0) + 1
        ch = channels.get(it.channel_id)
        if ch and ch.status == "archived":
            continue
        owner = it.director_id or (ch.director_id if ch else None)
        if director_id and owner != director_id:
            continue
        for a in item_alerts(it, stages.get(it.stage_id), cfg):
            a["title"] = it.title
            a["channel_name"] = ch.name if ch else ""
            a["platform_id"] = it.platform_id
            a["platform_label"] = plats.get(it.platform_id, "")
            out.append(a)

    for t in TaskRepo(session).list(Task.status == "open",
                                    Task.channel_id == channel_id if channel_id else None):
        if director_id and t.director_id not in (None, director_id):
            continue
        for a in task_alerts(t, cfg):
            a["title"] = t.title
            out.append(a)

    for ch in channels.values():
        if channel_id and ch.id != channel_id:
            continue
        if director_id and ch.director_id != director_id:
            continue
        if ch.status == "active" and not active_by_channel.get(ch.id):
            out.append({"level": "info", "type": "no_production", "channel_id": ch.id,
                        "director_id": ch.director_id, "channel_name": ch.name, "title": ch.name,
                        "message": f"Canal '{ch.name}' ativo sem nenhum item em produção"})

    out.sort(key=lambda a: -SEVERITY[a["level"]])
    return out


def channel_alerts(session: Session, channel: Channel) -> list[dict]:
    return all_alerts(session, channel_id=channel.id)
