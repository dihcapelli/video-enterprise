"""Dependências HTTP compartilhadas.

Identidade: token de sessão no cabeçalho `Authorization: Bearer <token>`, emitido em
POST /api/auth/login (senha por diretor). `Actor` é opcional (None sem login); `Me` exige login.
"""
from __future__ import annotations

from typing import Annotated

from fastapi import Depends, Header
from sqlalchemy.orm import Session

from ..db import get_session
from ..services import auth
from ..services.errors import Unauthorized

DB = Annotated[Session, Depends(get_session)]


def current_director(session: DB, authorization: Annotated[str | None, Header()] = None) -> int | None:
    if authorization and authorization.lower().startswith("bearer "):
        return auth.director_from_token(session, authorization[7:].strip())
    return None


Actor = Annotated[int | None, Depends(current_director)]


def require_login(actor: Actor) -> int:
    if not actor:
        raise Unauthorized("Faça login na sua sala para continuar.")
    return actor


Me = Annotated[int, Depends(require_login)]
