"""Rotas: canais/perfis, pipelines, itens de produção."""
from __future__ import annotations

from fastapi import APIRouter

from .. import schemas as s
from ..services import channels as channels_svc
from ..services import permissions as perm
from ..services import pipelines as pipelines_svc
from ..services import platforms as platforms_svc
from ..services import production as production_svc
from .deps import DB, Me

router = APIRouter()


# ---------- canais ----------
@router.get("/channels", response_model=list[s.ChannelOut], tags=["canais"])
def list_channels(db: DB, me: Me, niche: str | None = None, status: str | None = None,
                  director_id: int | None = None, priority: str | None = None,
                  tag: str | None = None, q: str | None = None, platform: str | None = None):
    return perm.mark_channels(db, me, channels_svc.list_channels(db, niche, status, director_id, priority, tag, q, platform))


@router.get("/channels/facets", tags=["canais"])
def channel_facets(db: DB):
    return channels_svc.facets(db)


@router.post("/channels", response_model=s.ChannelOut, status_code=201, tags=["canais"])
def create_channel(body: s.ChannelIn, db: DB, me: Me):
    data = body.model_dump()
    if not data.get("director_id"):
        data["director_id"] = me  # quem cria é o responsável, salvo indicação
    if data.get("collaborators") and data["director_id"] != me:
        raise perm.Forbidden("Só o responsável pelo time escolhe os collabs.")
    return perm.mark_channels(db, me, [channels_svc.create(db, data)])[0]


@router.get("/channels/{channel_id}", response_model=s.ChannelOut, tags=["canais"])
def get_channel(channel_id: int, db: DB, me: Me):
    return perm.mark_channels(db, me, [channels_svc.to_out(db, channels_svc.get(db, channel_id))])[0]


@router.patch("/channels/{channel_id}", response_model=s.ChannelOut, tags=["canais"])
def update_channel(channel_id: int, body: s.ChannelPatch, db: DB, me: Me):
    ch = perm.require_channel(db, me, channel_id)
    if "director_id" in body.model_fields_set and body.director_id != ch.director_id:
        perm.require_channel_owner(db, me, channel_id)  # passar a responsabilidade: só o responsável
    return perm.mark_channels(db, me, [channels_svc.update(db, channel_id, body.model_dump(), body.model_fields_set)])[0]


@router.delete("/channels/{channel_id}", status_code=204, tags=["canais"])
def delete_channel(channel_id: int, db: DB, me: Me):
    perm.require_channel_owner(db, me, channel_id)
    channels_svc.delete(db, channel_id)


@router.put("/channels/{channel_id}/collaborators", response_model=s.ChannelOut, tags=["canais"])
def set_collaborators(channel_id: int, body: s.CollaboratorsIn, db: DB, me: Me):
    """Collab: o responsável escolhe quais diretores editam o time junto com ele."""
    perm.require_channel_owner(db, me, channel_id)
    return perm.mark_channels(db, me, [channels_svc.set_collaborators(db, channel_id, body.director_ids)])[0]


@router.delete("/channels/{channel_id}/collaborators/{director_id}", response_model=s.ChannelOut, tags=["canais"])
def remove_collaborator(channel_id: int, director_id: int, db: DB, me: Me):
    """O responsável tira alguém da collab; o próprio collab pode sair."""
    if director_id != me:
        perm.require_channel_owner(db, me, channel_id)
    return perm.mark_channels(db, me, [channels_svc.remove_collaborator(db, channel_id, director_id)])[0]


@router.put("/channels/{channel_id}/pipeline", response_model=s.ChannelOut, tags=["canais"])
def assign_pipeline(channel_id: int, body: s.AssignPipelineIn, db: DB, me: Me):
    ch = perm.require_channel(db, me, channel_id)
    pipelines_svc.assign(db, ch, body.pipeline_id)
    db.commit()
    return perm.mark_channels(db, me, [channels_svc.to_out(db, ch)])[0]


