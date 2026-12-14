"""Quadro de avisos (correio de cada diretor).

Cada aviso nasce de um GATILHO (algo que aconteceu no sistema) e vai para um PÚBLICO:
- "time": responsável + collabs do time onde aconteceu;
- "pessoa": alguém específico (quem recebeu uma atribuição, quem entrou na collab...);
- "todos": todos os diretores.
Quem fez a ação nunca recebe aviso do que ele mesmo fez.

O catálogo TYPES é a lista de tipologias. Cada diretor liga/desliga cada tipo
(NotificationPref). É a base para depois parametrizar os gatilhos (condições, horários,
resumos), sem mudar quem chama `emit`.

Repetições do mesmo assunto (mesmo tipo + ref, ainda não lido, nos últimos minutos) são
agrupadas num único aviso com contador, para o correio não virar spam.
"""
from __future__ import annotations

from datetime import timedelta

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from ..models import Notification, NotificationPref
from ..models import now as utcnow
from ..repositories import (
    ChannelRepo,
    CollaboratorRepo,
    DirectorRepo,
    NotificationPrefRepo,
    NotificationRepo,
)
from .errors import Invalid, NotFound

CATEGORIES = {
    "times": "Meus times",       # algo mudou num time sob sua responsabilidade/collab
    "voce": "Para você",         # foi atribuído a você / mudou seu papel
    "geral": "Geral",            # avisos para todo o estúdio
}

# key: (rótulo, categoria, públicos, ligado por padrão, gatilho)
_T = {
    # ---- produção (times)
    "item_created": ("Novo item de produção", "times", ("time",), True, "Alguém cria um item num time seu"),
    "item_updated": ("Item editado", "times", ("time", "pessoa"), True, "Título, prazo, prioridade ou briefing de um item mudam"),
    "item_stage_done": ("Etapa concluída", "times", ("time", "pessoa"), True, "Um item conclui uma etapa do pipeline"),
    "item_published": ("Item finalizado", "times", ("time", "pessoa"), True, "Um item conclui a última etapa (publicado)"),
    "item_back": ("Retrabalho", "times", ("time", "pessoa"), True, "Um item volta uma etapa"),
    "item_moved": ("Item reposicionado", "times", ("time", "pessoa"), False, "Um item é movido de etapa sem concluir"),
    "item_blocked": ("Item bloqueado", "times", ("time", "pessoa"), True, "Um item é bloqueado"),
    "channel_idle": ("Canal sem publicar", "times", ("time",), True,
                     "Uma plataforma de um time seu passa da meta de constância (ou dos dias dos Ajustes) sem publicação"),
    "publish_risk": ("Publicação em risco", "times", ("time", "pessoa"), True,
                     "Um item planejado para ir ao ar nos próximos dias ainda não chegou à última etapa"),
    "item_unblocked": ("Item desbloqueado", "times", ("time", "pessoa"), True, "Um item é desbloqueado"),
    "item_deleted": ("Item excluído", "times", ("time", "pessoa"), True, "Um item é excluído"),
    "video_highlight": ("Vídeo em destaque", "times", ("time",), True, "Um vídeo publicado passa de 5× a mediana do canal no YouTube"),
    "item_comment": ("Comentário em item", "times", ("time", "pessoa"), True, "Alguém comenta num item de um time seu ou atribuído a você"),
    # ---- tarefas (times)
    "task_created": ("Nova tarefa no time", "times", ("time",), True, "Alguém cria uma tarefa num time seu"),
    # Só quem está envolvido (quem criou e o responsável), ligado por padrão: o time todo a cada
    # vírgula alterada vira excesso de aviso.
    "task_updated": ("Tarefa editada", "times", ("pessoa",), True,
                     "Uma tarefa que você criou ou da qual é responsável é editada por outra pessoa"),
    "task_done": ("Tarefa concluída", "times", ("time", "pessoa"), True, "Uma tarefa é concluída"),
    "task_reopened": ("Tarefa reaberta", "times", ("time", "pessoa"), True, "Uma tarefa concluída é reaberta"),
    "task_deleted": ("Tarefa excluída", "times", ("time", "pessoa"), True, "Uma tarefa é excluída"),
    # ---- time (times)
    "channel_updated": ("Time editado", "times", ("time",), True, "Nome, status, prioridade, nicho ou notas do time mudam"),
    "channel_deleted": ("Time excluído", "times", ("time",), True, "O responsável exclui o time"),
    "platform_changed": ("Plataformas do time", "times", ("time",), True, "Uma plataforma é adicionada, editada ou removida"),
    "pipeline_changed": ("Pipeline do time", "times", ("time",), True, "O pipeline do time é trocado ou personalizado"),
    "finance_created": ("Lançamento financeiro", "times", ("time",), True, "Uma receita ou despesa é lançada num time seu"),
    "snapshot_saved": ("Foto do Dia registrada", "times", ("time",), True, "Os KPIs do dia são registrados num time seu"),
    "agent_created": ("Novo agente no time", "times", ("time",), True, "Um agente/automação é criado num time seu"),
    "agent_failed": ("Agente com erro", "times", ("time", "pessoa"), True, "Uma execução de agente termina em erro (inclusive agendada)"),
    # ---- para você
    "stage_ai_ready": ("Versão da IA pronta", "voce", ("pessoa",), True, "O agente de uma etapa termina (ou falha) a versão que você pediu"),
    "item_assigned": ("Item atribuído a você", "voce", ("pessoa",), True, "Você vira responsável por um item"),
    "task_assigned": ("Tarefa atribuída a você", "voce", ("pessoa",), True, "Você vira responsável por uma tarefa"),
    "direct_message": ("Mensagem direta", "voce", ("pessoa",), True, "Um diretor te envia uma mensagem pelas caixas de correio do escritório"),
    "collab_added": ("Você entrou numa collab", "voce", ("pessoa",), True, "O responsável te convida para editar o time"),
    "collab_removed": ("Você saiu de uma collab", "voce", ("pessoa",), True, "O responsável te tira da collab"),
    "channel_transferred": ("Time passado para você", "voce", ("pessoa",), True, "Você vira o responsável por um time"),
    # ---- geral
    "director_joined": ("Novo diretor", "geral", ("todos",), True, "Um diretor é contratado para uma sala"),
    "level_up": ("Level up", "geral", ("todos",), True, "Um diretor sobe de nível"),
    "note_created": ("Nova nota no mural", "geral", ("todos",), True, "Alguém publica uma nota num módulo"),
    "integration_notice": ("Aviso de integração", "voce", ("time", "pessoa"), True,
                           "Uma integração (n8n, Make...) manda um aviso pelo Studio"),
}
TYPES = {k: {"key": k, "label": v[0], "category": v[1], "audience": list(v[2]), "default": v[3], "trigger": v[4]}
         for k, v in _T.items()}

