"""Rotas: canais/perfis, pipelines, itens de produção."""
from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, BackgroundTasks
from pydantic import BaseModel, Field

from .. import schemas as s
from ..services import channels as channels_svc
from ..services import checklist as checklist_svc
from ..services import events as ev
from ..services import item_talk as talk
from ..services import performance as perf_svc
from ..services import permissions as perm
from ..services import pipelines as pipelines_svc
from ..services import platforms as platforms_svc
from ..services import production as production_svc
from ..services import stage_ai
from ..services.errors import DomainError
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
    out = channels_svc.create(db, data)
    if out["collaborators"]:
        ev.channel(db, "collab_added", out["id"], me, "convidou você para a collab do time", to=out["collaborators"],
                   body="Agora você edita este time junto com o responsável.")
    if out.get("director_id") and out["director_id"] != me:
        ev.channel(db, "channel_transferred", out["id"], me, "deixou você como responsável pelo novo time",
                   to=out["director_id"])
    return perm.mark_channels(db, me, [out])[0]


@router.get("/channels/{channel_id}", response_model=s.ChannelOut, tags=["canais"])
def get_channel(channel_id: int, db: DB, me: Me):
    return perm.mark_channels(db, me, [channels_svc.to_out(db, channels_svc.get(db, channel_id))])[0]


@router.patch("/channels/{channel_id}", response_model=s.ChannelOut, tags=["canais"])
def update_channel(channel_id: int, body: s.ChannelPatch, db: DB, me: Me):
    ch = perm.require_channel(db, me, channel_id)
    old_resp = ch.director_id
    if "director_id" in body.model_fields_set and body.director_id != ch.director_id:
        perm.require_channel_owner(db, me, channel_id)  # passar a responsabilidade: só o responsável
    before = channels_svc.to_out(db, ch)
    out = channels_svc.update(db, channel_id, body.model_dump(), body.model_fields_set)
    if out["director_id"] != old_resp and out["director_id"]:
        ev.channel(db, "channel_transferred", channel_id, me, "passou para você a responsabilidade do time", to=out["director_id"])
    labels = {"name": "nome", "status": "status", "priority": "prioridade", "niche": "nicho", "notes": "observações", "tags": "tags"}
    changed = ev.changed_fields(before, out, labels)
    if changed:
        ev.channel(db, "channel_updated", channel_id, me, "editou o time", body="Mudou: " + ", ".join(changed))
    return perm.mark_channels(db, me, [channels_svc.to_out(db, channels_svc.get(db, channel_id))])[0]


@router.delete("/channels/{channel_id}", status_code=204, tags=["canais"])
def delete_channel(channel_id: int, db: DB, me: Me):
    perm.require_channel_owner(db, me, channel_id)
    ev.channel(db, "channel_deleted", channel_id, me, "excluiu o time")
    channels_svc.delete(db, channel_id)


@router.put("/channels/{channel_id}/collaborators", response_model=s.ChannelOut, tags=["canais"])
def set_collaborators(channel_id: int, body: s.CollaboratorsIn, db: DB, me: Me):
    """Collab: o responsável escolhe quais diretores editam o time junto com ele."""
    perm.require_channel_owner(db, me, channel_id)
    before = set(perm.CollaboratorRepo(db).of_channel(channel_id))
    out = channels_svc.set_collaborators(db, channel_id, body.director_ids)
    after = set(out["collaborators"])
    if after - before:
        ev.channel(db, "collab_added", channel_id, me, "convidou você para a collab do time", to=list(after - before),
                   body="Agora você edita este time junto com o responsável.")
    if before - after:
        ev.channel(db, "collab_removed", channel_id, me, "tirou você da collab do time", to=list(before - after))
    return perm.mark_channels(db, me, [out])[0]


@router.delete("/channels/{channel_id}/collaborators/{director_id}", response_model=s.ChannelOut, tags=["canais"])
def remove_collaborator(channel_id: int, director_id: int, db: DB, me: Me):
    """O responsável tira alguém da collab; o próprio collab pode sair."""
    if director_id != me:
        perm.require_channel_owner(db, me, channel_id)
    out = channels_svc.remove_collaborator(db, channel_id, director_id)
    if director_id != me:
        ev.channel(db, "collab_removed", channel_id, me, "tirou você da collab do time", to=director_id)
    else:
        ev.channel(db, "channel_updated", channel_id, me, "saiu da collab do time")
    return perm.mark_channels(db, me, [out])[0]


@router.put("/channels/{channel_id}/pipeline", response_model=s.ChannelOut, tags=["canais"])
def assign_pipeline(channel_id: int, body: s.AssignPipelineIn, db: DB, me: Me):
    ch = perm.require_channel(db, me, channel_id)
    pipelines_svc.assign(db, ch, body.pipeline_id)
    db.commit()
    ev.channel(db, "pipeline_changed", channel_id, me, "trocou o pipeline do time",
               body=f"Agora: {pipelines_svc.effective_for(db, ch).name}")
    return perm.mark_channels(db, me, [channels_svc.to_out(db, ch)])[0]


