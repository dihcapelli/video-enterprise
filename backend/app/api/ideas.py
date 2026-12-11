"""Rotas: banco de ideias, outliers e insights.

Todos os diretores veem tudo. Registro de um canal: só quem edita o canal muda ou apaga.
Registro geral (sem canal): qualquer diretor.
"""
from __future__ import annotations

from fastapi import APIRouter

from .. import schemas as s
from ..services import events as ev
from ..services import ideas as ideas_svc
from ..services import item_talk as talk
from ..services import permissions as perm
from ..services import production as production_svc
from ..services import radar as radar_svc
from ..services import youtube as yt_svc
from .deps import DB, Me

router = APIRouter(tags=["ideias"])


def _scope(db, me, *channel_ids):
    for cid in channel_ids:
        if cid:
            perm.require_channel(db, me, cid)


# ---------- outliers ----------
@router.get("/outliers")
def list_outliers(db: DB, channel_id: int | None = None, niche: str | None = None, kind: str | None = None,
                  q: str | None = None):
    return ideas_svc.list_outliers(db, channel_id, niche, kind, q)


@router.post("/outliers", status_code=201)
def create_outlier(body: s.OutlierIn, db: DB, me: Me):
    """Com YOUTUBE_API_KEY e fetch=true, basta o link: o Studio lê os números e calcula o multiplicador."""
    _scope(db, me, body.channel_id)
    yt = (yt_svc.client(on_call=radar_svc.call_logger(db.get_bind(), "outliers"))
          if body.fetch and yt_svc.api_key() and yt_svc.video_id(body.url) else None)
    return ideas_svc.create_outlier(db, body.model_dump(exclude={"fetch"}), me, yt)


@router.patch("/outliers/{outlier_id}")
def update_outlier(outlier_id: int, body: s.OutlierPatch, db: DB, me: Me):
    o = ideas_svc.get_outlier(db, outlier_id)
    data = body.model_dump(exclude_unset=True)
    _scope(db, me, o.channel_id, data.get("channel_id"))
    return ideas_svc.update_outlier(db, outlier_id, data)


@router.post("/outliers/{outlier_id}/refresh")
def refresh_outlier(outlier_id: int, db: DB, me: Me):
    _scope(db, me, ideas_svc.get_outlier(db, outlier_id).channel_id)
    return ideas_svc.refresh_outlier(db, outlier_id, yt_svc.client(on_call=radar_svc.call_logger(db.get_bind(), "outliers")))


@router.delete("/outliers/{outlier_id}", status_code=204)
def delete_outlier(outlier_id: int, db: DB, me: Me):
    _scope(db, me, ideas_svc.get_outlier(db, outlier_id).channel_id)
    ideas_svc.delete_outlier(db, outlier_id)


# ---------- ideias ----------
@router.get("/ideas")
def list_ideas(db: DB, channel_id: int | None = None, status: str | None = None, q: str | None = None):
    return ideas_svc.list_ideas(db, channel_id, status, q)


@router.post("/ideas", status_code=201)
def create_idea(body: s.IdeaIn, db: DB, me: Me):
    _scope(db, me, body.channel_id)
    return ideas_svc.create_idea(db, body.model_dump(), me)


@router.patch("/ideas/{idea_id}")
def update_idea(idea_id: int, body: s.IdeaPatch, db: DB, me: Me):
    i = ideas_svc.get_idea(db, idea_id)
    data = body.model_dump(exclude_unset=True)
    _scope(db, me, i.channel_id, data.get("channel_id"))
    return ideas_svc.update_idea(db, idea_id, data)


@router.post("/ideas/{idea_id}/refs")
def add_idea_ref(idea_id: int, body: s.RefIn, db: DB, me: Me):
    _scope(db, me, ideas_svc.get_idea(db, idea_id).channel_id)
    return ideas_svc.add_reference(db, idea_id, body.url)


@router.post("/ideas/{idea_id}/to-item", status_code=201)
def idea_to_item(idea_id: int, body: s.IdeaToItemIn, db: DB, me: Me):
    """Cria o item de produção (primeira etapa do pipeline do canal) e marca a ideia como "virou item"."""
    i = ideas_svc.get_idea(db, idea_id)
    if i.status == "virou_item" and i.item_id:
        raise ideas_svc.Conflict("Esta ideia já virou item")
    channel_id = body.channel_id or i.channel_id
    if not channel_id:
        raise ideas_svc.Invalid("Escolha o canal/time do item")
    perm.require_channel(db, me, channel_id)
    out = production_svc.create(db, {"channel_id": channel_id, **ideas_svc.item_data_from_idea(i)})
    talk.record(db, out["id"], "created", me, to_stage=ev.stage_name(db, out["stage_id"]))
    ev.item(db, "item_created", out, me, "criou (a partir de uma ideia) o item", to=[])
    return {"item": perm.mark_items(db, me, [out])[0], "idea": ideas_svc.mark_turned_into_item(db, idea_id, out["id"], channel_id)}


@router.delete("/ideas/{idea_id}", status_code=204)
def delete_idea(idea_id: int, db: DB, me: Me):
    _scope(db, me, ideas_svc.get_idea(db, idea_id).channel_id)
    ideas_svc.delete_idea(db, idea_id)


# ---------- insights ----------
@router.get("/insights")
def list_insights(db: DB, channel_id: int | None = None, category: str | None = None):
    return ideas_svc.list_insights(db, channel_id, category)


@router.post("/insights", status_code=201)
def create_insight(body: s.InsightIn, db: DB, me: Me):
    _scope(db, me, body.channel_id)
    return ideas_svc.create_insight(db, body.model_dump(), me)


@router.patch("/insights/{insight_id}")
def update_insight(insight_id: int, body: s.InsightPatch, db: DB, me: Me):
    i = ideas_svc.get_insight(db, insight_id)
    data = body.model_dump(exclude_unset=True)
    _scope(db, me, i.channel_id, data.get("channel_id"))
    return ideas_svc.update_insight(db, insight_id, data)


@router.delete("/insights/{insight_id}", status_code=204)
def delete_insight(insight_id: int, db: DB, me: Me):
    _scope(db, me, ideas_svc.get_insight(db, insight_id).channel_id)
    ideas_svc.delete_insight(db, insight_id)
