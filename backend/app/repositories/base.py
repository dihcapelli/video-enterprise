"""Repositório genérico: único ponto que conversa com o ORM/SQL.

Serviços dependem destes repositórios, nunca de SQL direto, o que facilita
trocar a persistência (ex.: PostgreSQL, outro ORM, API remota).
"""
from __future__ import annotations

from typing import Any, Generic, TypeVar

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import Base

M = TypeVar("M", bound=Base)


class Repository(Generic[M]):
    model: type[M]

    def __init__(self, session: Session):
        self.session = session

    def get(self, id_: Any) -> M | None:
        return self.session.get(self.model, id_)

    def list(self, *where, order_by=None) -> list[M]:
        stmt = select(self.model)
        for cond in where:
            if cond is not None:
                stmt = stmt.where(cond)
        if order_by is not None:
            stmt = stmt.order_by(*order_by) if isinstance(order_by, (list, tuple)) else stmt.order_by(order_by)
        return list(self.session.scalars(stmt))

    def first(self, *where) -> M | None:
        stmt = select(self.model)
        for cond in where:
            stmt = stmt.where(cond)
        return self.session.scalars(stmt.limit(1)).first()

    def add(self, obj: M) -> M:
        self.session.add(obj)
        self.session.flush()
        return obj

    def create(self, **fields) -> M:
        return self.add(self.model(**fields))

    def update(self, obj: M, **fields) -> M:
        for k, v in fields.items():
            setattr(obj, k, v)
        self.session.flush()
        return obj

    def delete(self, obj: M) -> None:
        self.session.delete(obj)
        self.session.flush()

    def count(self, *where) -> int:
        from sqlalchemy import func

        stmt = select(func.count()).select_from(self.model)
        for cond in where:
            stmt = stmt.where(cond)
        return int(self.session.scalar(stmt) or 0)