@router.post("/channels/{channel_id}/pipeline/customize", response_model=s.PipelineOut, tags=["canais"])
def customize_pipeline(channel_id: int, db: DB, me: Me):
    """Cria um pipeline exclusivo para o canal copiando o atual (padrão ou não)."""
    ch = perm.require_channel(db, me, channel_id)
    p = pipelines_svc.customize_for_channel(db, ch)
    db.commit()
    ev.channel(db, "pipeline_changed", channel_id, me, "criou um pipeline específico para o time")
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
    out = platforms_svc.to_out(platforms_svc.create(db, channel_id, body.model_dump()))
    ev.channel(db, "platform_changed", channel_id, me, f"adicionou {out['label']} ao time")
    return out


@router.patch("/platforms/{platform_id}", response_model=s.PlatformOut, tags=["canais"])
def update_platform(platform_id: int, body: s.PlatformPatch, db: DB, me: Me):
    perm.require_platform(db, me, platform_id)
    out = platforms_svc.to_out(platforms_svc.update(db, platform_id, body.model_dump()))
    ev.channel(db, "platform_changed", out["channel_id"], me, f"editou a plataforma {out['label']} do time")
    return out


@router.delete("/platforms/{platform_id}", status_code=204, tags=["canais"])
def delete_platform(platform_id: int, db: DB, me: Me):
    perm.require_platform(db, me, platform_id)
    p = platforms_svc.to_out(platforms_svc.get(db, platform_id))
    platforms_svc.delete(db, platform_id)
    ev.channel(db, "platform_changed", p["channel_id"], me, f"removeu {p['label']} do time")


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


@router.get("/items/{item_id}", response_model=s.ItemOut, tags=["produção"])
def get_item(item_id: int, db: DB, me: Me):
    return perm.mark_items(db, me, [production_svc.to_out(db, production_svc.get(db, item_id))])[0]


@router.post("/items", response_model=s.ItemOut, status_code=201, tags=["produção"])
def create_item(body: s.ItemIn, db: DB, me: Me):
    perm.require_channel(db, me, body.channel_id)
    out = production_svc.create(db, body.model_dump())
    talk.record(db, out["id"], "created", me, to_stage=ev.stage_name(db, out["stage_id"]))
    ev.item(db, "item_created", out, me, "criou o item", to=[])
    if body.director_id:
        ev.item_assigned(db, out, me)
    return perm.mark_items(db, me, [out])[0]


@router.patch("/items/{item_id}", response_model=s.ItemOut, tags=["produção"])
def update_item(item_id: int, body: s.ItemPatch, background: BackgroundTasks, db: DB, me: Me):
    perm.require_item(db, me, item_id, body.model_dump(include=body.model_fields_set))
    before = production_svc.to_out(db, production_svc.get(db, item_id))
    out = production_svc.update(db, item_id, body.model_dump(), body.model_fields_set)
    if out["director_id"] != before["director_id"]:
        ev.item_assigned(db, out, me)
    changed = ev.changed_fields(before, out, ev.ITEM_FIELDS)
    if any(out[k] and out[k] != before[k] for k in ("published_url", "published_url_short")):
        # Link novo: primeira leitura do YouTube já (se houver chave).
        background.add_task(perf_svc.collect_in_background, db.get_bind(), out["channel_id"])
    if changed:
        ev.item(db, "item_updated", out, me, "editou o item", body="Mudou: " + ", ".join(changed))
    return perm.mark_items(db, me, [out])[0]


@router.delete("/items/{item_id}", status_code=204, tags=["produção"])
def delete_item(item_id: int, db: DB, me: Me):
    perm.require_item(db, me, item_id, manage=True)
    it = production_svc.to_out(db, production_svc.get(db, item_id))
    production_svc.delete(db, item_id)
    ev.item(db, "item_deleted", it, me, "excluiu o item")


@router.post("/items/{item_id}/advance", response_model=s.AdvanceOut, tags=["produção"])
def advance_item(item_id: int, db: DB, me: Me):
    it = perm.require_item(db, me, item_id)
    stage = ev.stage_name(db, it.stage_id)
    out = production_svc.advance(db, item_id, me)
    done = out["item"]["status"] == "done"
    talk.record(db, item_id, "finished" if done else "advanced", me, from_stage=stage,
                to_stage="" if done else ev.stage_name(db, out["item"]["stage_id"]))
    if out["item"]["status"] == "done":
        ev.item(db, "item_published", out["item"], me, "finalizou o item", body=f"Última etapa: {stage}")
    else:
        ev.item(db, "item_stage_done", out["item"], me, f'concluiu "{stage}" em',
                body=f"Agora em: {ev.stage_name(db, out['item']['stage_id'])}")
    ev.level_up(db, out)
    perm.mark_items(db, me, [out["item"]])
    return out


