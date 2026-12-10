"""Quem pode editar o quê. Visualizar é livre para qualquer diretor logado.

Regras:
- Time/canal: só o diretor responsável edita o time, as plataformas, o pipeline, os itens,
  as tarefas, os lançamentos, as Fotos do Dia e os agentes dele. Time sem responsável:
  qualquer diretor (e quem o editar pode assumi-lo).
- Item de produção / tarefa atribuído a um diretor (pelo responsável): o diretor atribuído
  também pode trabalhar nele (editar, avançar, concluir), mas não pode reatribuir, trocar de
  time nem excluir.
- Itens sem time (tarefas, lançamentos e notas gerais): quem criou ou o atribuído; registros
  antigos sem dono podem ser editados por qualquer diretor.
- Configurações globais (métricas, XP, motor LLM, pipeline padrão): qualquer diretor.
"""
from __future__ import annotations

from sqlalchemy.orm import Session

from ..models import Agent, Channel, CrmCompany, CrmContact, FinanceEntry, Note, ProductionItem, Task
from ..repositories import (
    AgentRepo,
    ChannelRepo,
    DirectorRepo,
    FinanceRepo,
    ItemRepo,
    NoteRepo,
    PipelineRepo,
    PlatformRepo,
    SnapshotRepo,
    TaskRepo,
)
from ..repositories.crm import CrmCompanyRepo, CrmContactRepo
from .errors import Forbidden, NotFound


def _who(session: Session, director_id: int | None) -> str:
    d = DirectorRepo(session).get(director_id) if director_id else None
    return d.name if d else "o responsável"


# ---------------------------------------------------------------- times
def channel_ok(me: int, responsible: int | None) -> bool:
    return responsible is None or responsible == me


def _channel(session: Session, channel_id: int) -> Channel:
    c = ChannelRepo(session).get(channel_id)
    if not c:
        raise NotFound("Canal não encontrado")
    return c


def require_channel(session: Session, me: int, channel_id: int | None) -> Channel | None:
    if not channel_id:
        return None
    c = _channel(session, channel_id)
    if not channel_ok(me, c.director_id):
        raise Forbidden(f"Somente {_who(session, c.director_id)}, responsável pelo time \"{c.name}\", pode editar isto.")
    return c


def require_platform(session: Session, me: int, platform_id: int) -> None:
    p = PlatformRepo(session).get(platform_id)
    if not p:
        raise NotFound("Plataforma não encontrada")
    require_channel(session, me, p.channel_id)


def channel_of_platform(session: Session, platform_id: int | None) -> int | None:
    p = PlatformRepo(session).get(platform_id) if platform_id else None
    return p.channel_id if p else None


# ---------------------------------------------------------------- pipelines
def require_pipeline(session: Session, me: int, pipeline_id: int) -> None:
    """Pipeline padrão é compartilhado (qualquer diretor). Específico: responsável(eis) dos times que o usam."""
    p = PipelineRepo(session).get(pipeline_id)
    if not p:
        raise NotFound("Pipeline não encontrado")
    if p.is_default:
        return
    for c in ChannelRepo(session).list(Channel.pipeline_id == pipeline_id):
        require_channel(session, me, c.id)


def require_stage(session: Session, me: int, stage_id: int) -> None:
    from ..repositories import StageRepo

    st = StageRepo(session).get(stage_id)
    if not st:
        raise NotFound("Etapa não encontrada")
    require_pipeline(session, me, st.pipeline_id)


# ---------------------------------------------------------------- itens de produção
def item_ok(session: Session, me: int, item: ProductionItem, channels: dict[int, int | None] | None = None) -> bool:
    resp = channels[item.channel_id] if channels is not None else _channel(session, item.channel_id).director_id
    return channel_ok(me, resp) or item.director_id == me


def require_item(session: Session, me: int, item_id: int, changes: dict | None = None, manage: bool = False) -> ProductionItem:
    """manage=True (excluir) ou mudança de time/atribuição exige o responsável do time."""
    it = ItemRepo(session).get(item_id)
    if not it:
        raise NotFound("Item não encontrado")
    c = _channel(session, it.channel_id)
    if channel_ok(me, c.director_id):
        if changes and changes.get("channel_id") and changes["channel_id"] != it.channel_id:
            require_channel(session, me, changes["channel_id"])
        return it
    sensitive = manage or any(k in (changes or {}) and changes[k] != getattr(it, k) for k in ("channel_id", "director_id"))
    if it.director_id == me and not sensitive:
        return it
    if it.director_id == me:
        raise Forbidden(f"Você pode trabalhar neste item, mas só {_who(session, c.director_id)} (responsável) pode reatribuir, mover de time ou excluir.")
    raise Forbidden(f"Somente {_who(session, c.director_id)}, responsável pelo time \"{c.name}\", ou o diretor atribuído pode editar este item.")


# ---------------------------------------------------------------- tarefas
def require_task(session: Session, me: int, task_id: int, changes: dict | None = None, manage: bool = False) -> Task:
    t = TaskRepo(session).get(task_id)
    if not t:
        raise NotFound("Tarefa não encontrada")
    c = ChannelRepo(session).get(t.channel_id) if t.channel_id else None
    owner = channel_ok(me, c.director_id) if c else (t.created_by == me or (t.created_by is None and t.director_id in (None, me)))
    if owner:
        new_channel = (changes or {}).get("channel_id")
        if new_channel and new_channel != t.channel_id:
            require_channel(session, me, new_channel)
        return t
    sensitive = manage or any(k in (changes or {}) and changes[k] != getattr(t, k) for k in ("channel_id", "director_id"))
    if t.director_id == me and not sensitive:
        return t
    who = _who(session, c.director_id) if c else _who(session, t.created_by)
    if t.director_id == me:
        raise Forbidden(f"Você pode trabalhar nesta tarefa, mas só {who} pode reatribuir, mover ou excluir.")
    raise Forbidden(f"Somente {who} ou o diretor atribuído pode editar esta tarefa.")


