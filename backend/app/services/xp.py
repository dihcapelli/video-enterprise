"""XP e Level: a única mecânica gamificada do sistema.

Curva geométrica configurável: o level L -> L+1 custa base * growth^(L-1).
Com base=100 e growth=1.25: L2=100, L3=225, L4=381, L5=576 XP acumulado...
"""
from __future__ import annotations

from sqlalchemy.orm import Session

from ..repositories import XpRepo
from . import settings as settings_svc

MAX_LEVEL = 999


def level_from_xp(xp: int, base: int = 100, growth: float = 1.25) -> dict:
    xp = max(0, int(xp))
    level, floor, cost = 1, 0, float(base)
    while xp >= floor + cost and level < MAX_LEVEL:
        floor += cost
        level += 1
        cost *= growth
    floor_i, next_i = int(round(floor)), int(round(floor + cost))
    span = max(1, next_i - floor_i)
    return {
        "level": level,
        "xp": xp,
        "level_floor_xp": floor_i,
        "next_level_xp": next_i,
        "progress": round(min(1.0, (xp - floor_i) / span), 4),
    }


def progress_for(session: Session, director_id: int) -> dict:
    cfg = settings_svc.get_all(session)
    total = XpRepo(session).total_for(director_id)
    return level_from_xp(total, cfg["level_base_xp"], cfg["level_growth"])


def award(session: Session, director_id: int, amount: int, source: str, ref: str, description: str) -> bool:
    """Registra XP. Retorna True se o diretor subiu de level."""
    if amount == 0:
        return False
    before = progress_for(session, director_id)["level"]
    XpRepo(session).create(
        director_id=director_id, amount=amount, source=source, ref=ref, description=description[:200]
    )
    return progress_for(session, director_id)["level"] > before


def already_awarded(session: Session, ref: str) -> bool:
    """True se o saldo de XP para essa referência é positivo (evita farm avançando/voltando)."""
    from sqlalchemy import func, select

    from ..models import XpEvent

    total = session.scalar(select(func.coalesce(func.sum(XpEvent.amount), 0)).where(XpEvent.ref == ref))
    return (total or 0) > 0


def revoke(session: Session, ref: str, description: str) -> None:
    """Estorna (lançamento negativo) o XP concedido para uma referência."""
    from ..models import XpEvent

    repo = XpRepo(session)
    by_director: dict[int, int] = {}
    for ev in repo.list(XpEvent.ref == ref):
        by_director[ev.director_id] = by_director.get(ev.director_id, 0) + ev.amount
    for director_id, total in by_director.items():
        if total > 0:
            repo.create(director_id=director_id, amount=-total, source="reversal", ref=ref, description=description)
