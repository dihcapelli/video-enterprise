"""Itens de produção percorrendo o pipeline. Concluir uma etapa concede XP."""
from __future__ import annotations

import re
from datetime import date, datetime

from sqlalchemy.orm import Session

from ..models import PipelineStage, ProductionItem
from ..models import now as utcnow
from ..repositories import DirectorRepo, ItemRepo, StageRepo
from . import alerts as alerts_svc
from . import channels as channels_svc
from . import directors as directors_svc
from . import item_talk
from . import pipelines as pipelines_svc
from . import platforms as platforms_svc
from . import settings as settings_svc
from . import xp as xp_svc
from .errors import Conflict, Invalid, NotFound


def _now() -> datetime:
    return utcnow()


_NO_STAGE = object()


def clip_info(session: Session, items: list[ProductionItem]) -> tuple[dict[int, int], dict[int, str]]:
    """Quantos cortes cada item tem e o título do item de origem de cada corte (2 consultas)."""
    from sqlalchemy import func, select

    ids = [i.id for i in items]
    counts = dict(session.execute(select(ProductionItem.parent_id, func.count()).where(
        ProductionItem.parent_id.in_(ids)).group_by(ProductionItem.parent_id)).all()) if ids else {}
    pids = {i.parent_id for i in items if i.parent_id}
    titles = dict(session.execute(select(ProductionItem.id, ProductionItem.title).where(
        ProductionItem.id.in_(pids))).all()) if pids else {}
    return counts, titles


def to_out(session: Session, item: ProductionItem, cfg: dict | None = None, comments: int | None = None,
           stage=_NO_STAGE, clips: tuple[dict, dict] | None = None) -> dict:
    """stage: a etapa já carregada (listas passam de um mapa, para não buscar uma por item)."""
    cfg = cfg or settings_svc.get_all(session)
    if stage is _NO_STAGE:
        stage = StageRepo(session).get(item.stage_id) if item.stage_id else None
    data = {c: getattr(item, c) for c in (
        "id", "channel_id", "platform_id", "stage_id", "title", "description", "director_id", "priority",
        "due_date", "blocked", "blocked_reason", "status", "stage_entered_at", "created_at",
        "completed_at", "published_url", "published_url_short", "published_at", "format", "planned_publish_date",
        "parent_id")}
    counts, titles = clips if clips is not None else clip_info(session, [item])
    data["clips"] = counts.get(item.id, 0)
    data["parent_title"] = titles.get(item.parent_id, "") if item.parent_id else ""
    data["published_url"] = data["published_url"] or ""
    data["published_url_short"] = data["published_url_short"] or ""
    data["format"] = data["format"] or ""
    data["comments"] = comments if comments is not None else item_talk.comment_counts(session, [item.id]).get(item.id, 0)
    data["alerts"] = alerts_svc.item_alerts(item, stage, cfg)
    return data


def get(session: Session, item_id: int) -> ProductionItem:
    it = ItemRepo(session).get(item_id)
    if not it:
        raise NotFound("Item não encontrado")
    return it


def list_items(session: Session, channel_id: int | None = None, director_id: int | None = None,
               status: str | None = "active") -> list[dict]:
    rows = ItemRepo(session).list(
        ProductionItem.channel_id == channel_id if channel_id else None,
        ProductionItem.director_id == director_id if director_id else None,
        ProductionItem.status == status if status else None,
        order_by=[ProductionItem.due_date.is_(None), ProductionItem.due_date, ProductionItem.id],
    )
    cfg = settings_svc.get_all(session)
    counts = item_talk.comment_counts(session, [r.id for r in rows])
    stage_ids = {r.stage_id for r in rows if r.stage_id}
    stages = {s.id: s for s in StageRepo(session).list(PipelineStage.id.in_(stage_ids))} if stage_ids else {}
    clips = clip_info(session, rows)
    return [to_out(session, r, cfg, counts.get(r.id, 0), stages.get(r.stage_id) if r.stage_id else None, clips)
            for r in rows]


def board(session: Session, channel_id: int) -> dict:
    """Quadro kanban do canal: colunas = etapas do pipeline efetivo."""
    ch = channels_svc.get(session, channel_id)
    p = pipelines_svc.effective_for(session, ch)
    items = list_items(session, channel_id=channel_id, status="active")
    first = p.stages[0].id if p.stages else None
    cols = []
    for s in p.stages:
        cols.append({
            "stage": {"id": s.id, "name": s.name, "position": s.position,
                      "sla_days": s.sla_days, "xp_reward": s.xp_reward, "agent_id": s.agent_id},
            "items": [i for i in items if (i["stage_id"] or first) == s.id],
        })
    from . import performance as perf_svc

    done = list_items(session, channel_id=channel_id, status="done")[-10:]
    badges = perf_svc.board_badges(session, channel_id)
    for d in done:
        d["performance"] = badges.get(d["id"])
    return {
        "channel": channels_svc.to_out(session, ch),
        "pipeline": {"id": p.id, "name": p.name, "is_default": p.is_default},
        "columns": cols,
        "done": done,
    }


def _stages_for(session: Session, item: ProductionItem):
    ch = channels_svc.get(session, item.channel_id)
    return list(pipelines_svc.effective_for(session, ch).stages), ch