class ChecklistAnswer(BaseModel):
    q: str = Field(max_length=200)
    a: Literal["ok", "na"]


class ChecklistIn(BaseModel):
    answers: list[ChecklistAnswer] = Field(max_length=15)


@router.get("/items/{item_id}/checklist", tags=["produção"])
def item_checklist(item_id: int, db: DB, me: Me):
    return checklist_svc.state(db, item_id)


@router.post("/items/{item_id}/checklist", tags=["produção"])
def confirm_checklist(item_id: int, body: ChecklistIn, db: DB, me: Me):
    perm.require_item(db, me, item_id)
    return checklist_svc.confirm(db, item_id, me, [a.model_dump() for a in body.answers])


@router.post("/items/{item_id}/back", response_model=s.ItemOut, tags=["produção"])
def back_item(item_id: int, db: DB, me: Me):
    it = perm.require_item(db, me, item_id)
    was_done, before = it.status == "done", ev.stage_name(db, it.stage_id)
    out = production_svc.back(db, item_id)
    talk.record(db, item_id, "reopened" if was_done else "back", me,
                from_stage="" if was_done else before, to_stage=ev.stage_name(db, out["stage_id"]))
    ev.item(db, "item_back", out, me, "voltou para retrabalho o item", body=f"Agora em: {ev.stage_name(db, out['stage_id'])}")
    return perm.mark_items(db, me, [out])[0]


@router.post("/items/{item_id}/move", response_model=s.ItemOut, tags=["produção"])
def move_item(item_id: int, body: s.MoveIn, db: DB, me: Me):
    it = perm.require_item(db, me, item_id)
    old_stage, was_done = it.stage_id, it.status != "active"
    before = "Concluídos" if was_done else ev.stage_name(db, old_stage)
    out = production_svc.move(db, item_id, body.stage_id)
    if body.stage_id != old_stage or was_done:
        talk.record(db, item_id, "moved", me, from_stage=before, to_stage=ev.stage_name(db, out["stage_id"]))
    ev.item(db, "item_moved", out, me, "moveu o item", body=f"Agora em: {ev.stage_name(db, out['stage_id'])}")
    return perm.mark_items(db, me, [out])[0]


@router.post("/items/{item_id}/block", response_model=s.ItemOut, tags=["produção"])
def block_item(item_id: int, body: s.BlockIn, db: DB, me: Me):
    perm.require_item(db, me, item_id)
    out = production_svc.set_blocked(db, item_id, True, body.reason)
    ev.item(db, "item_blocked", out, me, "bloqueou o item", body=f"Motivo: {body.reason}" if body.reason else "")
    return perm.mark_items(db, me, [out])[0]


@router.post("/items/{item_id}/unblock", response_model=s.ItemOut, tags=["produção"])
def unblock_item(item_id: int, db: DB, me: Me):
    perm.require_item(db, me, item_id)
    out = production_svc.set_blocked(db, item_id, False)
    ev.item(db, "item_unblocked", out, me, "desbloqueou o item")
    return perm.mark_items(db, me, [out])[0]


# ---------- conversa e linha do tempo do item ----------
@router.get("/items/{item_id}/thread", tags=["produção"])
def item_thread(item_id: int, db: DB, me: Me):
    """Comentários (todos os diretores veem e comentam) e histórico de etapas do item."""
    return talk.thread(db, item_id, me)


@router.post("/items/{item_id}/comments", status_code=201, tags=["produção"])
def comment_item(item_id: int, body: s.CommentIn, db: DB, me: Me):
    c = talk.add_comment(db, item_id, me, body.text)
    ev.item_comment(db, production_svc.to_out(db, production_svc.get(db, item_id)), me, c)
    return c


@router.delete("/item-comments/{comment_id}", status_code=204, tags=["produção"])
def delete_item_comment(comment_id: int, db: DB, me: Me):
    talk.delete_comment(db, comment_id, me)


# ---------- esteira com IA por etapa ----------
@router.get("/stage-rooms", tags=["esteira"])
def stage_rooms():
    """Salas disponíveis (agentes com prompt pronto) e os campos do briefing do canal."""
    return {"rooms": stage_ai.rooms_catalog(), "briefing_fields": list(stage_ai.BRIEFING_FIELDS)}


