"""Comentários e linha do tempo dos itens de produção.

Comentários: qualquer diretor logado comenta (todos veem tudo); só quem escreveu apaga.
Histórico: as rotas registram cada mudança de etapa com o nome das etapas (que podem ser apagadas depois).
"""
from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import ItemComment, ItemHistory
from ..repositories import DirectorRepo, ItemCommentRepo, ItemHistoryRepo, ItemRepo
from .errors import Forbidden, Invalid, NotFound

COMMENT_MAX = 1000
ACTIONS = {
    "created": "criou o item",
    "advanced": "concluiu a etapa",
    "finished": "finalizou o item",
    "back": "voltou para retrabalho",
    "moved": "moveu o item",
    "reopened": "reabriu o item",
    "renamed": "trocou o título",
    "checklist": "confirmou o checklist antes de publicar",
}


def _names(session: Session) -> dict[int, str]:
    return {d.id: d.name for d in DirectorRepo(session).list()}


def _item(session: Session, item_id: int):
    it = ItemRepo(session).get(item_id)
    if not it:
        raise NotFound("Item não encontrado")
    return it


def comment_counts(session: Session, item_ids: list[int]) -> dict[int, int]:
    if not item_ids:
        return {}
    rows = session.execute(select(ItemComment.item_id, func.count()).where(ItemComment.item_id.in_(item_ids))
                           .group_by(ItemComment.item_id)).all()
    return {i: n for i, n in rows}


def comment_out(c: ItemComment, names: dict[int, str], me: int | None = None) -> dict:
    return {"id": c.id, "item_id": c.item_id, "director_id": c.director_id,
            "author": names.get(c.director_id, "Ex-diretor"), "text": c.text, "created_at": c.created_at,
            "can_delete": me is not None and c.director_id == me}


def history_out(h: ItemHistory, names: dict[int, str]) -> dict:
    return {"id": h.id, "action": h.action, "label": ACTIONS.get(h.action, h.action),
            "from_stage": h.from_stage, "to_stage": h.to_stage,
            "author": names.get(h.director_id, "Alguém") if h.director_id else "Sistema", "created_at": h.created_at}


def thread(session: Session, item_id: int, me: int) -> dict:
    """Conversa (mais antigas primeiro) e linha do tempo (mais recentes primeiro) de um item."""
    _item(session, item_id)
    names = _names(session)
    comments = ItemCommentRepo(session).list(ItemComment.item_id == item_id,
                                             order_by=[ItemComment.created_at, ItemComment.id])
    history = ItemHistoryRepo(session).list(ItemHistory.item_id == item_id,
                                            order_by=[ItemHistory.created_at.desc(), ItemHistory.id.desc()])
    return {"comments": [comment_out(c, names, me) for c in comments],
            "history": [history_out(h, names) for h in history[:50]]}


def add_comment(session: Session, item_id: int, director_id: int, text: str) -> dict:
    _item(session, item_id)
    text = (text or "").strip()
    if not text:
        raise Invalid("Escreva o comentário.")
    if len(text) > COMMENT_MAX:
        raise Invalid(f"Comentário muito longo (máx. {COMMENT_MAX} caracteres).")
    c = ItemCommentRepo(session).create(item_id=item_id, director_id=director_id, text=text)
    session.commit()
    return comment_out(c, _names(session), director_id)


def delete_comment(session: Session, comment_id: int, director_id: int) -> int:
    """Apaga o próprio comentário. Devolve o item, para a tela recarregar a conversa."""
    repo = ItemCommentRepo(session)
    c = repo.get(comment_id)
    if not c:
        raise NotFound("Comentário não encontrado")
    if c.director_id != director_id:
        raise Forbidden("Só quem escreveu pode apagar o comentário.")
    item_id = c.item_id
    repo.delete(c)
    session.commit()
    return item_id


def record(session: Session, item_id: int, action: str, actor: int | None,
           from_stage: str = "", to_stage: str = "") -> None:
    """Grava um passo na linha do tempo. Nunca derruba a ação que já deu certo."""
    try:
        ItemHistoryRepo(session).create(item_id=item_id, action=action, director_id=actor,
                                        from_stage=(from_stage or "")[:120], to_stage=(to_stage or "")[:120])
        session.commit()
    except Exception:  # pragma: no cover
        session.rollback()
