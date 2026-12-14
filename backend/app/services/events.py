"""Gatilhos: transforma ações do sistema em avisos legíveis no correio.

As rotas chamam estas funções depois que a ação deu certo. Aqui ficam o texto, o link e
o "ref" (para agrupar repetições); quem recebe é decidido em notifications.emit pelo catálogo.
"""
from __future__ import annotations

from sqlalchemy.orm import Session

from ..repositories import ChannelRepo, DirectorRepo, StageRepo
from . import notifications as notif
from .fmt import br_date


def name(session: Session, director_id: int | None) -> str:
    d = DirectorRepo(session).get(director_id) if director_id else None
    return d.name if d else "Alguém"


def channel_name(session: Session, channel_id: int | None) -> str:
    c = ChannelRepo(session).get(channel_id) if channel_id else None
    return c.name if c else ""


def stage_name(session: Session, stage_id: int | None) -> str:
    st = StageRepo(session).get(stage_id) if stage_id else None
    return st.name if st else ""


# ---------------------------------------------------------------- itens
def item(session: Session, type_: str, it: dict, actor: int | None, text: str, body: str = "",
         to: list[int] | None = None) -> None:
    ch = channel_name(session, it["channel_id"])
    notif.emit(session, type_, f'{name(session, actor)} {text} "{it["title"]}"' + (f" · {ch}" if ch else ""),
               actor=actor, channel_id=it["channel_id"], to=[it.get("director_id"), *(to or [])], body=body,
               link=f"#/production/{it['channel_id']}", ref=f"item:{it['id']}")


def item_assigned(session: Session, it: dict, actor: int | None) -> None:
    if not it.get("director_id") or it["director_id"] == actor:
        return
    ch = channel_name(session, it["channel_id"])
    due = f" · prazo {br_date(it['due_date'])}" if it.get("due_date") else ""
    notif.emit(session, "item_assigned", f'{name(session, actor)} atribuiu a você o item "{it["title"]}"' + (f" · {ch}" if ch else ""),
               actor=actor, channel_id=it["channel_id"], to=it["director_id"], body=f"Etapa: {stage_name(session, it.get('stage_id'))}{due}",
               link=f"#/production/{it['channel_id']}", ref=f"item:{it['id']}:assign")


def item_comment(session: Session, it: dict, actor: int, comment: dict) -> None:
    ch = channel_name(session, it["channel_id"])
    text = comment["text"]
    notif.emit(session, "item_comment", f'{name(session, actor)} comentou em "{it["title"]}"' + (f" · {ch}" if ch else ""),
               actor=actor, channel_id=it["channel_id"], to=[it.get("director_id")],
               body=text if len(text) <= 200 else text[:199] + "…",
               link=f"#/production/{it['channel_id']}", ref=f"item:{it['id']}:comment:{comment['id']}")


ITEM_FIELDS = {"title": "título", "description": "briefing", "format": "formato", "priority": "prioridade", "due_date": "prazo",
               "platform_id": "plataforma", "published_url": "link publicado", "published_url_short": "link do Short", "published_at": "data em que foi ao ar",
               "planned_publish_date": "data de publicação"}


def changed_fields(before: dict, after: dict, labels: dict[str, str]) -> list[str]:
    return [lbl for k, lbl in labels.items() if k in before and before.get(k) != after.get(k)]


# ---------------------------------------------------------------- tarefas
def _task_link(t: dict) -> str:
    return f"#/channels/{t['channel_id']}" if t.get("channel_id") else f"#/module/{t.get('module') or 'ops'}"


def task(session: Session, type_: str, t: dict, actor: int | None, text: str, body: str = "") -> None:
    ch = channel_name(session, t.get("channel_id"))
    notif.emit(session, type_, f'{name(session, actor)} {text} "{t["title"]}"' + (f" · {ch}" if ch else ""),
               actor=actor, channel_id=t.get("channel_id"), to=[t.get("director_id"), t.get("created_by")],
               body=body, link=_task_link(t), ref=f"task:{t['id']}")


def task_assigned(session: Session, t: dict, actor: int | None) -> None:
    if not t.get("director_id") or t["director_id"] == actor:
        return
    due = f"Prazo {br_date(t['due_date'])}" if t.get("due_date") else ""
    notif.emit(session, "task_assigned", f'{name(session, actor)} atribuiu a você a tarefa "{t["title"]}"',
               actor=actor, channel_id=t.get("channel_id"), to=t["director_id"], body=due,
               link=_task_link(t), ref=f"task:{t['id']}:assign")


# ---------------------------------------------------------------- times
def channel(session: Session, type_: str, channel_id: int, actor: int | None, text: str, body: str = "",
            to: int | list[int] | None = None, recipients: set[int] | None = None) -> None:
    ch = channel_name(session, channel_id) or "time"
    notif.emit(session, type_, f'{name(session, actor)} {text} "{ch}"', actor=actor, channel_id=channel_id,
               to=to, body=body, link=f"#/channels/{channel_id}", ref=f"channel:{channel_id}:{type_}",
               recipients=recipients)


def level_up(session: Session, out: dict) -> None:
    d = out.get("director") if out.get("level_up") else None
    if d:
        notif.emit(session, "level_up", f"{d['name']} subiu para o Lv {d['level']['level']}!", actor=d["id"],
                   link="#/office")
