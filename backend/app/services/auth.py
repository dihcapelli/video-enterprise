"""Senha por diretor e token de sessão assinado (sem dependências externas).

- Senha: PBKDF2-HMAC-SHA256 com sal aleatório ("pbkdf2$iteracoes$sal$hash").
- Token: "<diretor>.<expira>.<assinatura>", HMAC-SHA256 com o segredo da instalação.
  A assinatura inclui um trecho do hash da senha: trocar a senha invalida as sessões antigas.
- Segredo: variável STUDIO_SECRET ou, se ausente, gerado uma vez e guardado em app_settings.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import os
import secrets
import threading
import time

from sqlalchemy.orm import Session

from ..models import Director
from ..repositories import DirectorRepo, SettingRepo
from .errors import Conflict, Invalid, NotFound, TooManyAttempts, Unauthorized

ITERATIONS = 200_000
MIN_PASSWORD = 4
SESSION_DAYS = int(os.getenv("SESSION_DAYS", "30"))
_failures: dict[int, list[float]] = {}
_lock = threading.Lock()


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, ITERATIONS)
    return f"pbkdf2${ITERATIONS}${base64.b64encode(salt).decode()}${base64.b64encode(digest).decode()}"


def verify_password(password: str, stored: str | None) -> bool:
    try:
        _, iters, salt, digest = (stored or "").split("$")
        test = hashlib.pbkdf2_hmac("sha256", password.encode(), base64.b64decode(salt), int(iters))
        return hmac.compare_digest(test, base64.b64decode(digest))
    except (ValueError, TypeError):
        return False


def check_strength(password: str) -> None:
    if len(password or "") < MIN_PASSWORD:
        raise Invalid(f"A senha precisa ter pelo menos {MIN_PASSWORD} caracteres")


_SECRET_CACHE: dict[str, bytes] = {}  # por banco: a chave gravada no banco nunca muda depois de criada


def _secret(session: Session) -> bytes:
    env = os.getenv("STUDIO_SECRET")
    if env:
        return env.encode()
    db_key = str(session.get_bind().url)
    if db_key in _SECRET_CACHE:
        return _SECRET_CACHE[db_key]
    repo = SettingRepo(session)
    row = repo.get("auth_secret")
    if not row:
        row = repo.create(key="auth_secret", value=secrets.token_hex(32))
        session.commit()
    _SECRET_CACHE[db_key] = row.value.encode()
    return _SECRET_CACHE[db_key]


def _sign(session: Session, director: Director, exp: int) -> str:
    msg = f"{director.id}.{exp}.{(director.password_hash or '')[-24:]}".encode()
    return hmac.new(_secret(session), msg, hashlib.sha256).hexdigest()[:40]


def issue_token(session: Session, director: Director) -> str:
    exp = int(time.time()) + SESSION_DAYS * 86400
    return f"{director.id}.{exp}.{_sign(session, director, exp)}"


def director_from_token(session: Session, token: str | None) -> int | None:
    try:
        did, exp, sig = (token or "").split(".")
        did_i, exp_i = int(did), int(exp)
    except ValueError:
        return None
    if exp_i < time.time():
        return None
    d = DirectorRepo(session).get(did_i)
    if not d or not d.password_hash:
        return None
    return d.id if hmac.compare_digest(sig, _sign(session, d, exp_i)) else None


MAX_FAILS = 5  # erros seguidos que trancam a sala
LOCK_S = 15 * 60  # por quanto tempo (contado a partir do último erro)


def _throttle(director_id: int) -> None:
    """Depois de 5 senhas erradas em 15 minutos, a sala fica trancada por 15 minutos (429).

    Com senha mínima de 4 caracteres, 5 tentativas por minuto ainda permitiam ~7.200 por dia;
    agora são no máximo ~480 por dia por sala."""
    now = time.time()
    with _lock:
        recent = [t for t in _failures.get(director_id, []) if now - t < LOCK_S]
        _failures[director_id] = recent
        if len(recent) >= MAX_FAILS:
            wait = max(1, int((LOCK_S - (now - recent[-1])) // 60) + 1)
            raise TooManyAttempts(f"Muitas tentativas erradas. A sala fica trancada por {wait} min; tente de novo depois.")


def _fail(director_id: int) -> None:
    with _lock:
        _failures.setdefault(director_id, []).append(time.time())


def login(session: Session, director_id: int, password: str) -> tuple[Director, str]:
    d = DirectorRepo(session).get(director_id)
    if not d:
        raise NotFound("Diretor não encontrado")
    if not d.password_hash:
        raise Conflict("Esta sala ainda não tem senha. Defina uma para entrar.")
    _throttle(d.id)
    if not verify_password(password, d.password_hash):
        _fail(d.id)
        raise Unauthorized("Senha incorreta")
    _failures.pop(d.id, None)
    return d, issue_token(session, d)


def setup_password(session: Session, director_id: int, password: str) -> tuple[Director, str]:
    """Primeiro acesso de salas criadas antes das senhas existirem."""
    d = DirectorRepo(session).get(director_id)
    if not d:
        raise NotFound("Diretor não encontrado")
    if d.password_hash:
        raise Conflict("Esta sala já tem senha")
    check_strength(password)
    d.password_hash = hash_password(password)
    session.commit()
    return d, issue_token(session, d)


def change_password(session: Session, director_id: int, current: str, new: str) -> str:
    d = DirectorRepo(session).get(director_id)
    if not d or not verify_password(current, d.password_hash):
        raise Unauthorized("Senha atual incorreta")
    check_strength(new)
    d.password_hash = hash_password(new)
    session.commit()
    return issue_token(session, d)
