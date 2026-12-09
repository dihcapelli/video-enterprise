"""Dependências HTTP compartilhadas.

`current_director` lê o cabeçalho X-Director-Id (seleção de sala no modo local).
Para o deploy online, troque a implementação por validação de token/sessão
(ex.: JWT por diretor) sem tocar nos serviços.
"""
from __future__ import annotations

from typing import Annotated

from fastapi import Depends, Header
from sqlalchemy.orm import Session

from ..db import get_session
from ..repositories import DirectorRepo

DB = Annotated[Session, Depends(get_session)]


def current_director(session: DB, x_director_id: Annotated[int | None, Header()] = None) -> int | None:
    if x_director_id and DirectorRepo(session).get(x_director_id):
        return x_director_id
    return None


Actor = Annotated[int | None, Depends(current_director)]