@router.post("/channels/{channel_id}/pipeline/customize", response_model=s.PipelineOut, tags=["canais"])
def customize_pipeline(channel_id: int, db: DB, me: Me):
    """Cria um pipeline exclusivo para o canal copiando o atual (padrão ou não)."""
    ch = perm.require_channel(db, me, channel_id)
    p = pipelines_svc.customize_for_channel(db, ch)
    db.commit()
    return pipelines_svc.to_out(db, p)


@router.get("/channels/{channel_id}/overview", tags=["canais"])
def channel_overview(channel_id: int, db: DB, me: Me):
    """Departamento completo: tarefas, produção, KPIs e avisos separados por plataforma."""
    ov = channels_svc.overview(db, channel_id)
    perm.mark_channels(db, me, [ov["channel"]])
    for b in [*ov["platforms"], ov["general"]]:
        perm.mark_items(db, me, b["items"])
        perm.mark_tasks(db, me, b["tasks_open"])
        perm.mark_tasks(db, me, b["tasks_done"])
    return ov


@router.get("/channels/{channel_id}/platforms", response_model=list[s.PlatformOut], tags=["canais"])
def list_platforms(channel_id: int, db: DB):
    channels_svc.get(db, channel_id)
    return [platforms_svc.to_out(p) for p in platforms_svc.list_for(db, channel_id)]


@router.post("/channels/{channel_id}/platforms", response_model=s.PlatformOut, status_code=201, tags=["canais"])
def add_platform(channel_id: int, body: s.PlatformIn, db: DB, me: Me):
    perm.require_channel(db, me, channel_id)
    return platforms_svc.to_out(platforms_svc.create(db, channel_id, body.model_dump()))


@router.patch("/platforms/{platform_id}", response_model=s.PlatformOut, tags=["canais"])
def update_platform(platform_id: int, body: s.PlatformPatch, db: DB, me: Me):
    perm.require_platform(db, me, platform_id)
    return platforms_svc.to_out(platforms_svc.update(db, platform_id, body.model_dump()))


@router.delete("/platforms/{platform_id}", status_code=204, tags=["canais"])
def delete_platform(platform_id: int, db: DB, me: Me):
    perm.require_platform(db, me, platform_id)
    platforms_svc.delete(db, platform_id)


@router.get("/channels/{channel_id}/board", tags=["produção"])
def channel_board(channel_id: int, db: DB, me: Me):
    b = production_svc.board(db, channel_id)
    perm.mark_channels(db, me, [b["channel"]])
    for col in b["columns"]:
        perm.mark_items(db, me, col["items"])
    perm.mark_items(db, me, b["done"])
    return b


# ---------- pipelines ----------
@router.get("/pipelines", response_model=list[s.PipelineOut], tags=["pipelines"])
def list_pipelines(db: DB):
    return pipelines_svc.list_pipelines(db)


@router.post("/pipelines", response_model=s.PipelineOut, status_code=201, tags=["pipelines"])
def create_pipeline(body: s.PipelineIn, db: DB, me: Me):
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
def update_pipeline(pipeline_id: int, body: s.PipelinePatch, db: DB, me: Me):
    perm.require_pipeline(db, me, pipeline_id)
    p = pipelines_svc.update(db, pipeline_id, body.model_dump())
    db.commit()
    return pipelines_svc.to_out(db, p)


@router.post("/pipelines/{pipeline_id}/default", response_model=s.PipelineOut, tags=["pipelines"])
def make_default(pipeline_id: int, db: DB, me: Me):
    perm.require_pipeline(db, me, pipeline_id)
    p = pipelines_svc.set_default(db, pipeline_id)
    db.commit()
    return pipelines_svc.to_out(db, p)


@router.delete("/pipelines/{pipeline_id}", status_code=204, tags=["pipelines"])
def delete_pipeline(pipeline_id: int, db: DB, me: Me):
    perm.require_pipeline(db, me, pipeline_id)
    pipelines_svc.delete(db, pipeline_id)
    db.commit()


@router.post("/pipelines/{pipeline_id}/stages", response_model=s.PipelineOut, status_code=201,
             tags=["pipelines"])