def create(session: Session, data: dict) -> dict:
    ch = channels_svc.get(session, data["channel_id"])
    stages = list(pipelines_svc.effective_for(session, ch).stages)
    if not stages:
        raise Conflict("O pipeline deste canal não tem etapas")
    stage_id = data.pop("stage_id", None)
    platforms_svc.check_belongs(session, data.get("platform_id"), ch.id)
    if stage_id and stage_id not in {s.id for s in stages}:
        raise Invalid("Etapa não pertence ao pipeline do canal")
    if data.get("director_id") and not DirectorRepo(session).get(data["director_id"]):
        raise Invalid("Diretor inválido")
    if data.get("director_id") is None:
        data["director_id"] = ch.director_id
    it = ItemRepo(session).create(stage_id=stage_id or stages[0].id, stage_entered_at=_now(), **data)
    session.commit()
    return to_out(session, it)


def update(session: Session, item_id: int, data: dict, fields_set: set[str]) -> dict:
    it = get(session, item_id)
    changes = {k: v for k, v in data.items() if k in fields_set}
    for k in ("title", "priority", "description", "format"):
        if k in changes and changes[k] is None:
            changes.pop(k)
    if "platform_id" in changes:
        platforms_svc.check_belongs(session, changes["platform_id"], it.channel_id)
    for field in ("published_url", "published_url_short"):
        if field in changes:
            url = (changes[field] or "").strip()
            if url and not re.match(r"^https?://\S+$", url):
                raise Invalid("Link publicado inválido: use o endereço completo (https://...)")
            changes[field] = url
    ItemRepo(session).update(it, **changes)
    session.commit()
    return to_out(session, it)


def delete(session: Session, item_id: int) -> None:
    it = get(session, item_id)
    for child in ItemRepo(session).list(ProductionItem.parent_id == it.id):
        child.parent_id = None  # os cortes continuam; só perdem a ligação com o longo
    ItemRepo(session).delete(it)
    session.commit()


def advance(session: Session, item_id: int, actor_id: int | None) -> dict:
    """Conclui a etapa atual: concede XP (uma única vez por item/etapa) e avança."""
    it = get(session, item_id)
    if it.status != "active":
        raise Conflict("Item já concluído")
    if it.blocked:
        raise Conflict("Item bloqueado: desbloqueie antes de avançar")
    stages, ch = _stages_for(session, it)
    ids = [s.id for s in stages]
    idx = ids.index(it.stage_id) if it.stage_id in ids else 0
    stage = stages[idx]
    if idx + 1 >= len(stages):
        from . import (
            checklist as checklist_svc,  # publicar exige o checklist de risco (se ligado)
        )

        checklist_svc.require(session, it)

    recipient = actor_id or it.director_id or ch.director_id
    awarded, level_up = 0, False
    ref = f"item:{it.id}:stage:{stage.id}"
    if recipient and stage.xp_reward and not xp_svc.already_awarded(session, ref):
        level_up = xp_svc.award(session, recipient, stage.xp_reward, "stage", ref,
                                f"{stage.name} · {it.title}")
        awarded = stage.xp_reward

    if idx + 1 < len(stages):
        it.stage_id = stages[idx + 1].id
        it.stage_entered_at = _now()
    else:
        it.status = "done"
        it.completed_at = _now()
        if not it.published_at:
            it.published_at = date.today()  # dá para corrigir depois na edição do item
    session.commit()
    return {
        "item": to_out(session, it),
        "xp_awarded": awarded,
        "director": directors_svc.to_out(session, directors_svc.get(session, recipient)) if recipient else None,
        "level_up": level_up,
    }


def back(session: Session, item_id: int) -> dict:
    """Volta uma etapa (retrabalho). O XP já ganho não é duplicado ao reavançar."""
    it = get(session, item_id)
    stages, _ = _stages_for(session, it)
    ids = [s.id for s in stages]
    if it.status == "done":
        it.status, it.completed_at = "active", None
        it.stage_id = ids[-1]
    else:
        idx = ids.index(it.stage_id) if it.stage_id in ids else 0
        if idx == 0:
            raise Conflict("Item já está na primeira etapa")
        it.stage_id = ids[idx - 1]
    it.stage_entered_at = _now()
    it.checklist_json = ""  # saiu da última etapa (ou foi reaberto): o checklist vale de novo na volta
    session.commit()
    return to_out(session, it)


def move(session: Session, item_id: int, stage_id: int) -> dict:
    """Reposiciona o item manualmente (sem XP: XP vem de concluir etapas)."""
    it = get(session, item_id)
    stages, _ = _stages_for(session, it)
    if stage_id not in {s.id for s in stages}:
        raise Invalid("Etapa não pertence ao pipeline do canal")
    if it.stage_id != stage_id or it.status == "done":
        it.checklist_json = ""  # reposicionado/reaberto: confirma o checklist de novo ao publicar
    if it.stage_id != stage_id:
        it.stage_id = stage_id
        it.stage_entered_at = _now()
    it.status, it.completed_at = "active", None
    session.commit()
    return to_out(session, it)


def set_blocked(session: Session, item_id: int, blocked: bool, reason: str = "") -> dict:
    it = get(session, item_id)
    it.blocked = blocked
    it.blocked_reason = reason if blocked else ""
    session.commit()
    return to_out(session, it)
