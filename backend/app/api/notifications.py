"""Rotas do quadro de avisos (correio de cada diretor)."""
from __future__ import annotations

from fastapi import APIRouter
from pydantic import BaseModel, Field

from ..services import notifications as notif_svc
from ..services import push as push_svc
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


# ---------------------------------------------------------------- avisos no celular (web push)
class PushKeysIn(BaseModel):
    p256dh: str = Field(min_length=1, max_length=200)
    auth: str = Field(min_length=1, max_length=100)


class PushSubIn(BaseModel):
    endpoint: str = Field(min_length=10, max_length=800)
    keys: PushKeysIn
    device: str = Field(default="", max_length=80)


class PushOffIn(BaseModel):
    endpoint: str = Field(min_length=10, max_length=800)


@router.get("/push")
def push_status(db: DB, me: Me):
    """Chave pública, aparelhos inscritos e o liga/desliga de cada tipo no celular."""
    return push_svc.status(db, me)


@router.post("/push/subscribe", status_code=201)
def push_subscribe(body: PushSubIn, db: DB, me: Me):
    return push_svc.subscribe(db, me, body.endpoint, body.keys.p256dh, body.keys.auth, body.device)


@router.post("/push/unsubscribe", status_code=204)
def push_unsubscribe(body: PushOffIn, db: DB, me: Me):
    push_svc.unsubscribe(db, me, endpoint=body.endpoint)


@router.delete("/push/devices/{sub_id}", status_code=204)
def push_delete(sub_id: int, db: DB, me: Me):
    push_svc.unsubscribe(db, me, sub_id=sub_id)


@router.post("/push/test")
def push_test(db: DB, me: Me):
    return push_svc.send_test(db, me)


@router.put("/push/prefs")
def push_prefs(body: PrefsIn, db: DB, me: Me):
    return {"types": push_svc.set_prefs(db, me, body.prefs)}
