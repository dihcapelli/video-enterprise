"""Rotas: desempenho dos vídeos no YouTube (Resultados)."""
from __future__ import annotations

from fastapi import APIRouter

from ..services import performance as perf_svc
from ..services import permissions as perm
from ..services import radar as radar_svc
from ..services import youtube as yt_svc
from .deps import DB, Me

router = APIRouter(tags=["resultados"])


@router.get("/results/{channel_id}")
def channel_results(channel_id: int, db: DB):
    """Cada vídeo publicado (e formato) do canal comparado com a mediana do próprio canal."""
    return perf_svc.results(db, channel_id)


@router.post("/results/{channel_id}/collect")
def collect_now(channel_id: int, db: DB, me: Me):
    """Lê agora o YouTube para este canal (custa poucas unidades da cota diária)."""
    perm.require_channel(db, me, channel_id)
    out = perf_svc.collect(db, yt_svc.client(on_call=radar_svc.call_logger(db.get_bind(), "resultados")), channel_id)
    return {**out, "results": perf_svc.results(db, channel_id)}
