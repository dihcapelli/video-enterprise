"""Calendário editorial: publicados, planejados, prazos e constância por plataforma."""
from __future__ import annotations

from datetime import date

from fastapi import APIRouter

from ..services import calendar as svc
from .deps import DB, Me

router = APIRouter(tags=["calendário"])


@router.get("/calendar")
def calendar_view(start: date, end: date, db: DB, me: Me, channel_id: int | None = None,
                  platform_id: int | None = None, director_id: int | None = None):
    return svc.view(db, start, end, channel_id, platform_id, director_id)
