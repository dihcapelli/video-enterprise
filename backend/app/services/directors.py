from __future__ import annotations

from sqlalchemy.orm import Session

from ..config import settings as app_settings
from ..models import Director
from ..repositories import DirectorRepo, XpRepo
from . import xp
from .errors import Conflict, NotFound


def to_out(session: Session, d: Director) -> dict:
    return {
        "id": d.id,
        "name": d.name,
        "title": d.title,
        "color": d.color,
        "sprite": d.sprite,
        "slot": d.slot,
        "created_at": d.created_at,
        "level": xp.progress_for(session, d.id),
    }


def list_directors(session: Session) -> list[dict]:
    return [to_out(session, d) for d in DirectorRepo(session).list(order_by=Director.slot)]


def get(session: Session, director_id: int) -> Director:
    d = DirectorRepo(session).get(director_id)
    if not d:
        raise NotFound("Diretor não encontrado")
    return d


def create(session: Session, data: dict) -> dict:
    repo = DirectorRepo(session)
    used = {d.slot for d in repo.list()}
    if len(used) >= app_settings.max_directors:
        raise Conflict(f"Limite de {app_settings.max_directors} diretores atingido")
    slot = data.pop("slot", None)
    if slot is None:
        slot = next(s for s in range(1, app_settings.max_directors + 1) if s not in used)
    elif slot in used:
        raise Conflict(f"A sala {slot} já está ocupada")
    d = repo.create(slot=slot, **data)
    session.commit()
    return to_out(session, d)


def update(session: Session, director_id: int, data: dict) -> dict:
    d = get(session, director_id)
    DirectorRepo(session).update(d, **{k: v for k, v in data.items() if v is not None})
    session.commit()
    return to_out(session, d)


def delete(session: Session, director_id: int) -> None:
    DirectorRepo(session).delete(get(session, director_id))
    session.commit()


def xp_history(session: Session, director_id: int, limit: int = 20):
    get(session, director_id)
    return XpRepo(session).recent(director_id, limit)
