from __future__ import annotations

from collections import defaultdict
from datetime import date

from sqlalchemy.orm import Session

from ..models import FinanceEntry, Note
from ..repositories import ChannelRepo, FinanceRepo, NoteRepo
from .errors import NotFound


def list_entries(session: Session, start: date | None = None, end: date | None = None,
                 channel_id: int | None = None, kind: str | None = None) -> list[FinanceEntry]:
    return FinanceRepo(session).list(
        FinanceEntry.date >= start if start else None,
        FinanceEntry.date <= end if end else None,
        FinanceEntry.channel_id == channel_id if channel_id else None,
        FinanceEntry.kind == kind if kind else None,
        order_by=[FinanceEntry.date.desc(), FinanceEntry.id.desc()],
    )


def create(session: Session, data: dict) -> FinanceEntry:
    e = FinanceRepo(session).create(**data)
    session.commit()
    return e


def update(session: Session, entry_id: int, data: dict) -> FinanceEntry:
    e = FinanceRepo(session).get(entry_id)
    if not e:
        raise NotFound("Lançamento não encontrado")
    FinanceRepo(session).update(e, **data)
    session.commit()
    return e


def delete(session: Session, entry_id: int) -> None:
    e = FinanceRepo(session).get(entry_id)
    if not e:
        raise NotFound("Lançamento não encontrado")
    FinanceRepo(session).delete(e)
    session.commit()


def summary(session: Session, start: date | None = None, end: date | None = None,
            channel_id: int | None = None) -> dict:
    rows = list_entries(session, start, end, channel_id)
    names = {c.id: c.name for c in ChannelRepo(session).list()}
    income = sum(r.amount for r in rows if r.kind == "income")
    expense = sum(r.amount for r in rows if r.kind == "expense")
    by_cat: dict[tuple[str, str], float] = defaultdict(float)
    by_month: dict[str, dict] = defaultdict(lambda: {"income": 0.0, "expense": 0.0})
    by_channel: dict[str, dict] = defaultdict(lambda: {"income": 0.0, "expense": 0.0})
    for r in rows:
        by_cat[(r.kind, r.category)] += r.amount
        by_month[r.date.strftime("%Y-%m")][r.kind] += r.amount
        by_channel[names.get(r.channel_id, "Geral")][r.kind] += r.amount
    return {
        "income": round(income, 2),
        "expense": round(expense, 2),
        "balance": round(income - expense, 2),
        "by_category": [
            {"kind": k, "category": c, "amount": round(v, 2)}
            for (k, c), v in sorted(by_cat.items(), key=lambda x: -x[1])
        ],
        "by_month": [
            {"month": m, **{k: round(v, 2) for k, v in d.items()},
             "balance": round(d["income"] - d["expense"], 2)}
            for m, d in sorted(by_month.items())
        ],
        "by_channel": [
            {"channel": n, **{k: round(v, 2) for k, v in d.items()},
             "balance": round(d["income"] - d["expense"], 2)}
            for n, d in sorted(by_channel.items())
        ],
    }


# ----- notas por módulo -----
def list_notes(session: Session, module: str) -> list[Note]:
    return NoteRepo(session).list(Note.module == module, order_by=[Note.pinned.desc(), Note.created_at.desc()])


def create_note(session: Session, data: dict, director_id: int | None) -> Note:
    n = NoteRepo(session).create(director_id=director_id, **data)
    session.commit()
    return n


def delete_note(session: Session, note_id: int) -> None:
    n = NoteRepo(session).get(note_id)
    if not n:
        raise NotFound("Nota não encontrada")
    NoteRepo(session).delete(n)
    session.commit()
