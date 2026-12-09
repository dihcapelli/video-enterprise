"""Tarefas (produção e módulos transversais). Concluir concede XP configurável."""
from __future__ import annotations

from sqlalchemy.orm import Session

from ..models import Task
from ..models import now as utcnow
from ..repositories import DirectorRepo, TaskRepo
from . import directors as directors_svc
from . import settings as settings_svc
from . import xp as xp_svc
from .errors import Conflict, Invalid, NotFound


def effective_xp(task: Task, cfg: dict) -> int:
    return task.xp if task.xp is not None else int(cfg["task_xp_default"])


def to_out(session: Session, t: Task, cfg: dict | None = None) -> dict:
    cfg = cfg or settings_svc.get_all(session)
    data = {c: getattr(t, c) for c in (
        "id", "title", "description", "module", "director_id", "channel_id", "platform_id", "priority", "xp",
        "due_date", "status", "created_at", "completed_at", "completed_by", "created_by")}
    data["effective_xp"] = effective_xp(t, cfg)
    return data


def get(session: Session, task_id: int) -> Task:
    t = TaskRepo(session).get(task_id)
    if not t:
        raise NotFound("Tarefa não encontrada")
    return t


def list_tasks(session: Session, module: str | None = None, director_id: int | None = None,
               status: str | None = None, channel_id: int | None = None) -> list[dict]:
    rows = TaskRepo(session).list(
        Task.module == module if module else None,
        Task.director_id == director_id if director_id else None,
        Task.status == status if status else None,
        Task.channel_id == channel_id if channel_id else None,
        order_by=[Task.status.desc(), Task.due_date.is_(None), Task.due_date, Task.id.desc()],
    )
    cfg = settings_svc.get_all(session)
    return [to_out(session, t, cfg) for t in rows]


def create(session: Session, data: dict) -> dict:
    if data.get("director_id") and not DirectorRepo(session).get(data["director_id"]):
        raise Invalid("Diretor inválido")
    _platform_scope(session, data)
    t = TaskRepo(session).create(**data)
    session.commit()
    return to_out(session, t)


def update(session: Session, task_id: int, data: dict, fields_set: set[str]) -> dict:
    t = get(session, task_id)
    changes = {k: v for k, v in data.items() if k in fields_set}
    for k in ("title", "module", "priority", "description"):
        if k in changes and changes[k] is None:
            changes.pop(k)
    if "platform_id" in changes or "channel_id" in changes:
        merged = {"channel_id": changes.get("channel_id", t.channel_id),
                  "platform_id": changes.get("platform_id", t.platform_id)}
        _platform_scope(session, merged)
        changes.update(merged)
    TaskRepo(session).update(t, **changes)
    session.commit()
    return to_out(session, t)


def _platform_scope(session: Session, data: dict) -> None:
    """Plataforma implica o time: preenche channel_id e valida a combinação."""
    from . import platforms as platforms_svc

    pid = data.get("platform_id")
    if pid:
        p = platforms_svc.get(session, pid)
        if data.get("channel_id") is None:
            data["channel_id"] = p.channel_id
        elif data["channel_id"] != p.channel_id:
            data["platform_id"] = None  # trocou de time: a plataforma antiga não vale mais


def delete(session: Session, task_id: int) -> None:
    TaskRepo(session).delete(get(session, task_id))
    session.commit()


def complete(session: Session, task_id: int, actor_id: int | None) -> dict:
    t = get(session, task_id)
    if t.status == "done":
        raise Conflict("Tarefa já concluída")
    cfg = settings_svc.get_all(session)
    recipient = actor_id or t.director_id
    amount = effective_xp(t, cfg)
    level_up = False
    if recipient and amount:
        level_up = xp_svc.award(session, recipient, amount, "task", f"task:{t.id}", t.title)
    t.status = "done"
    t.completed_at = utcnow()
    t.completed_by = recipient
    session.commit()
    return {
        "task": to_out(session, t, cfg),
        "xp_awarded": amount if recipient else 0,
        "director": directors_svc.to_out(session, directors_svc.get(session, recipient)) if recipient else None,
        "level_up": level_up,
    }


def reopen(session: Session, task_id: int) -> dict:
    """Reabre a tarefa e estorna o XP concedido (mantém o histórico auditável)."""
    t = get(session, task_id)
    if t.status != "done":
        raise Conflict("Tarefa não está concluída")
    xp_svc.revoke(session, f"task:{t.id}", f"Estorno: {t.title}")
    t.status, t.completed_at, t.completed_by = "open", None, None
    session.commit()
    return to_out(session, t)
