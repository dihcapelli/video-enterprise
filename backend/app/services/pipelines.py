"""Pipelines: um padrão compartilhado + pipelines específicos por canal/perfil."""
from __future__ import annotations

from sqlalchemy.orm import Session

from ..models import Channel, Pipeline, PipelineStage, ProductionItem
from ..models import now as utcnow
from ..repositories import ChannelRepo, ItemRepo, PipelineRepo, StageRepo
from .errors import Conflict, Invalid, NotFound


def to_out(session: Session, p: Pipeline) -> dict:
    channels = ChannelRepo(session).list(Channel.pipeline_id == p.id)
    if p.is_default:
        channels += ChannelRepo(session).list(Channel.pipeline_id.is_(None))
    return {
        "id": p.id,
        "name": p.name,
        "description": p.description,
        "is_default": p.is_default,
        "stages": p.stages,
        "channel_ids": sorted(c.id for c in channels),
    }


def get(session: Session, pipeline_id: int) -> Pipeline:
    p = PipelineRepo(session).get(pipeline_id)
    if not p:
        raise NotFound("Pipeline não encontrado")
    return p


def default(session: Session) -> Pipeline:
    p = PipelineRepo(session).default()
    if not p:
        raise Conflict("Nenhum pipeline padrão configurado")
    return p


def effective_for(session: Session, channel: Channel) -> Pipeline:
    if channel.pipeline_id:
        p = PipelineRepo(session).get(channel.pipeline_id)
        if p:
            return p
    return default(session)


def list_pipelines(session: Session) -> list[dict]:
    rows = PipelineRepo(session).list(order_by=[Pipeline.is_default.desc(), Pipeline.name])
    return [to_out(session, p) for p in rows]


def _renumber(stages: list[PipelineStage]) -> None:
    for i, s in enumerate(stages):
        s.position = i


def create(session: Session, name: str, description: str = "", stages: list[dict] | None = None,
           clone_from: int | None = None, is_default: bool = False) -> Pipeline:
    repo = PipelineRepo(session)
    p = repo.create(name=name, description=description, is_default=is_default)
    source = []
    if clone_from:
        source = [
            {"name": s.name, "sla_days": s.sla_days, "xp_reward": s.xp_reward, "agent_id": s.agent_id}
            for s in get(session, clone_from).stages
        ]
    for i, st in enumerate(stages or source):
        st = {k: v for k, v in st.items() if k != "position"}
        StageRepo(session).create(pipeline_id=p.id, position=i, **st)
    session.flush()
    session.refresh(p)
    return p


def update(session: Session, pipeline_id: int, data: dict) -> Pipeline:
    p = get(session, pipeline_id)
    PipelineRepo(session).update(p, **{k: v for k, v in data.items() if v is not None})
    return p


def set_default(session: Session, pipeline_id: int) -> Pipeline:
    target = get(session, pipeline_id)
    if not target.stages:
        raise Invalid("O pipeline padrão precisa ter ao menos uma etapa")
    old = PipelineRepo(session).default()
    if old and old.id != target.id:
        # Canais que seguiam o padrão antigo passam a seguir o novo: remapeia seus itens.
        followers = ChannelRepo(session).list(Channel.pipeline_id.is_(None))
        old.is_default = False
        target.is_default = True
        session.flush()
        for ch in followers:
            _remap_items(session, ch, old, target)
        # Canais apontando explicitamente para o novo padrão continuam como estão.
    target.is_default = True
    session.flush()
    return target


def delete(session: Session, pipeline_id: int) -> None:
    p = get(session, pipeline_id)
    if p.is_default:
        raise Conflict("Não é possível excluir o pipeline padrão")
    dflt = default(session)
    for ch in ChannelRepo(session).list(Channel.pipeline_id == p.id):
        _remap_items(session, ch, p, dflt)
        ch.pipeline_id = None
    session.flush()
    PipelineRepo(session).delete(p)