@router.post("/pipelines/animation-2d", response_model=s.PipelineOut, status_code=201, tags=["esteira"])
def install_animation_pipeline(db: DB, me: Me):
    """Cria o pipeline "Esteira Animação 2D" com os agentes das salas já ligados às etapas."""
    return pipelines_svc.to_out(db, stage_ai.install_animation_pipeline(db, me))


@router.get("/package", tags=["esteira"])
def package_list(db: DB, me: Me, channel_id: int | None = None):
    """Pacote de produção: itens com etapas aprovadas na esteira com IA."""
    return stage_ai.package_list(db, channel_id)


@router.get("/items/{item_id}/package", tags=["esteira"])
def item_package(item_id: int, db: DB, me: Me):
    """O que cada etapa aprovou para o item (narração, cenas, prompts, legendas...), mesmo depois de avançar."""
    out = stage_ai.package(db, item_id)
    try:
        perm.require_item(db, me, item_id, manage=True)
        out["can_manage"] = True
    except DomainError:
        out["can_manage"] = False
    return out


class PackageRemoveIn(BaseModel):
    room: str | None = Field(default=None, max_length=60)  # sem etapa = limpar tudo


@router.post("/items/{item_id}/package/remove", tags=["esteira"])
def item_package_remove(item_id: int, body: PackageRemoveIn, db: DB, me: Me):
    """Tira dos Aprovados uma etapa (ou todas) e volta o item para ela, para ser refeita. Dono do time ou collab."""
    perm.require_item(db, me, item_id, manage=True)
    r = stage_ai.remove_approved(db, item_id, [body.room] if body.room else None)
    what = f"a etapa {r['rooms'][0]}" if body.room else "todas as etapas"
    ev.item(db, "item_moved", r["item"], me, f"removeu dos aprovados {what} do item",
            body=f"Voltou para: {r['stage']}" if r["moved"] else "O item continua na mesma etapa")
    return r


@router.get("/items/{item_id}/stage-work", tags=["esteira"])
def stage_work(item_id: int, db: DB, me: Me):
    out = stage_ai.work(db, item_id)
    it = production_svc.get(db, item_id)
    out["can_edit"] = perm.item_ok(db, me, it)
    return out


@router.post("/items/{item_id}/stage-work/generate", status_code=202, tags=["esteira"])
def stage_generate(item_id: int, body: s.StageWorkIn, background: BackgroundTasks, db: DB, me: Me):
    """Abre uma versão "rodando" e chama o agente em segundo plano (a tela acompanha pelo GET)."""
    perm.require_item(db, me, item_id)
    o = stage_ai.start_generation(db, item_id, me, body.feedback)
    background.add_task(stage_ai.run_generation, db.get_bind(), o.id)
    return {"id": o.id, "version": o.version, "status": o.status}


@router.post("/items/{item_id}/stage-work/prompt", tags=["esteira"])
def stage_prompt(item_id: int, body: s.StageWorkIn, db: DB, me: Me):
    """Modo manual: o texto para colar num chat do claude.ai."""
    perm.require_item(db, me, item_id)
    return stage_ai.manual_prompt(db, item_id, body.feedback)


@router.post("/items/{item_id}/stage-work/paste", status_code=201, tags=["esteira"])
def stage_paste(item_id: int, body: s.PasteIn, db: DB, me: Me):
    perm.require_item(db, me, item_id)
    o = stage_ai.save_pasted(db, item_id, me, body.resposta, body.objeto, body.feedback)
    return {"id": o.id, "version": o.version, "status": o.status}


def _require_output(db, me, output_id: int):
    o = stage_ai.get_output(db, output_id)
    perm.require_item(db, me, o.item_id)
    return o


@router.patch("/stage-outputs/{output_id}", tags=["esteira"])
def stage_output_edit(output_id: int, body: s.OutputEditIn, db: DB, me: Me):
    _require_output(db, me, output_id)
    o = stage_ai.edit(db, output_id, body.content)
    return {"id": o.id, "status": o.status}


@router.post("/stage-outputs/{output_id}/discard", tags=["esteira"])
def stage_output_discard(output_id: int, db: DB, me: Me):
    _require_output(db, me, output_id)
    o = stage_ai.discard(db, output_id)
    return {"id": o.id, "status": o.status}


@router.post("/stage-outputs/{output_id}/approve", response_model=s.AdvanceOut, tags=["esteira"])
def stage_output_approve(output_id: int, body: s.ApproveIn, db: DB, me: Me):
    """Aprova a versão (com a escolha da ideia/título/thumb) e conclui a etapa, como o "Concluir"."""
    o = _require_output(db, me, output_id)
    # Aprovar na última etapa publica o item: o checklist vem antes de gravar a aprovação.
    checklist_svc.require(db, production_svc.get(db, o.item_id))
    stage_ai.approve(db, output_id, me, body.choice, body.use_title, body.keep_others)
    return advance_item(o.item_id, db, me)