GROUP_WINDOW = timedelta(minutes=15)
KEEP_PER_DIRECTOR = 400


# ---------------------------------------------------------------- emissão
def team_of(session: Session, channel_id: int | None) -> set[int]:
    if not channel_id:
        return set()
    c = ChannelRepo(session).get(channel_id)
    if not c:
        return set()
    out = set(CollaboratorRepo(session).of_channel(channel_id))
    if c.director_id:
        out.add(c.director_id)
    return out


def _disabled(session: Session, type_: str) -> set[int]:
    rows = NotificationPrefRepo(session).list(NotificationPref.type == type_)
    on = {r.director_id for r in rows if r.enabled}
    off = {r.director_id for r in rows if not r.enabled}
    if TYPES[type_]["default"]:
        return off
    # desligado por padrão: só recebe quem ligou
    return {d.id for d in DirectorRepo(session).list()} - on


def emit(session: Session, type_: str, title: str, *, actor: int | None = None, channel_id: int | None = None,
         to: int | list[int] | None = None, body: str = "", link: str = "", ref: str = "",
         recipients: set[int] | None = None) -> int:
    """Cria o aviso para cada destinatário. Retorna quantos foram avisados. Nunca levanta erro
    para não atrapalhar a ação principal (aviso é efeito colateral)."""
    spec = TYPES.get(type_)
    if not spec:
        return 0
    try:
        who: set[int] = set(recipients or ())
        if "time" in spec["audience"]:
            who |= team_of(session, channel_id)
        if "pessoa" in spec["audience"] and to:
            who |= {to} if isinstance(to, int) else {t for t in to if t}
        if "todos" in spec["audience"]:
            who |= {d.id for d in DirectorRepo(session).list()}
        # Ação feita por uma chave de integração: o dono também recebe (não foi ele com as mãos)
        # e o aviso diz de onde veio.
        via = session.info.get("integration")
        if via:
            title = f"{title} · via {via['name']}"
            if "time" in spec["audience"] or "todos" in spec["audience"] or recipients:
                who.add(via["director_id"])
        else:
            who.discard(actor)
        who -= _disabled(session, type_)
        who.discard(None)
        if not who:
            return 0
        repo = NotificationRepo(session)
        now = utcnow()
        for did in who:
            prev = None
            if ref:
                prev = repo.first(Notification.director_id == did, Notification.type == type_,
                                  Notification.ref == ref, Notification.read_at.is_(None),
                                  Notification.created_at >= now - GROUP_WINDOW)
            if prev:
                prev.count += 1
                prev.title, prev.body, prev.actor_id, prev.created_at = title[:300], body, actor, now
            else:
                repo.create(director_id=did, type=type_, category=spec["category"], title=title[:300], body=body,
                            link=link[:200], channel_id=channel_id, actor_id=actor, ref=ref[:80])
        session.flush()
        for did in who:
            _prune(session, did)
        session.commit()
        from . import push as push_svc

        push_svc.notify(session, who, type_, title, body, link, ref)
        return len(who)
    except Exception:  # noqa: BLE001 - aviso nunca derruba a ação
        session.rollback()
        return 0


MESSAGE_MAX = 500