# ---------------------------------------------------------------- financeiro / notas / fotos / agentes
def require_finance(session: Session, me: int, entry_id: int) -> FinanceEntry:
    e = FinanceRepo(session).get(entry_id)
    if not e:
        raise NotFound("Lançamento não encontrado")
    if e.channel_id:
        require_channel(session, me, e.channel_id)
    elif e.director_id not in (None, me):
        raise Forbidden(f"Somente {_who(session, e.director_id)}, que fez o lançamento, pode alterá-lo.")
    return e


def require_note(session: Session, me: int, note_id: int) -> Note:
    n = NoteRepo(session).get(note_id)
    if not n:
        raise NotFound("Nota não encontrada")
    if n.director_id not in (None, me):
        raise Forbidden(f"Somente {_who(session, n.director_id)}, autor da nota, pode excluí-la.")
    return n


def require_snapshot(session: Session, me: int, snapshot_id: int) -> None:
    s = SnapshotRepo(session).get(snapshot_id)
    if not s:
        raise NotFound("Registro não encontrado")
    require_channel(session, me, s.channel_id)


def agent_ok(me: int, a: Agent, responsible: int | None) -> bool:
    if a.channel_id:
        return channel_ok(me, responsible) or a.director_id == me
    return a.director_id in (None, me)


def require_agent(session: Session, me: int, agent_id: int) -> Agent:
    a = AgentRepo(session).get(agent_id)
    if not a:
        raise NotFound("Agente não encontrado")
    c = ChannelRepo(session).get(a.channel_id) if a.channel_id else None
    if not agent_ok(me, a, c.director_id if c else None):
        who = _who(session, c.director_id) if c and c.director_id else _who(session, a.director_id)
        raise Forbidden(f"Somente {who} (dono do agente{' ou responsável pelo time' if c else ''}) pode alterar ou executar este agente.")
    return a


# ---------------------------------------------------------------- marcações para a interface
def _responsibles(session: Session) -> dict[int, int | None]:
    return {c.id: c.director_id for c in ChannelRepo(session).list()}


def mark_channels(session: Session, me: int | None, rows: list[dict]) -> list[dict]:
    for r in rows:
        r["can_edit"] = bool(me) and channel_ok(me, r.get("director_id"))
    return rows


def mark_items(session: Session, me: int | None, rows: list[dict], resp: dict | None = None) -> list[dict]:
    resp = resp if resp is not None else _responsibles(session)
    for r in rows:
        r["can_edit"] = bool(me) and (channel_ok(me, resp.get(r.get("channel_id"))) or r.get("director_id") == me)
    return rows


def mark_tasks(session: Session, me: int | None, rows: list[dict], resp: dict | None = None) -> list[dict]:
    resp = resp if resp is not None else _responsibles(session)
    for r in rows:
        if not me:
            r["can_edit"] = False
        elif r.get("director_id") == me:
            r["can_edit"] = True
        elif r.get("channel_id"):
            r["can_edit"] = channel_ok(me, resp.get(r["channel_id"]))
        else:
            r["can_edit"] = r.get("created_by") == me or (r.get("created_by") is None and r.get("director_id") is None)
    return rows


def mark_agents(session: Session, me: int | None, rows: list[dict]) -> list[dict]:
    resp = _responsibles(session)
    for r in rows:
        if not me:
            r["can_edit"] = False
        elif r.get("channel_id"):
            r["can_edit"] = channel_ok(me, resp.get(r["channel_id"])) or r.get("director_id") == me
        else:
            r["can_edit"] = r.get("director_id") in (None, me)
    return rows


# ---------------------------------------------------------------- Enterprise (CRM comercial)
# Qualquer diretor logado vê o CRM inteiro. Empresa e contatos: só o responsável comercial edita
# (apaga ou passa a empresa adiante). Empresa sem responsável: qualquer diretor edita e assume.
def crm_company_ok(me: int, responsible: int | None) -> bool:
    return responsible is None or responsible == me


def require_crm_company(session: Session, me: int, company_id: int) -> CrmCompany:
    c = CrmCompanyRepo(session).get(company_id)
    if not c:
        raise NotFound("Empresa não encontrada")
    if not crm_company_ok(me, c.director_id):
        raise Forbidden(f"Somente {_who(session, c.director_id)}, responsável pela empresa \"{c.name}\", pode editar isto.")
    return c


def require_crm_contact(session: Session, me: int, contact_id: int) -> CrmContact:
    ct = CrmContactRepo(session).get(contact_id)
    if not ct:
        raise NotFound("Contato não encontrado")
    require_crm_company(session, me, ct.company_id)
    return ct


def mark_crm_companies(me: int | None, rows: list[dict]) -> list[dict]:
    for r in rows:
        r["can_edit"] = bool(me) and crm_company_ok(me, r.get("director_id"))
    return rows


def mark_crm_contacts(session: Session, me: int | None, rows: list[dict]) -> list[dict]:
    resp = {c.id: c.director_id for c in CrmCompanyRepo(session).list()}
    for r in rows:
        r["can_edit"] = bool(me) and crm_company_ok(me, resp.get(r["company_id"]))
    return rows
