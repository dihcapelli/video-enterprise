from __future__ import annotations

import json
import re

from sqlalchemy.orm import Session

from ..models import Director
from ..repositories import DirectorRepo, XpRepo
from . import auth, xp
from .errors import Conflict, Invalid, NotFound, Unauthorized

APPEARANCE_KEYS = {
    "body", "skin", "hair", "hair_color", "eyes", "eye_color", "mouth", "facial", "top", "top_color",
    "bottom", "bottom_color", "shoes", "shoes_color", "accessory", "accessory_color",
}
_OPTION = re.compile(r"^[a-z0-9_]{1,24}$")
_COLOR = re.compile(r"^#[0-9a-fA-F]{6}$")


def clean_appearance(data: dict | None) -> str:
    """Guarda só chaves conhecidas com valores simples (opção ou cor #rrggbb)."""
    out = {}
    for key, value in (data or {}).items():
        if key not in APPEARANCE_KEYS or not isinstance(value, str):
            continue
        if not (_OPTION.match(value) or _COLOR.match(value)):
            raise Invalid(f"Valor inválido para {key}")
        out[key] = value
    return json.dumps(out)


def appearance_of(d: Director) -> dict:
    try:
        return json.loads(d.appearance or "{}")
    except json.JSONDecodeError:
        return {}


def to_out(session: Session, d: Director) -> dict:
    return {
        "id": d.id,
        "name": d.name,
        "title": d.title,
        "color": d.color,
        "sprite": d.sprite,
        "slot": d.slot,
        "appearance": appearance_of(d),
        "has_password": bool(d.password_hash),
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


def next_free_slot(used: set[int]) -> int:
    """Menor número de sala livre (reaproveita salas de diretores que saíram)."""
    return next(s for s in range(1, len(used) + 2) if s not in used)


def create(session: Session, data: dict, actor: int | None = None) -> dict:
    """Contrata um diretor (sem limite de quantidade).

    Só o primeiro diretor da instalação pode ser criado sem login. Depois disso, quem contrata
    precisa ser um diretor logado: sem esta regra, qualquer visitante do endereço público
    poderia criar uma sala com senha própria e ganhar acesso a todos os dados.
    """
    repo = DirectorRepo(session)
    used = {d.slot for d in repo.list()}
    if used and not actor:
        raise Unauthorized("Entre na sua sala para contratar um novo diretor.")
    slot = data.pop("slot", None)
    if slot is None:
        slot = next_free_slot(used)
    elif slot in used:
        raise Conflict(f"A sala {slot} já está ocupada")
    password = data.pop("password", None)
    auth.check_strength(password or "")
    data["appearance"] = clean_appearance(data.get("appearance"))
    d = repo.create(slot=slot, password_hash=auth.hash_password(password), **data)
    session.commit()
    return to_out(session, d)


def update(session: Session, director_id: int, data: dict) -> dict:
    d = get(session, director_id)
    data = {k: v for k, v in data.items() if v is not None}
    if "appearance" in data:
        data["appearance"] = clean_appearance(data["appearance"])
    DirectorRepo(session).update(d, **data)
    session.commit()
    return to_out(session, d)


def delete(session: Session, director_id: int) -> None:
    DirectorRepo(session).delete(get(session, director_id))
    session.commit()


def xp_history(session: Session, director_id: int, limit: int = 20):
    get(session, director_id)
    return XpRepo(session).recent(director_id, limit)