def send_message(session: Session, sender: int, to: int, text: str) -> dict:
    """Mensagem direta de um diretor para outro (aparece no correio do destinatário).
    Respeita o liga/desliga do destinatário para o tipo "direct_message"."""
    text = (text or "").strip()
    if not text:
        raise Invalid("Escreva a mensagem.")
    if len(text) > MESSAGE_MAX:
        raise Invalid(f"Mensagem muito longa (máx. {MESSAGE_MAX} caracteres).")
    if to == sender:
        raise Invalid("Escolha outro diretor: não dá para mandar mensagem para si mesmo.")
    drepo = DirectorRepo(session)
    target, me = drepo.get(to), drepo.get(sender)
    if not target or not me:
        raise NotFound("Diretor não encontrado.")
    if to in _disabled(session, "direct_message"):
        return {"delivered": False, "to": target.name}
    NotificationRepo(session).create(
        director_id=to, type="direct_message", category="voce", title=f"{me.name}: {text}"[:300],
        body=text, link="#/mail", actor_id=sender)
    _prune(session, to)
    session.commit()
    from . import push as push_svc

    push_svc.notify(session, {to}, "direct_message", f"{me.name}: {text}", "", "#/mail")
    return {"delivered": True, "to": target.name}


def _prune(session: Session, director_id: int) -> None:
    ids = session.scalars(select(Notification.id).where(Notification.director_id == director_id)
                          .order_by(Notification.created_at.desc(), Notification.id.desc())
                          .offset(KEEP_PER_DIRECTOR)).all()
    for nid in ids:
        session.delete(session.get(Notification, nid))


# ---------------------------------------------------------------- leitura
def to_out(n: Notification, names: dict[int, str]) -> dict:
    spec = TYPES.get(n.type, {})
    return {"id": n.id, "type": n.type, "type_label": spec.get("label", n.type), "category": n.category,
            "title": n.title, "body": n.body, "link": n.link, "channel_id": n.channel_id,
            "actor_id": n.actor_id, "actor": names.get(n.actor_id), "count": n.count,
            "created_at": n.created_at, "read": n.read_at is not None}


def inbox(session: Session, director_id: int, category: str | None = None, unread: bool = False,
          limit: int = 50, before_id: int | None = None) -> dict:
    conds = [Notification.director_id == director_id,
             Notification.category == category if category else None,
             Notification.read_at.is_(None) if unread else None,
             Notification.id < before_id if before_id else None]
    stmt = select(Notification).where(*[c for c in conds if c is not None]) \
        .order_by(Notification.created_at.desc(), Notification.id.desc()).limit(max(1, min(limit, 200)))
    rows = list(session.scalars(stmt))
    names = {d.id: d.name for d in DirectorRepo(session).list()}
    return {"items": [to_out(n, names) for n in rows], **summary(session, director_id)}


def summary(session: Session, director_id: int) -> dict:
    stmt = select(Notification.category, func.count()).where(
        Notification.director_id == director_id, Notification.read_at.is_(None)).group_by(Notification.category)
    by_cat = {c: n for c, n in session.execute(stmt)}
    return {"unread": sum(by_cat.values()), "unread_by_category": {k: by_cat.get(k, 0) for k in CATEGORIES}}


def unread_counts(session: Session) -> dict[int, int]:
    stmt = select(Notification.director_id, func.count()).where(Notification.read_at.is_(None)) \
        .group_by(Notification.director_id)
    return {d: n for d, n in session.execute(stmt)}


def mark_read(session: Session, director_id: int, ids: list[int] | None = None, unread: bool = False) -> dict:
    """ids=None marca todos. unread=True desfaz (marca como não lido)."""
    stmt = update(Notification).where(Notification.director_id == director_id)
    if ids is not None:
        stmt = stmt.where(Notification.id.in_(ids or [0]))
    session.execute(stmt.values(read_at=None if unread else utcnow()))
    session.commit()
    return summary(session, director_id)


def delete_read(session: Session, director_id: int) -> dict:
    for n in NotificationRepo(session).list(Notification.director_id == director_id, Notification.read_at.is_not(None)):
        session.delete(n)
    session.commit()
    return summary(session, director_id)


# ---------------------------------------------------------------- preferências
def types_for(session: Session, director_id: int) -> list[dict]:
    prefs = {p.type: p.enabled for p in NotificationPrefRepo(session).list(NotificationPref.director_id == director_id)}
    return [{**t, "category_label": CATEGORIES[t["category"]], "enabled": prefs.get(k, t["default"])}
            for k, t in TYPES.items()]


def set_prefs(session: Session, director_id: int, prefs: dict[str, bool]) -> list[dict]:
    repo = NotificationPrefRepo(session)
    for k, enabled in prefs.items():
        if k not in TYPES:
            continue
        row = repo.get((director_id, k))
        if row:
            row.enabled = bool(enabled)
        else:
            repo.create(director_id=director_id, type=k, enabled=bool(enabled))
    session.commit()
    return types_for(session, director_id)
