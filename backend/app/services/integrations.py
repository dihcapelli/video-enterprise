"""Chaves de integração: n8n, Make, Zapier e afins chamando a API do Studio.

- O diretor cria a chave em Ajustes, com nome e escopos. O token (`stk_...`) aparece UMA vez;
  no banco fica só o hash SHA-256 e o começo do token, para reconhecer qual é qual.
- A chave age como o diretor dono: as mesmas regras de edição dele valem (time, collab...).
- Cada escopo libera rotas exatas (método + caminho). Qualquer outra rota responde 403, inclusive
  as de criar e revogar chaves: uma chave nunca cria outra.
- Limite de chamadas por minuto por chave (429). Chave revogada para de valer na hora.
- O que a integração faz aparece no Correio com "via <nome>" e chega também ao dono.
"""
from __future__ import annotations

import hashlib
import hmac
import re
import secrets
import threading
import time

from sqlalchemy.orm import Session

from ..models import IntegrationKey
from ..models import now as utcnow
from ..repositories import ChannelRepo, DirectorRepo, IntegrationKeyRepo
from .errors import Forbidden, Invalid, NotFound, TooManyAttempts, Unauthorized

TOKEN_PREFIX = "stk_"
MAX_KEYS = 20  # chaves ativas por diretor
RATE_PER_MIN = 60
SESSION_INFO = "integration"  # session.info[...] = {"id", "name", "director_id"} durante o pedido

# escopo -> (rótulo, [(método, caminho)])
SCOPES: dict[str, tuple[str, list[tuple[str, str]]]] = {
    "channels:read": ("Ler a lista de canais/times (para saber os IDs)", [("GET", r"/api/channels(/\d+)?")]),
    "tasks:create": ("Criar tarefas", [("POST", r"/api/tasks")]),
    "ideas:create": ("Criar ideias", [("POST", r"/api/ideas")]),
    "items:create": ("Criar itens de produção", [("POST", r"/api/items")]),
    "notify": ("Mandar avisos para o Correio", [("POST", r"/api/integrations/notify")]),
}
ALWAYS = [("GET", r"/api/integrations/me")]  # qualquer chave pode conferir quem ela é
_COMPILED = {k: [(m, re.compile(p)) for m, p in v[1]] for k, v in SCOPES.items()}
_ALWAYS = [(m, re.compile(p)) for m, p in ALWAYS]

_hits: dict[str, list[float]] = {}
_lock = threading.Lock()


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def scopes_catalog() -> list[dict]:
    return [{"key": k, "label": v[0]} for k, v in SCOPES.items()]


def _scopes_of(row: IntegrationKey) -> list[str]:
    return [s for s in (row.scopes or "").split(",") if s]


def to_out(row: IntegrationKey) -> dict:
    return {"id": row.id, "name": row.name, "prefix": row.prefix, "scopes": _scopes_of(row),
            "created_at": row.created_at, "last_used_at": row.last_used_at, "uses": row.uses,
            "revoked": row.revoked_at is not None, "revoked_at": row.revoked_at}


# ---------------------------------------------------------------- gestão (diretor logado)
def list_for(session: Session, director_id: int) -> list[dict]:
    rows = IntegrationKeyRepo(session).list(IntegrationKey.director_id == director_id,
                                            order_by=IntegrationKey.id.desc())
    return [to_out(r) for r in rows]


def create(session: Session, director_id: int, name: str, scopes: list[str]) -> dict:
    name = (name or "").strip()
    if not name:
        raise Invalid("Dê um nome para a chave (ex.: n8n).")
    picked = [s for s in dict.fromkeys(scopes or [])]
    unknown = [s for s in picked if s not in SCOPES]
    if unknown:
        raise Invalid(f"Permissão desconhecida: {', '.join(unknown)}")
    if not picked:
        raise Invalid("Escolha pelo menos uma permissão.")
    repo = IntegrationKeyRepo(session)
    active = repo.count(IntegrationKey.director_id == director_id, IntegrationKey.revoked_at.is_(None))
    if active >= MAX_KEYS:
        raise Invalid(f"Limite de {MAX_KEYS} chaves ativas. Revogue alguma antes de criar outra.")
    token = TOKEN_PREFIX + secrets.token_urlsafe(32)
    row = repo.create(director_id=director_id, name=name[:60], token_hash=_hash(token),
                      prefix=token[:12], scopes=",".join(picked))
    session.commit()
    return {**to_out(row), "token": token}


