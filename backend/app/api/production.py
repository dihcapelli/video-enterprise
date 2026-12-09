"""Rotas: canais/perfis, pipelines, itens de produção."""
from __future__ import annotations

from fastapi import APIRouter

from .. import schemas as s
from ..services import channels as channels_svc
from ..services import pipelines as pipelines_svc
from ..services import platforms as platforms_svc
from ..services import production as production_svc
from .deps import DB, Actor

router = APIRouter()


# ---------- canais ----------
@router.get("/channels", response_model=list[s.ChannelOut], tags=["canais"])
def list_channels(db: DB, niche: str | None = None, status: str | None = None,
                  director_id: int | None = None, priority: str | None = None,
                  tag: str | None = None, q: str | None = None, platform: str | None = None):
    return channels_svc.list_channels(db, niche, status, director_id, priority, tag, q, platform)


@router.get("/channels/facets", tags=["canais"])
def channel_facets(db: DB):
    return channels_svc.facets(db)


@router.post("/channels", response_model=s.ChannelOut, status_code=201, tags=["canais"])
def create_channel(body: s.ChannelIn, db: DB):
    return channels_svc.create(db, body.model_dump())


@router.get("/channels/{channel_id}", response_model=s.ChannelOut, tags=["canais"])
def get_channel(channel_id: int, db: DB):
    return channels_svc.to_out(db, channels_svc.get(db, channel_id))


@router.patch("/channels/{channel_id}", response_model=s.ChannelOut, tags=["canais"])
def update_channel(channel_id: int, body: s.ChannelPatch, db: DB):
    return channels_svc.update(db, channel_id, body.model_dump(), body.model_fields_set)


@router.delete("/channels/{channel_id}", status_code=204, tags=["canais"])
def delete_channel(channel_id: int, db: DB):
    channels_svc.delete(db, channel_id)


@router.put("/channels/{channel_id}/pipeline", response_model=s.ChannelOut, tags=["canais"])
def assign_pipeline(channel_id: int, body: s.AssignPipelineIn, db: DB):
    ch = channels_svc.get(db, channel_id)
    pipelines_svc.assign(db, ch, body.pipeline_id)
    db.commit()
    return channels_svc.to_out(db, ch)


@router.post("/channels/{channel_id}/pipeline/customize", response_model=s.PipelineOut, tags=["canais"])
def customize_pipeline(channel_id: int, db: DB):
    """Cria um pipeline exclusivo para o canal copiando o atual (padrão ou não)."""
    ch = channels_svc.get(db, channel_id)
    p = pipelines_svc.customize_for_channel(db, ch)
    db.commit()
    return pipelines_svc.to_out(db, p)


@router.get("/channels/{channel_id}/overview", tags=["canais"])
def channel_overview(channel_id: int, db: DB):
    """Departamento completo: tarefas, produção, KPIs e avisos separados por plataforma."""
    return channels_svc.overview(db, channel_id)


@router.get("/channels/{channel_id}/platforms", response_model=list[s.PlatformOut], tags=["canais"])
def list_platforms(channel_id: int, db: DB):
    channels_svc.get(db, channel_id)
    return [platforms_svc.to_out(p) for p in platforms_svc.list_for(db, channel_id)]


@router.post("/channels/{channel_id}/platforms", response_model=s.PlatformOut, status_code=201, tags=["canais"])
def add_platform(channel_id: int, body: s.PlatformIn, db: DB):
    return platforms_svc.to_out(platforms_svc.create(db, channel_id, body.model_dump()))


@router.patch("/platforms/{platform_id}", response_model=s.PlatformOut, tags=["canais"])
def update_platform(platform_id: int, body: s.PlatformPatch, db: DB):
    return platforms_svc.to_out(platforms_svc.update(db, platform_id, body.model_dump()))


@router.delete("/platforms/{platform_id}", status_code=204, tags=["canais"])
def delete_platform(platform_id: int, db: DB):
    platforms_svc.delete(db, platform_id)


@router.get("/channels/{channel_id}/board", tags=["produção"])
def channel_board(channel_id: int, db: DB):
    return production_svc.board(db, channel_id)


# ---------- pipelines ----------
@router.get("/pipelines", response_model=list[s.PipelineOut], tags=["pipelines"])
def list_pipelines(db: DB):
    return pipelines_svc.list_pipelines(db)