# ----- etapas -----
def _check_agent(session: Session, agent_id: int | None) -> None:
    from ..repositories import AgentRepo

    if agent_id and not AgentRepo(session).get(agent_id):
        raise Invalid("Agente inválido")


def add_stage(session: Session, pipeline_id: int, data: dict) -> PipelineStage:
    p = get(session, pipeline_id)
    _check_agent(session, data.get("agent_id"))
    stages = list(p.stages)
    pos = data.pop("position", None)
    pos = len(stages) if pos is None else max(0, min(pos, len(stages)))
    stage = PipelineStage(pipeline_id=p.id, **data)
    stages.insert(pos, stage)
    session.add(stage)
    _renumber(stages)
    session.flush()
    session.refresh(p)
    return stage


def get_stage(session: Session, stage_id: int) -> PipelineStage:
    s = StageRepo(session).get(stage_id)
    if not s:
        raise NotFound("Etapa não encontrada")
    return s


def update_stage(session: Session, stage_id: int, data: dict) -> PipelineStage:
    """Campos None são ignorados, exceto agent_id (None desliga o agente da etapa)."""
    s = get_stage(session, stage_id)
    changes = {k: v for k, v in data.items() if v is not None or k == "agent_id"}
    _check_agent(session, changes.get("agent_id"))
    StageRepo(session).update(s, **changes)
    return s


def delete_stage(session: Session, stage_id: int) -> None:
    s = get_stage(session, stage_id)
    p = s.pipeline
    stages = list(p.stages)
    if len(stages) <= 1:
        raise Conflict("O pipeline precisa ter ao menos uma etapa")
    idx = stages.index(s)
    fallback = stages[idx - 1] if idx > 0 else stages[1]
    for item in ItemRepo(session).list(ProductionItem.stage_id == s.id):
        item.stage_id = fallback.id
        item.stage_entered_at = utcnow()
    stages.remove(s)
    session.delete(s)
    _renumber(stages)
    session.flush()
    session.refresh(p)


def reorder(session: Session, pipeline_id: int, stage_ids: list[int]) -> Pipeline:
    p = get(session, pipeline_id)
    current = {s.id: s for s in p.stages}
    if sorted(stage_ids) != sorted(current):
        raise Invalid("A lista deve conter exatamente as etapas do pipeline")
    _renumber([current[i] for i in stage_ids])
    session.flush()
    session.refresh(p)
    return p


# ----- vínculo canal <-> pipeline -----
def _remap_items(session: Session, channel: Channel, old: Pipeline, new: Pipeline) -> None:
    """Move itens ativos para a etapa de mesma posição (ou a última) no novo pipeline."""
    if old.id == new.id or not new.stages:
        return
    old_pos = {s.id: s.position for s in old.stages}
    new_stages = list(new.stages)
    for item in ItemRepo(session).list(ProductionItem.channel_id == channel.id):
        pos = old_pos.get(item.stage_id, 0)
        target = new_stages[min(pos, len(new_stages) - 1)]
        if item.stage_id != target.id:
            item.stage_id = target.id
    session.flush()


def assign(session: Session, channel: Channel, pipeline_id: int | None) -> Channel:
    old = effective_for(session, channel)
    new = get(session, pipeline_id) if pipeline_id else default(session)
    _remap_items(session, channel, old, new)
    channel.pipeline_id = None if (pipeline_id is None or new.is_default) else new.id
    session.flush()
    return channel


def customize_for_channel(session: Session, channel: Channel) -> Pipeline:
    """Cria um pipeline exclusivo para o canal, partindo do pipeline efetivo atual."""
    base = effective_for(session, channel)
    p = create(
        session,
        name=f"{channel.name} — pipeline",
        description=f"Pipeline específico de {channel.name} (baseado em {base.name})",
        clone_from=base.id,
    )
    assign(session, channel, p.id)
    return p