def revoke(session: Session, director_id: int, key_id: int) -> dict:
    row = IntegrationKeyRepo(session).get(key_id)
    if not row or row.director_id != director_id:
        raise NotFound("Chave não encontrada.")
    if row.revoked_at is None:
        row.revoked_at = utcnow()
        session.commit()
    return to_out(row)


# ---------------------------------------------------------------- autenticação (chamada externa)
def is_integration_token(token: str | None) -> bool:
    return bool(token) and token.startswith(TOKEN_PREFIX)


def _allowed(scopes: list[str], method: str, path: str) -> bool:
    rules = list(_ALWAYS)
    for s in scopes:
        rules += _COMPILED.get(s, [])
    return any(m == method and p.fullmatch(path) for m, p in rules)


def _rate(key: str) -> None:
    now = time.time()
    with _lock:
        recent = [t for t in _hits.get(key, []) if now - t < 60]
        if len(recent) >= RATE_PER_MIN:
            _hits[key] = recent
            raise TooManyAttempts(f"Limite de {RATE_PER_MIN} chamadas por minuto desta chave. Espere um pouco.")
        recent.append(now)
        _hits[key] = recent


def authenticate(session: Session, token: str, method: str, path: str) -> int:
    """Valida a chave para esta rota e devolve o diretor dono. Marca o pedido como 'via integração'."""
    digest = _hash(token)
    row = IntegrationKeyRepo(session).first(IntegrationKey.token_hash == digest)
    if not row or not hmac.compare_digest(row.token_hash, digest) or row.revoked_at is not None:
        raise Unauthorized("Chave de integração inválida ou revogada.")
    if not DirectorRepo(session).get(row.director_id):
        raise Unauthorized("Chave de integração inválida ou revogada.")
    if not _allowed(_scopes_of(row), method.upper(), path.rstrip("/") or "/"):
        raise Forbidden(f"A chave '{row.name}' não tem permissão para {method.upper()} {path}.")
    _rate(row.token_hash)
    row.last_used_at = utcnow()
    row.uses = (row.uses or 0) + 1
    session.commit()
    session.info[SESSION_INFO] = {"id": row.id, "name": row.name, "director_id": row.director_id}
    return row.director_id


def current(session: Session) -> dict | None:
    return session.info.get(SESSION_INFO)


# ---------------------------------------------------------------- avisos
def whoami(session: Session) -> dict:
    info = current(session)
    if not info:
        raise Forbidden("Esta rota é só para chaves de integração.")
    row = IntegrationKeyRepo(session).get(info["id"])
    d = DirectorRepo(session).get(info["director_id"])
    return {"key": info["name"], "prefix": row.prefix if row else "", "scopes": _scopes_of(row) if row else [],
            "director_id": info["director_id"], "director": d.name if d else ""}


def notify(session: Session, title: str, body: str = "", channel_id: int | None = None,
           director_id: int | None = None, link: str = "") -> dict:
    """Aviso no Correio vindo da integração: para o time (channel_id), para um diretor ou, sem
    nenhum dos dois, para o dono da chave."""
    from . import notifications as notif_svc

    info = current(session)
    if not info:
        raise Forbidden("Esta rota é só para chaves de integração.")
    title = (title or "").strip()
    if not title:
        raise Invalid("Informe o título do aviso.")
    link = (link or "").strip()
    if link and not link.startswith("#/"):
        raise Invalid("O link precisa ser uma tela do Studio, começando com #/ (ex.: #/ideas).")
    if channel_id is not None and not ChannelRepo(session).get(channel_id):
        raise NotFound("Canal/time não encontrado.")
    if director_id is not None and not DirectorRepo(session).get(director_id):
        raise NotFound("Diretor não encontrado.")
    recipients = None if (channel_id or director_id) else {info["director_id"]}
    sent = notif_svc.emit(session, "integration_notice", title, actor=info["director_id"], channel_id=channel_id,
                          to=director_id, body=body or "", link=link or "#/mail", recipients=recipients)
    return {"delivered": sent}