@router.post("/pipelines", response_model=s.PipelineOut, status_code=201, tags=["pipelines"])
def create_pipeline(body: s.PipelineIn, db: DB):
    if not body.stages and not body.clone_from:
        body.clone_from = pipelines_svc.default(db).id
    p = pipelines_svc.create(db, body.name, body.description,
                             [st.model_dump() for st in body.stages], body.clone_from)
    db.commit()
    return pipelines_svc.to_out(db, p)


@router.get("/pipelines/{pipeline_id}", response_model=s.PipelineOut, tags=["pipelines"])
def get_pipeline(pipeline_id: int, db: DB):
    return pipelines_svc.to_out(db, pipelines_svc.get(db, pipeline_id))


@router.patch("/pipelines/{pipeline_id}", response_model=s.PipelineOut, tags=["pipelines"])
def update_pipeline(pipeline_id: int, body: s.PipelinePatch, db: DB):
    p = pipelines_svc.update(db, pipeline_id, body.model_dump())
    db.commit()
    return pipelines_svc.to_out(db, p)


@router.post("/pipelines/{pipeline_id}/default", response_model=s.PipelineOut, tags=["pipelines"])
def make_default(pipeline_id: int, db: DB):
    p = pipelines_svc.set_default(db, pipeline_id)
    db.commit()
    return pipelines_svc.to_out(db, p)


@router.delete("/pipelines/{pipeline_id}", status_code=204, tags=["pipelines"])
def delete_pipeline(pipeline_id: int, db: DB):
    pipelines_svc.delete(db, pipeline_id)
    db.commit()


@router.post("/pipelines/{pipeline_id}/stages", response_model=s.PipelineOut, status_code=201,
             tags=["pipelines"])
def add_stage(pipeline_id: int, body: s.StageIn, db: DB):
    pipelines_svc.add_stage(db, pipeline_id, body.model_dump())
    db.commit()
    return pipelines_svc.to_out(db, pipelines_svc.get(db, pipeline_id))


@router.put("/pipelines/{pipeline_id}/stages/order", response_model=s.PipelineOut, tags=["pipelines"])
def reorder_stages(pipeline_id: int, body: s.ReorderIn, db: DB):
    p = pipelines_svc.reorder(db, pipeline_id, body.stage_ids)
    db.commit()
    return pipelines_svc.to_out(db, p)


@router.patch("/stages/{stage_id}", response_model=s.StageOut, tags=["pipelines"])
def update_stage(stage_id: int, body: s.StagePatch, db: DB):
    st = pipelines_svc.update_stage(db, stage_id, body.model_dump())
    db.commit()
    return st


@router.delete("/stages/{stage_id}", status_code=204, tags=["pipelines"])
def delete_stage(stage_id: int, db: DB):
    pipelines_svc.delete_stage(db, stage_id)
    db.commit()


# ---------- itens ----------
@router.get("/items", response_model=list[s.ItemOut], tags=["produção"])
def list_items(db: DB, channel_id: int | None = None, director_id: int | None = None,
               status: str | None = "active"):
    return production_svc.list_items(db, channel_id, director_id, status or None)


@router.post("/items", response_model=s.ItemOut, status_code=201, tags=["produção"])
def create_item(body: s.ItemIn, db: DB):
    return production_svc.create(db, body.model_dump())


@router.patch("/items/{item_id}", response_model=s.ItemOut, tags=["produção"])
def update_item(item_id: int, body: s.ItemPatch, db: DB):
    return production_svc.update(db, item_id, body.model_dump(), body.model_fields_set)


@router.delete("/items/{item_id}", status_code=204, tags=["produção"])
def delete_item(item_id: int, db: DB):
    production_svc.delete(db, item_id)


@router.post("/items/{item_id}/advance", response_model=s.AdvanceOut, tags=["produção"])
def advance_item(item_id: int, db: DB, actor: Actor):
    return production_svc.advance(db, item_id, actor)


@router.post("/items/{item_id}/back", response_model=s.ItemOut, tags=["produção"])
def back_item(item_id: int, db: DB):
    return production_svc.back(db, item_id)


@router.post("/items/{item_id}/move", response_model=s.ItemOut, tags=["produção"])
def move_item(item_id: int, body: s.MoveIn, db: DB):
    return production_svc.move(db, item_id, body.stage_id)


@router.post("/items/{item_id}/block", response_model=s.ItemOut, tags=["produção"])
def block_item(item_id: int, body: s.BlockIn, db: DB):
    return production_svc.set_blocked(db, item_id, True, body.reason)


@router.post("/items/{item_id}/unblock", response_model=s.ItemOut, tags=["produção"])
def unblock_item(item_id: int, db: DB):
    return production_svc.set_blocked(db, item_id, False)
