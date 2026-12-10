"""Rotas do quadro de avisos (correio de cada diretor)."""
from __future__ import annotations

from fastapi import APIRouter
from pydantic import BaseModel, Field

from ..services import notifications as notif_svc
from .deps import DB, Me

router = APIRouter(tags=["avisos"])


class ReadIn(BaseModel):
    ids: list[int] | None = Field(default=None, max_length=500)  # vazio/None = todos
    unread: bool = False  # True = marcar como não lido


class MessageIn(BaseModel):
    to_id: int
    text: str = Field(min_length=1, max_length=500)


class PrefsIn(BaseModel):
    prefs: dict[str, bool]


@router.get("/notifications")
def inbox(db: DB, me: Me, category: str | None = None, unread: bool = False, limit: int = 50,
          before_id: int | None = None):
    return notif_svc.inbox(db, me, category, unread, limit, before_id)


@router.get("/notifications/summary")
def summary(db: DB, me: Me):
    return notif_svc.summary(db, me)


@router.post("/notifications/send", status_code=201)
def send(body: MessageIn, db: DB, me: Me):
    """Manda uma mensagem direta para outro diretor (as caixas de correio do escritório)."""
    return notif_svc.send_message(db, me, body.to_id, body.text)


@router.post("/notifications/read")
def mark_read(body: ReadIn, db: DB, me: Me):
    return notif_svc.mark_read(db, me, body.ids, body.unread)


@router.delete("/notifications/read")
def clear_read(db: DB, me: Me):
    return notif_svc.delete_read(db, me)


@router.get("/notifications/types")
def types(db: DB, me: Me):
    """Catálogo de tipologias (gatilho, público, categoria) com o liga/desliga do diretor."""
    return {"categories": notif_svc.CATEGORIES, "types": notif_svc.types_for(db, me)}


@router.put("/notifications/prefs")
def set_prefs(body: PrefsIn, db: DB, me: Me):
    return {"categories": notif_svc.CATEGORIES, "types": notif_svc.set_prefs(db, me, body.prefs)}
