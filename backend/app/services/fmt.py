"""Formatos brasileiros para textos gerados pelo servidor (agentes, notas, mensagens)."""
from __future__ import annotations

from datetime import date, datetime


def br_date(v: date | datetime | str | None) -> str:
    """DD/MM/AAAA. Aceita date, datetime ou texto ISO ("AAAA-MM-DD...")."""
    if not v:
        return "—"
    if isinstance(v, (date, datetime)):
        return v.strftime("%d/%m/%Y")
    s = str(v)
    try:
        return date.fromisoformat(s[:10]).strftime("%d/%m/%Y")
    except ValueError:
        return s


def br_datetime(v: datetime | None) -> str:
    """DD/MM/AAAA HH:mm."""
    return v.strftime("%d/%m/%Y %H:%M") if v else "—"
