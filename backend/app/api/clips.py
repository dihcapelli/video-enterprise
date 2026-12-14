"""Cortes de um vídeo longo (Shorts, Reels, TikTok) como itens filhos."""
from __future__ import annotations

from datetime import date
from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel, Field

from ..services import clips as svc
from ..services import events as ev
from ..services import item_talk as talk
from ..services import permissions as perm
from ..services import production as production_svc
from .deps import DB, Me

router = APIRouter(tags=["produção"])


class ClipOpts(BaseModel):
    quantidade: int = Field(default=3, ge=1, le=svc.MAX_CLIPS)
    duracao_s: int = 60
    platform_ids: list[int] = Field(default_factory=list, max_length=10)


class GenerateIn(ClipOpts):
    engine: Literal["auto", "claude", "llm"] = "auto"


class PasteIn(BaseModel):
    resposta: str = Field(min_length=1, max_length=400_000)
    quantidade: int | None = Field(default=None, ge=1, le=svc.MAX_CLIPS)


class ClipIn(BaseModel):
    titulo: str = Field(min_length=1, max_length=160)
    gancho: str = Field(default="", max_length=300)
    roteiro: str = Field(default="", max_length=4000)
    trecho_origem: str = Field(default="", max_length=300)
    texto_na_tela: str = Field(default="", max_length=200)
    chamada_para_o_longo: str = Field(default="", max_length=300)
    platform_id: int | None = None
    planned_publish_date: date | None = None


class CreateIn(BaseModel):
    cortes: list[ClipIn] = Field(min_length=1, max_length=svc.MAX_CLIPS)


@router.get("/items/{item_id}/clips")
def clips_setup(item_id: int, db: DB, me: Me):
    return svc.setup(db, item_id)


@router.post("/items/{item_id}/clips/generate")
def clips_generate(item_id: int, body: GenerateIn, db: DB, me: Me):
    perm.require_item(db, me, item_id)
    return svc.generate(db, item_id, body.model_dump(exclude={"engine"}), body.engine)


@router.post("/items/{item_id}/clips/prompt")
def clips_prompt(item_id: int, body: ClipOpts, db: DB, me: Me):
    perm.require_item(db, me, item_id)
    return svc.manual_prompt(db, item_id, body.model_dump())


@router.post("/items/{item_id}/clips/parse")
def clips_parse(item_id: int, body: PasteIn, db: DB, me: Me):
    perm.require_item(db, me, item_id)
    return {"cortes": svc.parse_pasted(body.resposta, body.quantidade)}


@router.post("/items/{item_id}/clips", status_code=201)
def clips_create(item_id: int, body: CreateIn, db: DB, me: Me):
    it = perm.require_item(db, me, item_id)
    perm.require_channel(db, me, it.channel_id)  # criar itens no time é de quem edita o time
    created = svc.create_children(db, item_id, [c.model_dump() for c in body.cortes])
    for out in created:
        talk.record(db, out["id"], "created", me, to_stage=ev.stage_name(db, out["stage_id"]))
    if created:
        parent = production_svc.to_out(db, svc._item(db, item_id))
        ev.item(db, "item_created", parent, me, f"criou {len(created)} corte(s) do item", to=[])
    return {"created": perm.mark_items(db, me, created)}
