"""Cache que vive só dentro de uma sessão do banco (um pedido HTTP).

Serve para leituras que o mesmo pedido repete muitas vezes (mapa de permissões, configurações).
Qualquer gravação na sessão (flush, commit, rollback, UPDATE/DELETE em massa) apaga o cache,
então uma leitura feita depois de uma mudança sempre vem do banco: nada de dado velho.
"""
from __future__ import annotations

from collections.abc import Callable
from typing import TypeVar

from sqlalchemy import event
from sqlalchemy.orm import Session

T = TypeVar("T")
_KEY = "_request_cache"


def cached(session: Session, key: str, load: Callable[[], T]) -> T:
    store = session.info.setdefault(_KEY, {})
    if key not in store:
        store[key] = load()
    return store[key]


def clear(session: Session, *_args) -> None:
    session.info.pop(_KEY, None)


event.listen(Session, "after_flush", clear)
event.listen(Session, "after_commit", clear)
event.listen(Session, "after_soft_rollback", clear)


@event.listens_for(Session, "do_orm_execute")
def _bulk_write(state) -> None:
    if state.is_update or state.is_delete or state.is_insert:
        clear(state.session)
