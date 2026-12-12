"""Dependências HTTP compartilhadas.

Identidade: token de sessão no cabeçalho `Authorization: Bearer <token>`, emitido em
POST /api/auth/login (senha por diretor), ou chave de integração `stk_...` (ver services/integrations).
`Actor` é opcional (None sem login); `Me` exige login.
"""
from __future__ import annotations

from typing import Annotated

from fastapi import Depends, Header, Request
from sqlalchemy.orm import Session

from ..db import get_session
from ..services import auth, integrations
from ..services.errors import Unauthorized

DB = Annotated[Session, Depends(get_session)]


def current_director(request: Request, session: DB, authorization: Annotated[str | None, Header()] = None) -> int | None:
    if authorization and authorization.lower().startswith("bearer "):
        token = authorization[7:].strip()
        if integrations.is_integration_token(token):
            # Chave fixa (n8n...): age como o diretor dono, só nas rotas dos escopos dela.
            return integrations.authenticate(session, token, request.method, request.url.path)
        return auth.director_from_token(session, token)
    return None


Actor = Annotated[int | None, Depends(current_director)]


def require_login(actor: Actor) -> int:
    if not actor:
        raise Unauthorized("Faça login na sua sala para continuar.")
    return actor


Me = Annotated[int, Depends(require_login)]
