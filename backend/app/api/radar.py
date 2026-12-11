"""Rotas: Radar de Nichos (pesquisas, canais analisados, vídeos → outlier/ideia)."""
from __future__ import annotations

from fastapi import APIRouter, BackgroundTasks, Response

from .. import schemas as s
from ..services import permissions as perm
from ..services import radar as radar_svc
from ..services import radar_niches as niches_svc
from ..services import youtube as yt_svc
from .deps import DB, Me

router = APIRouter(prefix="/radar", tags=["radar"])


def _client(db):
    return yt_svc.client(budget=radar_svc.budget_guard(db), on_call=radar_svc.call_logger(db.get_bind(), "radar"))


@router.get("/meta")
def meta(db: DB):
    """Países, idiomas, categorias, cota do dia (Radar e total) e se há chave."""
    return radar_svc.meta(db)


@router.get("/searches")
def searches(db: DB):
    return {"items": radar_svc.list_searches(db), "quota": radar_svc.quota(db)}


@router.post("/searches", status_code=201)
def create_search(body: s.RadarSearchIn, background: BackgroundTasks, db: DB, me: Me, response: Response):
    """Cria a pesquisa e começa a rodar em segundo plano. estimate_only=true só devolve a cota estimada."""
    data = body.model_dump()
    if body.channel_id:
        perm.require_channel(db, me, body.channel_id)
    if body.estimate_only:
        response.status_code = 200  # só estima: não cria nada
        saved = radar_svc.RadarChannelRepo(db).count(radar_svc.or_(radar_svc.RadarChannel.favorite.is_(True),
                                                                     radar_svc.RadarChannel.watch.is_(True)))
        lang = body.language or radar_svc.TERMS["idioma_do_pais"].get(body.country.upper(), "pt")
        mc = body.max_channels or (radar_svc.DEEP["max_channels"] if body.kind == "profundo" else 30)
        return {"units": radar_svc.estimate(body.kind, body.category, lang, body.terms, body.links, body.pages,
                                            mc, saved), "quota": radar_svc.quota(db)}
    yt_svc.client()  # sem chave: avisa já, antes de criar a pesquisa
    out = radar_svc.create_search(db, data, me)
    background.add_task(radar_svc.run_search, db.get_bind(), out["id"])
    return out


@router.post("/searches/{search_id}/cancel")
def cancel(search_id: int, db: DB, me: Me):
    return radar_svc.cancel(db, search_id)


@router.post("/searches/{search_id}/resume")
def resume(search_id: int, background: BackgroundTasks, db: DB, me: Me):
    out = radar_svc.resume(db, search_id)
    background.add_task(radar_svc.run_search, db.get_bind(), search_id)
    return out


@router.post("/searches/{search_id}/ai-prompt")
def ai_prompt(search_id: int, db: DB, me: Me):
    """Modo manual da checagem de tema: o texto para colar num chat do claude.ai."""
    return radar_svc.ai_prompt(db, search_id)


@router.post("/searches/{search_id}/ai-answer")
def ai_answer(search_id: int, body: s.RadarAiAnswerIn, db: DB, me: Me):
    """Resposta colada do claude.ai (ou skip=true): cria os outliers que ficaram no tema e conclui."""
    return radar_svc.ai_answer(db, search_id, body.resposta, body.skip)


@router.get("/channels")
def channels(db: DB, language: str | None = None, country: str | None = None, category: str | None = None,
             min_score: float | None = None, max_subs: int | None = None, saved: str | None = None, q: str | None = None,
             format: str | None = None, order: str | None = None, page: int = 1, search_id: int | None = None):
    return radar_svc.list_channels(db, {"language": language, "country": country, "category": category,
                                        "min_score": min_score, "max_subs": max_subs, "saved": saved, "q": q,
                                        "format": format, "order": order, "page": page, "search_id": search_id})


@router.get("/channels/{channel_id}")
def channel(channel_id: int, db: DB):
    return radar_svc.channel_detail(db, channel_id)


@router.patch("/channels/{channel_id}")
def update_channel(channel_id: int, body: s.RadarChannelPatch, db: DB, me: Me):
    return radar_svc.update_channel(db, channel_id, body.model_dump(exclude_unset=True))


@router.post("/channels/{channel_id}/refresh")
def refresh_channel(channel_id: int, db: DB, me: Me):
    """Analisa de novo agora (~3 unidades)."""
    return radar_svc.refresh_channel(db, channel_id, _client(db))


@router.post("/videos/{video_id}/outlier", status_code=201)
def video_outlier(video_id: int, body: s.RadarVideoActionIn, db: DB, me: Me):
    if body.channel_id:
        perm.require_channel(db, me, body.channel_id)
    return radar_svc.video_to_outlier(db, video_id, body.channel_id, body.niche, me)


@router.post("/videos/{video_id}/idea", status_code=201)
def video_idea(video_id: int, body: s.RadarVideoActionIn, db: DB, me: Me):
    if body.channel_id:
        perm.require_channel(db, me, body.channel_id)
    return radar_svc.video_to_idea(db, video_id, body.channel_id, me)


# ---------------------------------------------------------------- subnichos (fase 2)
@router.get("/niches")
def niches(db: DB, market: str = "", search_id: int | None = None, hidden: bool = False):
    return niches_svc.list_niches(db, market, search_id, hidden)


@router.post("/niches/ai-prompt")
def niches_ai_prompt(db: DB, me: Me):
    """Modo manual: o texto para colar num chat do claude.ai (subnichos sem nome)."""
    return niches_svc.ai_prompt(db)


@router.post("/niches/ai-answer")
def niches_ai_answer(body: s.RadarNicheAiIn, db: DB, me: Me):
    return niches_svc.ai_answer(db, body.resposta)


@router.post("/niches/ai-run")
def niches_ai_run(db: DB, me: Me):
    """Com credencial da Anthropic: nomeia os subnichos pendentes agora."""
    return niches_svc.ai_run(db)


@router.post("/searches/{search_id}/niches")
def niches_recompute(search_id: int, db: DB, me: Me):
    """Agrupa de novo os subnichos de uma pesquisa concluída (não gasta cota)."""
    return niches_svc.recompute(db, search_id)


@router.patch("/niches/{niche_id}")
def niche_patch(niche_id: int, body: s.RadarNichePatch, db: DB, me: Me):
    return niches_svc.set_hidden(db, niche_id, body.hidden)


@router.post("/niches/{niche_id}/idea", status_code=201)
def niche_idea(niche_id: int, body: s.RadarNicheIdeaIn, db: DB, me: Me):
    if body.channel_id:
        perm.require_channel(db, me, body.channel_id)
    return niches_svc.to_idea(db, niche_id, body.topic, body.channel_id, me)
