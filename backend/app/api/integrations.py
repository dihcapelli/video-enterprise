"""Chaves de integração (n8n, Make, Zapier...): gestão em Ajustes e rotas para a ferramenta externa."""
from __future__ import annotations

from fastapi import APIRouter
from pydantic import BaseModel, Field

from ..services import integrations as svc
from ..services.errors import Forbidden
from .deps import DB, Me

router = APIRouter(tags=["integrações"])


class KeyIn(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    scopes: list[str] = Field(min_length=1, max_length=len(svc.SCOPES))


class NotifyIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    body: str = Field(default="", max_length=1000)
    channel_id: int | None = None
    director_id: int | None = None
    link: str = Field(default="", max_length=200)


def _human_only(db) -> None:
    # Chaves não passam do controle de escopo até aqui, mas a regra fica explícita.
    if svc.current(db):
        raise Forbidden("Uma chave de integração não gerencia chaves.")


@router.get("/integrations")
def list_keys(db: DB, me: Me):
    _human_only(db)
    return {"keys": svc.list_for(db, me), "scopes": svc.scopes_catalog(),
            "rate_per_min": svc.RATE_PER_MIN, "max_keys": svc.MAX_KEYS}


@router.post("/integrations", status_code=201)
def create_key(body: KeyIn, db: DB, me: Me):
    _human_only(db)
    return svc.create(db, me, body.name, body.scopes)


@router.post("/integrations/{key_id}/revoke")
def revoke_key(key_id: int, db: DB, me: Me):
    _human_only(db)
    return svc.revoke(db, me, key_id)


@router.get("/integrations/me")
def whoami(db: DB, me: Me):
    return svc.whoami(db)


@router.post("/integrations/notify", status_code=201)
def notify(body: NotifyIn, db: DB, me: Me):
    return svc.notify(db, body.title, body.body, body.channel_id, body.director_id, body.link)