def add_stage(pipeline_id: int, body: s.StageIn, db: DB, me: Me):
    perm.require_pipeline(db, me, pipeline_id)
    pipelines_svc.add_stage(db, pipeline_id, body.model_dump())
    db.commit()
    return pipelines_svc.to_out(db, pipelines_svc.get(db, pipeline_id))


@router.put("/pipelines/{pipeline_id}/stages/order", response_model=s.PipelineOut, tags=["pipelines"])
def reorder_stages(pipeline_id: int, body: s.ReorderIn, db: DB, me: Me):
    perm.require_pipeline(db, me, pipeline_id)
    p = pipelines_svc.reorder(db, pipeline_id, body.stage_ids)
    db.commit()
    return pipelines_svc.to_out(db, p)


@router.patch("/stages/{stage_id}", response_model=s.StageOut, tags=["pipelines"])
def update_stage(stage_id: int, body: s.StagePatch, db: DB, me: Me):
    perm.require_stage(db, me, stage_id)
    st = pipelines_svc.update_stage(db, stage_id, body.model_dump())
    db.commit()
    return st


@router.delete("/stages/{stage_id}", status_code=204, tags=["pipelines"])
def delete_stage(stage_id: int, db: DB, me: Me):
    perm.require_stage(db, me, stage_id)
    pipelines_svc.delete_stage(db, stage_id)
    db.commit()


# ---------- itens ----------
@router.get("/items", response_model=list[s.ItemOut], tags=["produção"])
def list_items(db: DB, me: Me, channel_id: int | None = None, director_id: int | None = None,
               status: str | None = "active"):
    return perm.mark_items(db, me, production_svc.list_items(db, channel_id, director_id, status or None))


@router.post("/items", response_model=s.ItemOut, status_code=201, tags=["produção"])
def create_item(body: s.ItemIn, db: DB, me: Me):
    perm.require_channel(db, me, body.channel_id)
    return perm.mark_items(db, me, [production_svc.create(db, body.model_dump())])[0]


@router.patch("/items/{item_id}", response_model=s.ItemOut, tags=["produção"])
def update_item(item_id: int, body: s.ItemPatch, db: DB, me: Me):
    perm.require_item(db, me, item_id, body.model_dump(include=body.model_fields_set))
    return perm.mark_items(db, me, [production_svc.update(db, item_id, body.model_dump(), body.model_fields_set)])[0]


@router.delete("/items/{item_id}", status_code=204, tags=["produção"])
def delete_item(item_id: int, db: DB, me: Me):
    perm.require_item(db, me, item_id, manage=True)
    production_svc.delete(db, item_id)


@router.post("/items/{item_id}/advance", response_model=s.AdvanceOut, tags=["produção"])
def advance_item(item_id: int, db: DB, me: Me):
    perm.require_item(db, me, item_id)
    out = production_svc.advance(db, item_id, me)
    perm.mark_items(db, me, [out["item"]])
    return out


@router.post("/items/{item_id}/back", response_model=s.ItemOut, tags=["produção"])
def back_item(item_id: int, db: DB, me: Me):
    perm.require_item(db, me, item_id)
    return perm.mark_items(db, me, [production_svc.back(db, item_id)])[0]


@router.post("/items/{item_id}/move", response_model=s.ItemOut, tags=["produção"])
def move_item(item_id: int, body: s.MoveIn, db: DB, me: Me):
    perm.require_item(db, me, item_id)
    return perm.mark_items(db, me, [production_svc.move(db, item_id, body.stage_id)])[0]


@router.post("/items/{item_id}/block", response_model=s.ItemOut, tags=["produção"])
def block_item(item_id: int, body: s.BlockIn, db: DB, me: Me):
    perm.require_item(db, me, item_id)
    return perm.mark_items(db, me, [production_svc.set_blocked(db, item_id, True, body.reason)])[0]


@router.post("/items/{item_id}/unblock", response_model=s.ItemOut, tags=["produção"])
def unblock_item(item_id: int, db: DB, me: Me):
    perm.require_item(db, me, item_id)
    return perm.mark_items(db, me, [production_svc.set_blocked(db, item_id, False)])[0]
