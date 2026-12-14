"""Checklist de risco antes de publicar.

Ligado em Ajustes (padrão), concluir a ÚLTIMA etapa de um item (o momento em que ele conta como
publicado) exige que alguém confirme cada pergunta como "ok" ou "não se aplica". A confirmação vale
só enquanto o item está na última etapa: se ele voltar para retrabalho e retornar, confirma de novo.
Vale também para a aprovação da IA na última etapa e para qualquer chamada de fora (integrações).
"""
from __future__ import annotations

import json
from datetime import datetime

from sqlalchemy.orm import Session

from ..models import ProductionItem
from ..models import now as utcnow
from ..repositories import DirectorRepo, ItemRepo
from . import item_talk, stage_ai
from . import pipelines as pipelines_svc
from . import settings as settings_svc
from .errors import ChecklistRequired, Conflict, Invalid, NotFound

ANSWERS = ("ok", "na")
AI_ROOMS = ("embalagem", "producao", "publicacao")


def questions(session: Session) -> list[str]:
    return [q for q in settings_svc.get_all(session)["checklist_questions"].splitlines() if q.strip()]


def enabled(session: Session) -> bool:
    return bool(settings_svc.get_all(session)["checklist_on"])


def is_last_stage(session: Session, it: ProductionItem) -> bool:
    from ..repositories import ChannelRepo

    stages = list(pipelines_svc.effective_for(session, ChannelRepo(session).get(it.channel_id)).stages)
    return bool(stages) and (it.stage_id or stages[0].id) == stages[-1].id


def ai_hint(session: Session, it: ProductionItem) -> str:
    """As salas da esteira marcam `declarar_ia` quando há imagem realista gerada por IA."""
    etapas = stage_ai.approved_by_room(session, it.id)
    if any(isinstance(etapas.get(r), dict) and etapas[r].get("declarar_ia") is True for r in AI_ROOMS):
        return ("A IA indicou que este vídeo tem conteúdo realista gerado por IA: marque "
                '"conteúdo alterado ou sintético" no upload do YouTube.')
    return ""


def _saved(it: ProductionItem) -> dict | None:
    try:
        data = json.loads(it.checklist_json or "")
    except json.JSONDecodeError:
        return None
    return data if isinstance(data, dict) else None


def _valid(session: Session, it: ProductionItem, data: dict | None) -> bool:
    """Confirmação feita nesta passagem pela última etapa e com as perguntas atuais."""
    if not data or not data.get("at"):
        return False
    try:
        at = datetime.fromisoformat(data["at"])
    except ValueError:
        return False
    if it.stage_entered_at and at < it.stage_entered_at:
        return False
    return [a.get("q") for a in data.get("answers") or []] == questions(session)


def state(session: Session, item_id: int) -> dict:
    it = ItemRepo(session).get(item_id)
    if not it:
        raise NotFound("Item não encontrado")
    last = is_last_stage(session, it)
    data = _saved(it)
    ok = _valid(session, it, data)
    return {"item_id": it.id, "title": it.title, "enabled": enabled(session), "last_stage": last,
            "required": enabled(session) and last and it.status == "active" and not ok,
            "questions": questions(session), "hint": ai_hint(session, it), "confirmed": ok,
            "confirmation": data if ok else None}


def confirm(session: Session, item_id: int, me: int, answers: list[dict]) -> dict:
    it = ItemRepo(session).get(item_id)
    if not it:
        raise NotFound("Item não encontrado")
    if it.status != "active":
        raise Conflict("Item já concluído")
    if not is_last_stage(session, it):
        raise Conflict("O checklist é da última etapa: avance o item até ela antes.")
    qs = questions(session)
    if len(answers) != len(qs) or any((a.get("q") or "") != q for a, q in zip(answers, qs, strict=False)):
        raise Invalid("As perguntas do checklist mudaram. Feche e abra de novo.")
    if any(a.get("a") not in ANSWERS for a in answers):
        raise Invalid('Marque todas as perguntas como "ok" ou "não se aplica".')
    d = DirectorRepo(session).get(me)
    it.checklist_json = json.dumps({"answers": [{"q": a["q"], "a": a["a"]} for a in answers], "by": me,
                                    "by_name": d.name if d else "", "at": utcnow().isoformat()}, ensure_ascii=False)
    session.commit()
    na = sum(1 for a in answers if a["a"] == "na")
    item_talk.record(session, it.id, "checklist", me, to_stage=f"{len(answers) - na} ok · {na} não se aplica")
    return state(session, item_id)


def require(session: Session, it: ProductionItem) -> None:
    """Levanta ChecklistRequired se for publicar (última etapa) sem o checklist confirmado."""
    if it.status == "active" and enabled(session) and is_last_stage(session, it) and not _valid(session, it, _saved(it)):
        raise ChecklistRequired("Antes de publicar, confirme o checklist de risco (originalidade, direitos, declaração de IA...).")
