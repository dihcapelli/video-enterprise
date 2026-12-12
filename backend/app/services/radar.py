"""Radar de Nichos (fase 1), fundido com os outliers.

Uma pesquisa acha canais no YouTube (em alta + buscas, ou termos/links de vocês), lê os uploads de
cada canal, dá as notas de 0 a 100 e já separa como OUTLIER todo vídeo que fez `min_ratio`× ou mais
a mediana do próprio canal (mesma régua dos Resultados). A Sala de Pesquisa lê esses outliers.

A pesquisa é uma fila de etapas guardada no banco (buscar → ler_canais → uploads → outliers → fim):
roda em segundo plano e, se o Studio fechar no meio, continua de onde parou. O Radar tem teto de cota
próprio (RADAR_DAILY_QUOTA, padrão 10.000: a cota diária inteira do Google) e registra cada chamada, sem a chave.
Notas e textos seguem o hub-canais (docs/radar.md de lá). Nada é estimado: sem dado, a nota fica em branco.
"""
from __future__ import annotations

import json
import logging
import math
import os
import re
import threading
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..models import (
    Outlier,
    RadarCall,
    RadarChannel,
    RadarSearch,
    RadarSnapshot,
    RadarVideo,
)
from ..models import now as utcnow
from ..repositories import (
    ChannelRepo,
    OutlierRepo,
    RadarChannelRepo,
    RadarSearchRepo,
    RadarSnapshotRepo,
    RadarVideoRepo,
)
from . import performance as perf
from . import youtube as yt_svc
from .errors import Conflict, DomainError, Invalid, NotFound

TERMS = json.loads((Path(__file__).with_name("radar_terms.json")).read_text(encoding="utf-8"))
KINDS = ("rapido", "profundo", "personalizado", "atualizar")
DEEP = {"pages": 2, "derived": 4, "max_channels": 60}  # Radar Profundo: 2 páginas por termo + 4 termos da 2ª rodada
RECENT = 20
MIN_RECENT = 8
FRESH_HOURS = 24
MAX_OUTLIERS_PER_SEARCH = 50
MAX_PER_CHANNEL = 3
WEIGHTS = {"crescimento": 25, "desempenho": 20, "recorrencia": 15, "maturidade": 10}
NAMES = {"crescimento": "Crescimento recente", "desempenho": "Desempenho dos vídeos",
         "recorrencia": "Recorrência de sucesso", "maturidade": "Idade e maturidade"}
BANDS = [(90, "Excepcional"), (75, "Muito alta"), (60, "Interessante"), (40, "Moderada"), (0, "Baixa")]
PACIFIC = ZoneInfo("America/Los_Angeles")
_running: set[int] = set()
_lock = threading.Lock()


class QuotaCap(DomainError):
    status = 429


# ---------------------------------------------------------------- cota
def daily_cap() -> int:
    try:
        return max(0, int(os.getenv("RADAR_DAILY_QUOTA") or 10000))
    except ValueError:
        return 10000


def quota_day_start(now: datetime | None = None) -> datetime:
    """Meia-noite do Pacífico (quando a cota do Google zera), em UTC sem fuso."""
    now = (now or utcnow()).replace(tzinfo=ZoneInfo("UTC"))
    local = now.astimezone(PACIFIC)
    start = local.replace(hour=0, minute=0, second=0, microsecond=0)
    return start.astimezone(ZoneInfo("UTC")).replace(tzinfo=None)


def units_today(session: Session, source: str | None = None, now: datetime | None = None) -> int:
    q = select(func.coalesce(func.sum(RadarCall.units), 0)).where(RadarCall.at >= quota_day_start(now))
    if source:
        q = q.where(RadarCall.source == source)
    return int(session.scalar(q) or 0)


def quota(session: Session) -> dict:
    """Cota do dia: total gasto (todas as partes do Studio), por parte, quantas buscas e o teto do Radar."""
    start = quota_day_start()
    by_source = dict(session.execute(select(RadarCall.source, func.coalesce(func.sum(RadarCall.units), 0))
                                     .where(RadarCall.at >= start).group_by(RadarCall.source)).all())
    searches = session.scalar(select(func.count()).select_from(RadarCall)
                              .where(RadarCall.at >= start, RadarCall.endpoint == "search")) or 0
    return {"cap": daily_cap(), "radar_today": int(by_source.get("radar", 0)), "total_today": int(sum(by_source.values())),
            "by_source": {k: int(v) for k, v in by_source.items()}, "searches_today": int(searches),
            "google_daily": 10000, "resets_at": start + timedelta(days=1)}


def call_logger(bind, source: str, search_id: int | None = None):
    """on_call do cliente do YouTube: grava na hora, em sessão própria, cada chamada (endpoint, unidades,
    status, ms), nunca a chave. Assim a cota gasta não some se a pesquisa desfizer a transação."""
    def log(endpoint: str, units: int, status: str, ms: int) -> None:
        with Session(bind=bind) as s:
            s.add(RadarCall(source=source, endpoint=endpoint, units=units, status=status, ms=ms, search_id=search_id))
            s.commit()
    return log


def budget_guard(session: Session):
    def check(cost: int) -> None:
        if units_today(session, "radar") + cost > daily_cap():
            raise QuotaCap(f"Teto de cota do Radar atingido ({daily_cap()} unidades por dia). A pesquisa continua "
                           "depois que a cota zerar (5h de Brasília), ou aumente RADAR_DAILY_QUOTA no .env.")
    return check


# ---------------------------------------------------------------- idioma
def detect_language(text: str) -> str | None:
    """Idioma provável de um texto curto, ou None quando não dá para dizer (como no hub)."""
    if not text:
        return None
    if any("぀" <= ch <= "ヿ" for ch in text):
        return "ja"

    words = [w for w in re.split(r"[^\w]+", text.lower()) if w and not w.isdigit()]
    if len(words) < 3:
        return None
    points = sorted(((lang, sum(1 for w in words if w in set(lst))) for lang, lst in TERMS["marcadores"].items()),
                    key=lambda x: -x[1])
    (best, n1), (_, n2) = points[0], points[1]
    if n1 < 2 or n1 < n2 * 1.5:
        return None
    return best


# ---------------------------------------------------------------- notas (iguais às do hub)
def _clamp(x: float, a: float = 0, b: float = 100) -> float:
    return max(a, min(b, x))


def _age_days(dt: datetime | None, now: datetime) -> float | None:
    return max(0.0, (now - dt).total_seconds() / 86400) if dt else None


def radar_ratios(videos: list[dict], now: datetime) -> dict[str, dict]:
    """Como perf.ratios, mas com o recurso do hub: com menos de 3 do mesmo formato, compara com todos."""
    mature = [v for v in videos if v["views"] is not None and (_age_days(v["published_at"], now) or 0) >= perf.MATURE_DAYS]
    out = {}
    for v in videos:
        others = [o for o in mature if o["id"] != v["id"]]
        comp = [o for o in others if perf.is_short(o["duration_s"]) == perf.is_short(v["duration_s"])]
        if len(comp) < 3:
            comp = others
        base = perf.median([o["views"] for o in comp]) if len(comp) >= 3 else None
        ratio = round(v["views"] / base, 2) if base and v["views"] is not None else None
        out[v["id"]] = {"ratio": ratio, "breakout": perf.breakout(ratio), "parcial": (_age_days(v["published_at"], now) or 0) < perf.MATURE_DAYS,
                        "base": base, "comparados": len(comp)}
    return out


def _fmt(x: float, d: int = 2) -> str:
    return f"{round(x, d):g}".replace(".", ",")


def analyze_channel(videos: list[dict], created_yt: datetime | None, views_total: int | None,
                    snapshots: list[tuple], now: datetime) -> dict:
    """Notas de crescimento, desempenho, recorrência e maturidade, cada uma com a conta ("como")."""
    vids = sorted([v for v in videos if v["published_at"]], key=lambda v: v["published_at"], reverse=True)
    recent = vids[:RECENT]
    rs = radar_ratios(vids, now)
    r_rec = [rs[v["id"]] for v in recent if rs[v["id"]]["ratio"] is not None and not rs[v["id"]]["parcial"]]
    notes: dict[str, dict] = {}

    if len(r_rec) >= MIN_RECENT:
        order = sorted((r["ratio"] for r in r_rec), reverse=True)
        notes["desempenho"] = {"valor": perf.breakout(order[2]), "como": f"3º melhor vídeo entre os {len(r_rec)} recentes com histórico fez {_fmt(order[2])}× a mediana do canal (o 1º fez {_fmt(order[0])}×). Usar o 3º evita que um viral isolado infle a nota."}
        hits = sum(1 for r in r_rec if r["ratio"] >= perf.BANDS["acima"])
        notes["recorrencia"] = {"valor": round(_clamp(hits / 5 * 100)), "como": f"{hits} de {len(r_rec)} vídeos recentes passaram de {_fmt(perf.BANDS['acima'], 0)}× a mediana. 5 ou mais = nota máxima."}
    else:
        msg = f"Precisa de {MIN_RECENT} vídeos recentes com pelo menos 7 dias; há {len(r_rec)}."
        notes["desempenho"] = {"valor": None, "como": msg}
        notes["recorrencia"] = {"valor": None, "como": msg}

    ages = [_age_days(v["published_at"], now) for v in vids]
    posts30 = sum(1 for d in ages if d <= 30)
    span = max(ages) if ages else 0
    rhythm_rec = posts30 / 30 if ages else None
    limit = min(span, 120)
    rhythm_prev = (sum(1 for d in ages if 30 < d <= limit) / (limit - 30)) if span >= 60 else None
    signals = []
    blk_rec = [v["views"] for v in vids if 14 <= _age_days(v["published_at"], now) < 60 and v["views"] is not None]
    blk_prev = [v["views"] for v in vids if 60 <= _age_days(v["published_at"], now) < 180 and v["views"] is not None]
    if len(blk_rec) >= 3 and len(blk_prev) >= 3:
        r = perf.median(blk_rec) / (perf.median(blk_prev) or 1)
        signals.append(("tendência", _clamp(50 + 50 * math.log2(max(r, 1e-6)) / 2),
                        f"vídeos de 2 a 8 semanas fazem {_fmt(r)}× as views dos de 2 a 6 meses"))
    if rhythm_rec is not None and rhythm_prev is not None:
        r = rhythm_rec / rhythm_prev if rhythm_prev > 0 else (4 if rhythm_rec > 0 else 1)
        signals.append(("ritmo", _clamp(50 + 50 * math.log2(max(r, 1e-6)) / 2),
                        f"{posts30} posts nos últimos 30 dias, ritmo {_fmt(r)}× o do período anterior"))
    age = _age_days(created_yt, now)
    if age and views_total is not None and age > 0:
        vpd = views_total / age
        signals.append(("tração", _clamp((math.log10(max(vpd, 1)) - 2) / 3 * 100),
                        f"{round(vpd):,}".replace(",", ".") + " views por dia de vida do canal (100/dia = 0, 100 mil/dia = 100)"))
    snaps = sorted([s for s in snapshots if s[1] is not None])
    if len(snaps) >= 2:
        (d0, s0), (d1, s1) = snaps[0], snaps[-1]
        days = (d1 - d0).days
        if days >= 1 and s0 > 0:
            pct30 = (s1 - s0) / s0 * 100 * (30 / days)
            signals.append(("inscritos", _clamp(50 + pct30 * 5), f"inscritos variaram {_fmt(pct30, 1)}% ao mês entre {d0} e {d1}"))
    notes["crescimento"] = (
        {"valor": round(sum(s[1] for s in signals) / len(signals)),
         "como": f"Média de {len(signals)} sinal(is): " + "; ".join(f"{n} {round(v)} ({t})" for n, v, t in signals) + "."}
        if signals else {"valor": None, "como": "Sem vídeos suficientes para medir tendência ou ritmo, e sem data de criação do canal."})
    notes["maturidade"] = (
        {"valor": None, "como": "Data de criação do canal indisponível."} if age is None else
        {"valor": 100 if age <= 180 else 80 if age <= 365 else 60 if age <= 730 else 40 if age <= 1825 else 20,
         "como": f"Canal com {round(age)} dias. Até 6 meses = 100, 1 ano = 80, 2 anos = 60, 5 anos = 40, mais = 20."})

    views_rec = [v["views"] for v in recent if v["views"] is not None]
    durs = [v["duration_s"] for v in recent if v["duration_s"] is not None]
    share = (sum(1 for d in durs if perf.is_short(d)) / len(durs)) if durs else None
    metrics = {
        "media": round(sum(views_rec) / len(views_rec)) if views_rec else None,
        "mediana": round(perf.median(views_rec)) if views_rec else None,
        "videos_analisados": len(vids), "posts_30d": posts30,
        "idade_dias": round(age) if age is not None else None,
        "formato": None if share is None else "short" if share >= 0.7 else "longo" if share <= 0.3 else "misto",
        "duracao_mediana_s": round(perf.median(durs)) if durs else None,
    }
    return {"ratios": rs, "notes": notes, "metrics": metrics, **final_score(notes)}


def final_score(notes: dict) -> dict:
    """Média ponderada só das notas com valor; o peso das que faltam vai para as outras."""
    used = [k for k in WEIGHTS if notes.get(k, {}).get("valor") is not None]
    missing = [k for k in WEIGHTS if k not in used]
    total = sum(WEIGHTS[k] for k in used)
    if not used:
        return {"score": None, "band": "Sem nota", "incomplete": True, "score_how": "Nenhuma nota disponível."}
    score = round(sum(notes[k]["valor"] * WEIGHTS[k] for k in used) / total)
    how = " + ".join(f"{NAMES[k]} {round(notes[k]['valor'])} × peso {round(WEIGHTS[k] / total * 100)}%" for k in used)
    if missing:
        how += ". Sem dado (peso redistribuído): " + ", ".join(NAMES[k] for k in missing)
    return {"score": score, "band": next(n for m, n in BANDS if score >= m), "incomplete": bool(missing), "score_how": how + "."}


# ---------------------------------------------------------------- pesquisas
def _search_out(s: RadarSearch) -> dict:
    cat = TERMS["categorias"].get(s.category, {})
    return {
        "id": s.id, "kind": s.kind, "country": s.country, "language": s.language, "category": s.category,
        "category_name": cat.get("nome", ""), "terms": json.loads(s.terms or "[]"), "links": json.loads(s.links or "[]"),
        "pages": s.pages, "max_channels": s.max_channels, "min_ratio": s.min_ratio, "min_ratio_short": s.min_ratio_short,
        "ai_check": s.ai_check, "theme": theme_of(s), "channel_id": s.channel_id,
        "niche": s.niche, "status": s.status, "step": s.step, "progress": s.progress, "units_estimated": s.units_estimated,
        "units_spent": s.units_spent, "channels_analyzed": s.channels_analyzed, "outliers_added": s.outliers_added,
        "error": s.error, "created_at": s.created_at, "started_at": s.started_at, "finished_at": s.finished_at,
    }


def meta(session: Session) -> dict:
    return {"countries": TERMS["paises"], "languages": TERMS["idiomas"], "language_of_country": TERMS["idioma_do_pais"],
            "categories": {k: v["nome"] for k, v in TERMS["categorias"].items()}, "quota": quota(session),
            "has_key": bool(yt_svc.api_key()), "kinds": {"rapido": "Rápido", "profundo": "Profundo", "personalizado": "Personalizado",
                                                        "atualizar": "Atualizar favoritos e observados"}}


def _terms_for(category: str, language: str) -> list[str]:
    cat = TERMS["categorias"].get(category)
    if not cat:
        return []
    return cat["termos"].get(language) or cat["termos"].get("en") or []


def estimate(kind: str, category: str = "", language: str = "pt", terms: list | None = None, links: list | None = None,
             pages: int = 1, max_channels: int = 30, saved: int = 0) -> int:
    """Cota aproximada: busca = 100; ler até 50 canais ou vídeos = 1; cada canal ≈ 2 (uploads + vídeos)."""
    if kind == "atualizar":
        return 1 + 2 * saved
    if kind == "rapido":
        searches = len(_terms_for(category, language)[:3])
        return 1 + searches * 101 + 2 + 2 * max_channels  # cada busca: 100 + 1 para ler a categoria dos vídeos
    if kind == "profundo":  # 1ª rodada (termos da categoria, 2 páginas) + 2ª rodada (termos tirados dos títulos)
        searches = len(_terms_for(category, language)[:3]) * DEEP["pages"] + DEEP["derived"]
        return 1 + searches * 101 + 2 + 2 * max_channels
    searches = len(terms or []) * pages
    return searches * (101 if category else 100) + len(links or []) + 2 + 2 * max_channels


def create_search(session: Session, data: dict, me: int | None) -> dict:
    kind = data.get("kind") or "rapido"
    if kind not in KINDS:
        raise Invalid("Tipo de pesquisa inválido")
    country = (data.get("country") or "BR").upper()
    if country not in TERMS["paises"]:
        raise Invalid("País inválido")
    language = data.get("language") or TERMS["idioma_do_pais"].get(country, "pt")
    if language not in TERMS["idiomas"]:
        raise Invalid("Idioma inválido")
    category = data.get("category") or ""
    if category and category not in TERMS["categorias"]:
        raise Invalid("Categoria inválida")
    if kind in ("rapido", "profundo") and not category:
        raise Invalid(f"Escolha a categoria da Pesquisa {'Rápida' if kind == 'rapido' else 'Profunda'}")
    terms = [t.strip() for t in (data.get("terms") or []) if t and t.strip()][:10]
    links = [t.strip() for t in (data.get("links") or []) if t and t.strip()][:50]
    if kind == "personalizado" and not (terms or links):
        raise Invalid("Escreva ao menos um termo de busca ou um link de canal/vídeo")
    pages = DEEP["pages"] if kind == "profundo" else max(1, min(3, int(data.get("pages") or 1)))
    max_channels = max(5, min(100, int(data.get("max_channels") or (DEEP["max_channels"] if kind == "profundo" else 30))))
    min_ratio = float(data.get("min_ratio") or 5)
    min_ratio_short = float(data.get("min_ratio_short") or 10)
    if min_ratio < 1.5 or min_ratio_short < 1.5:
        raise Invalid("O corte de outlier precisa ser de pelo menos 1,5×")
    ai_check = bool(data.get("ai_check", True))
    channel_id = data.get("channel_id") or None
    ch = ChannelRepo(session).get(channel_id) if channel_id else None
    if channel_id and not ch:
        raise Invalid("Canal/time inválido")
    niche = (data.get("niche") or (ch.niche if ch else "") or "").strip()[:60]
    saved = RadarChannelRepo(session).count(or_(RadarChannel.favorite.is_(True), RadarChannel.watch.is_(True)))
    if kind == "atualizar" and not saved:
        raise Invalid("Nenhum canal favorito ou em observação para atualizar")
    est = estimate(kind, category, language, terms, links, pages, max_channels, saved)
    s = RadarSearchRepo(session).create(kind=kind, country=country, language=language, category=category,
                                        terms=json.dumps(terms, ensure_ascii=False), links=json.dumps(links), pages=pages,
                                        max_channels=max_channels, min_ratio=min_ratio, min_ratio_short=min_ratio_short,
                                        ai_check=ai_check, channel_id=channel_id, niche=niche,
                                        units_estimated=est, created_by=me, progress="Na fila")
    session.commit()
    return _search_out(s)


def list_searches(session: Session, limit: int = 30) -> list[dict]:
    from sqlalchemy.orm import defer

    # o estado interno (candidatos, títulos) pode ser grande e a lista não usa: fica de fora da consulta
    stmt = select(RadarSearch).options(defer(RadarSearch.state)).order_by(RadarSearch.id.desc()).limit(limit)
    return [_search_out(s) for s in session.scalars(stmt)]


def get_search(session: Session, search_id: int) -> RadarSearch:
    s = RadarSearchRepo(session).get(search_id)
    if not s:
        raise NotFound("Pesquisa não encontrada")
    return s


def cancel(session: Session, search_id: int) -> dict:
    s = get_search(session, search_id)
    if s.status in ("concluida", "cancelada"):
        raise Conflict("A pesquisa já terminou")
    s.status, s.progress, s.finished_at = "cancelada", "Cancelada", utcnow()
    session.commit()
    return _search_out(s)


def resume(session: Session, search_id: int) -> dict:
    s = get_search(session, search_id)
    if s.status not in ("pausada", "erro"):
        raise Conflict("Só dá para retomar uma pesquisa pausada ou com erro")
    s.status, s.error = "fila", ""
    session.commit()
    return _search_out(s)


# ---------------------------------------------------------------- execução
def _vm(x: dict) -> dict:
    v = perf._vm(x)
    snip = x.get("snippet", {})
    thumbs = snip.get("thumbnails", {})
    v["title"] = (snip.get("title") or "")[:200]
    v["description"] = (snip.get("description") or "")[:300]
    v["thumb"] = next((thumbs[k]["url"] for k in ("high", "medium", "default") if isinstance(thumbs.get(k), dict)), "")
    v["category"] = snip.get("categoryId")
    v["language"] = snip.get("defaultAudioLanguage") or snip.get("defaultLanguage")
    return v


def run_search(bind, search_id: int, yt=None) -> None:
    """Executa (ou retoma) a pesquisa até o fim, pausa por cota ou erro. Uma execução por pesquisa."""
    with _lock:
        if search_id in _running:
            return
        _running.add(search_id)
    try:
        with Session(bind=bind, autoflush=False, expire_on_commit=False) as session:
            s = RadarSearchRepo(session).get(search_id)
            if not s or s.status not in ("fila", "rodando"):
                return
            client = yt or yt_svc.client()
            client.budget = budget_guard(session)
            client.on_call = call_logger(bind, "radar", s.id)
            s.status, s.started_at = "rodando", s.started_at or utcnow()
            session.commit()
            before = client.units
            try:
                while s.status == "rodando" and s.step != "fim":  # "aguarda_ia" também sai do laço
                    STEPS[s.step](session, s, client)
                    s.units_spent += client.units - before
                    before = client.units
                    session.commit()
                    session.refresh(s)  # vê um "cancelar" feito pela tela
                if s.step == "fim" and s.status == "rodando":
                    s.status, s.finished_at = "concluida", utcnow()
                    s.progress = f"Concluída: {s.channels_analyzed} canais analisados, {s.outliers_added} outliers novos"
                    _niches(session, s)
                if s.status == "concluida" and s.kind != "atualizar":
                    session.commit()
                    from . import radar_niches as niches_svc

                    niches_svc.try_ai_quietly(session)
            except (QuotaCap, Invalid) as e:
                session.rollback()
                s = RadarSearchRepo(session).get(search_id)
                quota_hit = isinstance(e, QuotaCap) or "Cota" in e.message
                s.status, s.error = ("pausada" if quota_hit else "erro"), yt_svc.hide_key(e.message)
                s.progress = "Pausada por cota" if quota_hit else "Parou com erro"
            except Exception as e:  # noqa: BLE001 - erro inesperado fica registrado na pesquisa
                session.rollback()
                s = RadarSearchRepo(session).get(search_id)
                s.status, s.error, s.progress = "erro", yt_svc.hide_key(f"{type(e).__name__}: {e}")[:2000], "Parou com erro"
            s.units_spent += client.units - before
            session.commit()
    finally:
        with _lock:
            _running.discard(search_id)


def _state(s: RadarSearch) -> dict:
    return json.loads(s.state or "{}")


def _save(s: RadarSearch, state: dict, step: str | None = None, progress: str | None = None) -> None:
    s.state = json.dumps(state, ensure_ascii=False, default=str)
    if step:
        s.step = step
    if progress:
        s.progress = progress[:200]


def _add_candidate(cands: dict, channel: str | None, title: str, desc: str = "", views=None, category=None,
                   video: str | None = None) -> None:
    if not channel:
        return
    c = cands.setdefault(channel, {"hits": 0, "views": 0, "texts": [], "categories": [], "videos": []})
    c["hits"] += 1
    if video and video not in c.setdefault("videos", []) and len(c["videos"]) < 10:
        c["videos"].append(video)
    c["views"] = max(c["views"], int(views or 0))
    if len(c["texts"]) < 5:
        c["texts"].append(f"{title} {desc}"[:400])
    if category and category not in c["categories"]:
        c["categories"].append(category)


def step_buscar(session: Session, s: RadarSearch, yt) -> None:
    state = _state(s)
    cands: dict = state.get("cands", {})
    done: list = state.get("done", [])  # buscas já feitas (retomada não repete)
    cat = TERMS["categorias"].get(s.category, {})
    if s.kind == "atualizar":
        for c in RadarChannelRepo(session).list(or_(RadarChannel.favorite.is_(True), RadarChannel.watch.is_(True))):
            cands.setdefault(c.youtube_id, {"hits": 1, "views": c.views or 0, "texts": [], "categories": [], "saved": True})
        _save(s, {"cands": cands}, "ler_canais", f"{len(cands)} canais salvos para atualizar")
        return
    jobs: list[tuple] = []
    titles: list = state.get("titles", [])  # títulos achados (base da 2ª rodada do Profundo)
    if s.kind in ("rapido", "profundo"):
        jobs.append(("popular", None, None))
        pages = DEEP["pages"] if s.kind == "profundo" else 1
        jobs += [("search", t, p) for t in _terms_for(s.category, s.language)[:3] for p in range(pages)]
        jobs += [("search", t, 0) for t in state.get("derived", [])]
    else:
        jobs += [("search", t, p) for t in json.loads(s.terms or "[]") for p in range(s.pages)]
        jobs += [("link", link, None) for link in json.loads(s.links or "[]")]
    tokens: dict = state.get("tokens", {})
    for i, (job, arg, page) in enumerate(jobs):
        key = f"{job}:{arg}:{page}"
        if key in done:
            continue
        if job == "popular":
            for x in yt.popular(s.country, cat.get("yt_categoria")):
                v = _vm(x)
                _add_candidate(cands, v["channel"], v["title"], v["description"], v["views"], v["category"], v["id"])
                titles.append(v["title"])
        elif job == "search":
            if page and not tokens.get(arg):
                done.append(key)
                continue  # não há mais páginas para este termo
            r = yt.search(arg, s.country, s.language, None, tokens.get(arg) if page else None)
            tokens[arg] = r.get("nextPageToken")
            for it in r.get("items", []):
                sn = it.get("snippet", {})
                vid_id = it.get("id", {}).get("videoId") if isinstance(it.get("id"), dict) else None
                _add_candidate(cands, sn.get("channelId"), sn.get("title", ""), sn.get("description", ""), video=vid_id)
                titles.append(sn.get("title", ""))
        else:
            vid, cid, handle = yt_svc.video_id(arg), yt_svc.channel_id_of(arg), None
            if not vid and not cid:
                handle = yt_svc.handle_of(arg)
            if vid:
                for x in yt.videos([vid]):
                    v = _vm(x)
                    _add_candidate(cands, v["channel"], v["title"], v["description"], v["views"], v["category"], v["id"])
            elif cid:
                cands.setdefault(cid, {"hits": 5, "views": 0, "texts": [], "categories": [], "saved": True})
            elif handle:
                for c in yt.channels(handle=handle):
                    cands.setdefault(c["id"], {"hits": 5, "views": 0, "texts": [], "categories": [], "saved": True})
        done.append(key)
        titles = titles[-400:]
        _save(s, {**state, "cands": cands, "done": done, "tokens": tokens, "titles": titles}, None,
              f"Buscando: {i + 1} de {len(jobs)} · {len(cands)} canais achados")
        session.commit()
    if s.kind == "profundo" and "derived" not in state:
        # 2ª rodada: os pares de palavras mais repetidos nos títulos, que ainda não foram buscados
        from . import radar_niches as niches_svc

        derived = niches_svc.derived_terms(titles, _terms_for(s.category, s.language), DEEP["derived"])
        _save(s, {**state, "cands": cands, "done": done, "tokens": tokens, "titles": titles, "derived": derived}, None,
              f"2ª rodada: {', '.join(derived) or 'nenhum termo novo'}")
        return  # a fila chama de novo esta etapa, agora com os termos novos
    _save(s, {"cands": cands, "derived": state.get("derived", [])}, "ler_canais", f"{len(cands)} canais achados nas buscas")


def _upsert_channel(session: Session, c: dict, search_id: int) -> RadarChannel:
    repo = RadarChannelRepo(session)
    rc = repo.first(RadarChannel.youtube_id == c["id"]) or repo.create(youtube_id=c["id"])
    sn, st = c.get("snippet", {}), c.get("statistics", {})
    thumbs = sn.get("thumbnails", {})
    rc.title = (sn.get("title") or "")[:200]
    rc.handle = (sn.get("customUrl") or "")[:100]
    rc.country = (sn.get("country") or "")[:2]
    rc.description = (sn.get("description") or "")[:1000]
    rc.thumb_url = next((thumbs[k]["url"] for k in ("high", "medium", "default") if isinstance(thumbs.get(k), dict)), "")[:300]
    rc.created_yt = perf._when(sn.get("publishedAt"))
    rc.subscribers = None if st.get("hiddenSubscriberCount") else perf._num(st.get("subscriberCount"))
    rc.views, rc.video_count = perf._num(st.get("viewCount")), perf._num(st.get("videoCount"))
    rc.uploads_playlist = c.get("contentDetails", {}).get("relatedPlaylists", {}).get("uploads", "") or ""
    rc.last_search_id = search_id
    session.flush()
    day = perf.today_br()
    snap = RadarSnapshotRepo(session).first(RadarSnapshot.channel_id == rc.id, RadarSnapshot.day == day)
    if snap:
        snap.subscribers, snap.views, snap.videos = rc.subscribers, rc.views, rc.video_count
    else:
        RadarSnapshotRepo(session).create(channel_id=rc.id, day=day, subscribers=rc.subscribers, views=rc.views,
                                          videos=rc.video_count)
    return rc


def step_ler_canais(session: Session, s: RadarSearch, yt) -> None:
    """Lê os canais achados, fica só com os do idioma escolhido e escolhe os mais promissores."""
    cands = _state(s).get("cands", {})
    fresh_limit = utcnow() - timedelta(hours=FRESH_HOURS)
    compat = set(TERMS["compativeis"].get(s.category, [])) if s.category else set()
    if compat:
        # A busca não traz a categoria do vídeo: lê os vídeos achados (1 unidade a cada 50).
        need = [v for c in cands.values() if not c.get("saved") and not c.get("categories") for v in c.get("videos", [])]
        cat_of = {x["id"]: x.get("snippet", {}).get("categoryId") for x in (yt.videos(need) if need else [])}
        for c in cands.values():
            c["categories"] = list(dict.fromkeys([*c.get("categories", []), *(cat_of.get(v) for v in c.get("videos", []) if cat_of.get(v))]))
    infos = yt.channels(list(cands)) if cands else []
    ranked, reuse, off_topic = [], [], 0
    for c in infos:
        info = cands.get(c["id"], {})
        if compat and not info.get("saved") and not (set(info.get("categories", [])) & compat):
            off_topic += 1  # nenhum vídeo achado numa categoria do YouTube compatível com o tema
            continue
        sn = c.get("snippet", {})
        lang_decl = (sn.get("defaultLanguage") or "")[:2].lower()
        detected = [detect_language(t) for t in info.get("texts", [])]
        lang_ok = (info.get("saved") or lang_decl == s.language or s.language in detected
                   or (not lang_decl and not any(detected) and s.kind != "rapido"))
        if not lang_ok:
            continue
        existing = RadarChannelRepo(session).first(RadarChannel.youtube_id == c["id"])
        has_cats = json.loads(existing.metrics or "{}").get("video_categories") if existing else False
        if existing and existing.analyzed_at and existing.analyzed_at > fresh_limit and has_cats and s.kind != "atualizar":
            reuse.append(existing.id)  # lido há menos de 24 h: não relê, mas entra nos outliers
            continue
        promise = info.get("hits", 0) * 10 + math.log10(max(info.get("views", 0), 1)) + math.log10(
            max(perf._num(c.get("statistics", {}).get("viewCount")) or 1, 1)) / 10
        ranked.append((promise, c))
    ranked.sort(key=lambda x: -x[0])
    chosen = []
    for _, c in ranked[: s.max_channels]:
        rc = _upsert_channel(session, c, s.id)
        rc.language = s.language
        rc.category = s.category or rc.category
        chosen.append(rc.id)
    _save(s, {"chosen": chosen, "reuse": reuse, "pos": 0, "derived": _state(s).get("derived", [])}, "uploads",
          f"{len(chosen)} canais para analisar ({off_topic} fora do tema, "
          f"{len(infos) - len(ranked) - len(reuse) - off_topic} fora do idioma, {len(reuse)} já lidos hoje)")


def analyze_one(session: Session, rc: RadarChannel, yt, now: datetime | None = None) -> None:
    """Lê os últimos 50 uploads do canal (~2 unidades), grava os vídeos e as notas."""
    now = now or utcnow()
    ids = yt.uploads(rc.uploads_playlist, 50) if rc.uploads_playlist else []
    vids = [_vm(x) for x in (yt.videos(ids) if ids else [])]
    snaps = [(x.day, x.subscribers) for x in RadarSnapshotRepo(session).list(RadarSnapshot.channel_id == rc.id)]
    res = analyze_channel(vids, rc.created_yt, rc.views, snaps, now)
    repo = RadarVideoRepo(session)
    for v in vids:
        r = res["ratios"].get(v["id"], {})
        rv = repo.first(RadarVideo.youtube_id == v["id"]) or repo.create(youtube_id=v["id"], channel_id=rc.id)
        rv.channel_id, rv.title, rv.published_at = rc.id, v["title"], v["published_at"]
        rv.views, rv.likes, rv.comments, rv.duration_s = v["views"], v["likes"], v["comments"], v["duration_s"]
        rv.kind = "short" if perf.is_short(v["duration_s"]) else "longo"
        rv.thumb_url = (v["thumb"] or "")[:300]
        rv.category = (v["category"] or "")[:5]
        rv.ratio, rv.breakout, rv.partial = r.get("ratio"), r.get("breakout"), bool(r.get("parcial"))
        rv.base, rv.compared, rv.updated_at = r.get("base"), r.get("comparados", 0), now
    rc.scores = json.dumps(res["notes"], ensure_ascii=False)
    rc.metrics = json.dumps({**res["metrics"], "band": res["band"], "score_how": res["score_how"], "video_categories": True},
                            ensure_ascii=False)
    rc.score, rc.incomplete, rc.analyzed_at = res["score"], res["incomplete"], now
    session.flush()


def step_uploads(session: Session, s: RadarSearch, yt) -> None:
    state = _state(s)
    chosen, pos = state.get("chosen", []), state.get("pos", 0)
    while pos < len(chosen):
        rc = RadarChannelRepo(session).get(chosen[pos])
        if rc:
            analyze_one(session, rc, yt)
        pos += 1
        s.channels_analyzed = pos
        _save(s, {**state, "pos": pos}, None, f"Analisando canais: {pos} de {len(chosen)}")
        session.commit()
        session.refresh(s)
        if s.status != "rodando":
            return
    _save(s, state, "outliers", "Separando os outliers")


def _outlier_url(v: RadarVideo) -> str:
    return f"https://www.youtube.com/{'shorts/' + v.youtube_id if v.kind == 'short' else 'watch?v=' + v.youtube_id}"


def upsert_outlier(session: Session, v: RadarVideo, rc: RadarChannel, channel_id: int | None, niche: str,
                   me: int | None, note: str = "") -> tuple[Outlier, bool]:
    """Cria o outlier do vídeo (ou atualiza os números, mantendo as notas de vocês)."""
    repo = OutlierRepo(session)
    o = repo.first(Outlier.youtube_id == v.youtube_id, Outlier.channel_id == channel_id
                   if channel_id else Outlier.channel_id.is_(None))
    fields = {"title": v.title, "ref_channel": rc.title[:120], "ref_channel_id": rc.youtube_id, "views": v.views,
              "multiplier": round(v.ratio, 1) if v.ratio is not None else None, "base": v.base, "kind": v.kind,
              "published_at": v.published_at, "thumb_url": v.thumb_url, "updated_at": utcnow()}
    if o:
        repo.update(o, **fields)
        return o, False
    o = repo.create(youtube_id=v.youtube_id, url=_outlier_url(v), channel_id=channel_id, niche=niche, origin="radar",
                    notes=note, created_by=me, **fields)
    return o, True


def theme_of(s: RadarSearch) -> str:
    """O tema da pesquisa, em palavras: a categoria e/ou os termos buscados."""
    cat = TERMS["categorias"].get(s.category, {}).get("nome", "")
    terms = json.loads(s.terms or "[]")
    return " · ".join(x for x in (cat, ", ".join(terms)) if x)


def outlier_candidates(session: Session, s: RadarSearch) -> list[RadarVideo]:
    """Vídeos que passam dos cortes (longo: min_ratio; Short: min_ratio_short), sem parciais, com categoria
    compatível com o tema, no máximo 3 por canal e 50 por pesquisa (maior razão primeiro)."""
    state = _state(s)
    ids = list(dict.fromkeys(state.get("chosen", []) + state.get("reuse", [])))
    rows = RadarVideoRepo(session).list(RadarVideo.channel_id.in_(ids) if ids else RadarVideo.id < 0,
                                        RadarVideo.ratio >= min(s.min_ratio, s.min_ratio_short), RadarVideo.partial.is_(False),
                                        RadarVideo.compared >= 3, order_by=[RadarVideo.ratio.desc()])
    rows = [v for v in rows if v.ratio >= (s.min_ratio_short if v.kind == "short" else s.min_ratio)]
    compat = set(TERMS["compativeis"].get(s.category, [])) if s.category else set()
    if compat:
        rows = [v for v in rows if v.category in compat]  # canal de História também posta Shorts de outros assuntos
    per_channel: dict[int, int] = {}
    out = []
    for v in rows:
        if per_channel.get(v.channel_id, 0) >= MAX_PER_CHANNEL:
            continue  # um canal só não domina a lista
        per_channel[v.channel_id] = per_channel.get(v.channel_id, 0) + 1
        out.append(v)
        if len(out) >= MAX_OUTLIERS_PER_SEARCH:
            break
    return out


def step_outliers(session: Session, s: RadarSearch, yt) -> None:
    cands = outlier_candidates(session, s)
    state = {**_state(s), "candidates": [v.id for v in cands]}
    if s.ai_check and cands and theme_of(s):
        _save(s, state, "tema", f"{len(cands)} candidatos a outlier: checando o tema pela IA")
        return
    _create_outliers(session, s, cands)
    _save(s, state, "fim", f"{s.outliers_added} outliers novos")


def _create_outliers(session: Session, s: RadarSearch, videos: list[RadarVideo]) -> None:
    market = f"{TERMS['paises'].get(s.country, s.country)} · {TERMS['idiomas'].get(s.language, s.language)}"
    cat = TERMS["categorias"].get(s.category, {}).get("nome", "")
    added = 0
    for v in videos:
        rc = RadarChannelRepo(session).get(v.channel_id)
        note = f"Radar ({market}{' · ' + cat if cat else ''}): canal com nota {round(rc.score) if rc.score is not None else '—'}"
        _, new = upsert_outlier(session, v, rc, s.channel_id, s.niche, s.created_by, note)
        added += int(new)
    s.outliers_added = added


# ---------------------------------------------------------------- checagem de tema pela IA
AI_SYSTEM = """Você filtra vídeos do YouTube por tema para o Radar de Nichos de um estúdio de canais.

Tema da pesquisa: {tema}. Idioma do mercado: {idioma}.

Para cada vídeo da lista (id, título, canal, formato), decida se o ASSUNTO do vídeo é do tema. Seja estrito:
vídeos que só ficaram populares mas tratam de outro assunto ficam fora (fofoca, reality show, games, reação,
esporte, política do dia, propaganda, vida pessoal do criador, trecho de série ou novela). Um título curto ou
vago, sem relação clara com o tema, também fica fora. Não invente informação sobre os vídeos.

Entregue SOMENTE pela ferramenta `entregar`: {{"no_tema": ["id", ...], "fora": [{{"id": "...", "motivo": "até 8 palavras"}}]}}.
Todo id da lista aparece em exatamente uma das duas listas."""

AI_MANUAL = """## Modo manual (chat do claude.ai)

Neste chat não existe a ferramenta `entregar`. Responda APENAS com um único bloco de código ```json contendo
{"no_tema": [...], "fora": [{"id": "...", "motivo": "..."}]}. Nada de texto antes ou depois do bloco."""


def _ai_input(session: Session, s: RadarSearch) -> list[dict]:
    rows = [RadarVideoRepo(session).get(i) for i in _state(s).get("candidates", [])]
    names = {c.id: c.title for c in RadarChannelRepo(session).list(RadarChannel.id.in_({v.channel_id for v in rows if v}))} if rows else {}
    return [{"id": v.youtube_id, "titulo": v.title, "canal": names.get(v.channel_id, ""), "formato": v.kind} for v in rows if v]


def ai_prompt(session: Session, search_id: int) -> dict:
    s = get_search(session, search_id)
    if s.step != "tema":
        raise Conflict("Esta pesquisa não está esperando a checagem de tema")
    system = AI_SYSTEM.format(tema=theme_of(s), idioma=TERMS["idiomas"].get(s.language, s.language))
    text = (f"{system}\n\n{AI_MANUAL}\n\n---\n\n# VÍDEOS\n\n```json\n"
            f"{json.dumps(_ai_input(session, s), ensure_ascii=False, indent=2)}\n```")
    return {"text": text, "count": len(_state(s).get("candidates", []))}


def ai_classify(s: RadarSearch, videos: list[dict]) -> dict:
    """Chama o Claude (ferramenta `entregar` obrigatória). Levanta Invalid se não houver credencial."""
    from . import agents as agents_svc
    from .stage_ai import ENTREGAR_TOOL

    cfg = {"model": agents_svc.DEFAULT_MODEL, "api_key_env": "ANTHROPIC_API_KEY", "effort": "low", "max_tokens": 8000}
    resp = agents_svc.claude_call(cfg, {
        "system": AI_SYSTEM.format(tema=theme_of(s), idioma=TERMS["idiomas"].get(s.language, s.language)),
        "messages": [{"role": "user", "content": "# VÍDEOS\n\n```json\n" + json.dumps(videos, ensure_ascii=False, indent=2) + "\n```"}],
        "tools": [ENTREGAR_TOOL], "tool_choice": {"type": "tool", "name": "entregar"},
    })
    block = next((b for b in resp.content if getattr(b, "type", "") == "tool_use"), None)
    if not block or not isinstance(block.input, dict):
        raise Invalid("A IA não entregou a lista de vídeos do tema")
    return block.input


def apply_ai(session: Session, s: RadarSearch, answer: dict | None) -> None:
    """Cria só os outliers que a IA marcou como do tema (answer=None: pula a checagem e cria todos)."""
    cands = [RadarVideoRepo(session).get(i) for i in _state(s).get("candidates", [])]
    cands = [v for v in cands if v]
    if answer is None:
        keep, note = cands, "checagem de tema pulada"
    else:
        ok = {str(x) for x in (answer.get("no_tema") or []) if isinstance(x, (str, int))}
        keep = [v for v in cands if v.youtube_id in ok]
        note = f"IA tirou {len(cands) - len(keep)} fora do tema"
    _create_outliers(session, s, keep)
    st = _state(s)
    st["ai"] = {"kept": [v.youtube_id for v in keep], "removed": (answer or {}).get("fora", [])}
    _save(s, st, "fim", f"{s.outliers_added} outliers novos ({note})")
    if s.status in ("aguarda_ia", "rodando"):
        s.status, s.finished_at = "concluida", utcnow()
        s.progress = f"Concluída: {s.channels_analyzed} canais analisados, {s.outliers_added} outliers novos ({note})"
        _niches(session, s)


def _niches(session: Session, s: RadarSearch) -> None:
    """Fim da pesquisa: agrupa os subnichos (fase 2). Nunca derruba a pesquisa."""
    if s.kind == "atualizar":
        return
    from . import radar_niches as niches_svc

    try:
        with session.begin_nested():
            n = niches_svc.compute_for_search(session, s)
        if n:
            s.progress = f"{s.progress} · {n} subnichos"[:200]
    except Exception:
        logging.getLogger("studio.radar").exception("subnichos: falha ao agrupar a pesquisa %s", s.id)


def step_tema(session: Session, s: RadarSearch, yt) -> None:
    """Com credencial da Anthropic, checa sozinho; sem ela, espera o diretor colar a resposta do claude.ai."""
    videos = _ai_input(session, s)
    try:
        answer = ai_classify(s, videos)
    except Invalid as e:
        if "credencial" in e.message.lower() or "ant auth login" in e.message:
            s.status, s.progress = "aguarda_ia", f"Aguardando a checagem de tema: {len(videos)} candidatos (copie o prompt para o claude.ai)"
            return
        raise
    apply_ai(session, s, answer)


def ai_answer(session: Session, search_id: int, resposta: str | None, skip: bool = False) -> dict:
    from .stage_ai import parse_pasted

    s = get_search(session, search_id)
    if s.step != "tema" or s.status not in ("aguarda_ia", "erro", "pausada"):
        raise Conflict("Esta pesquisa não está esperando a checagem de tema")
    apply_ai(session, s, None if skip else parse_pasted(resposta or ""))
    s.status = "concluida"
    session.commit()
    return _search_out(s)


STEPS = {"buscar": step_buscar, "ler_canais": step_ler_canais, "uploads": step_uploads, "outliers": step_outliers,
         "tema": step_tema}


def pending(session: Session) -> list[int]:
    """Pesquisas para (re)começar: na fila, "rodando" sem execução viva (Studio reiniciado) e
    pausadas por cota quando a cota do Radar já zerou."""
    out = []
    for s in RadarSearchRepo(session).list(RadarSearch.status.in_(("fila", "rodando", "pausada")), order_by=RadarSearch.id):
        if s.id in _running:
            continue
        if s.status == "pausada":
            if "Teto de cota" not in s.error and "Cota" not in s.error:
                continue
            if units_today(session, "radar") + 50 > daily_cap():
                continue
            s.status, s.error = "fila", ""
            session.commit()
        if s.status == "rodando":
            s.status = "fila"
            session.commit()
        out.append(s.id)
    return out


# ---------------------------------------------------------------- canais e vídeos (telas)
def channel_out(rc: RadarChannel, brief: bool = True) -> dict:
    m = json.loads(rc.metrics or "{}")
    out = {"id": rc.id, "youtube_id": rc.youtube_id, "title": rc.title, "handle": rc.handle, "country": rc.country,
           "language": rc.language, "thumb_url": rc.thumb_url, "subscribers": rc.subscribers, "views": rc.views,
           "video_count": rc.video_count, "score": rc.score, "band": m.get("band", "Sem nota"), "incomplete": rc.incomplete,
           "favorite": rc.favorite, "watch": rc.watch, "category": rc.category, "format": m.get("formato"),
           "analyzed_at": rc.analyzed_at, "url": f"https://www.youtube.com/channel/{rc.youtube_id}",
           "created_yt": rc.created_yt}
    if not brief:
        out |= {"description": rc.description, "notes": rc.notes, "scores": json.loads(rc.scores or "{}"), "metrics": m,
                "score_how": m.get("score_how", "")}
    return out


def list_channels(session: Session, f: dict) -> dict:
    conds = [
        RadarChannel.analyzed_at.is_not(None),
        RadarChannel.language == f["language"] if f.get("language") else None,
        RadarChannel.country == f["country"] if f.get("country") else None,
        RadarChannel.category == f["category"] if f.get("category") else None,
        RadarChannel.score >= f["min_score"] if f.get("min_score") else None,
        RadarChannel.subscribers <= f["max_subs"] if f.get("max_subs") else None,
        RadarChannel.favorite.is_(True) if f.get("saved") == "favoritos" else None,
        RadarChannel.watch.is_(True) if f.get("saved") == "observados" else None,
        RadarChannel.title.ilike(f"%{f['q']}%") if f.get("q") else None,
        RadarChannel.last_search_id == f["search_id"] if f.get("search_id") else None,
    ]
    order = {"nota": [RadarChannel.score.is_(None), RadarChannel.score.desc()],
             "inscritos": [RadarChannel.subscribers.is_(None), RadarChannel.subscribers.desc()],
             "recentes": [RadarChannel.analyzed_at.desc()]}.get(f.get("order") or "nota")
    page, size = max(1, int(f.get("page") or 1)), 30
    if f.get("format"):  # o formato fica dentro do JSON de métricas: filtra aqui (raro e com poucos canais)
        rows = RadarChannelRepo(session).list(*conds, order_by=[*order, RadarChannel.id.desc()])
        rows = [r for r in rows if json.loads(r.metrics or "{}").get("formato") == f["format"]]
        total, rows = len(rows), rows[(page - 1) * size: page * size]
    else:  # caminho comum: conta e pagina no banco, sem trazer todos os canais
        where = [c for c in conds if c is not None]
        total = session.scalar(select(func.count()).select_from(RadarChannel).where(*where)) or 0
        rows = list(session.scalars(select(RadarChannel).where(*where).order_by(*order, RadarChannel.id.desc())
                                    .offset((page - 1) * size).limit(size)))
    return {"total": total, "page": page, "pages": max(1, math.ceil(total / size)),
            "items": [channel_out(r) for r in rows]}


def get_channel(session: Session, channel_id: int) -> RadarChannel:
    rc = RadarChannelRepo(session).get(channel_id)
    if not rc:
        raise NotFound("Canal não encontrado no Radar")
    return rc


def video_out(v: RadarVideo, outlier_ids: set[str]) -> dict:
    return {"id": v.id, "youtube_id": v.youtube_id, "title": v.title, "published_at": v.published_at, "views": v.views,
            "likes": v.likes, "comments": v.comments, "duration_s": v.duration_s, "kind": v.kind, "thumb_url": v.thumb_url,
            "ratio": v.ratio, "breakout": v.breakout, "partial": v.partial, "base": v.base, "compared": v.compared,
            "url": _outlier_url(v), "is_outlier": v.youtube_id in outlier_ids, "category": v.category,
            "category_name": TERMS["categorias_yt"].get(v.category, "")}


def channel_detail(session: Session, channel_id: int) -> dict:
    rc = get_channel(session, channel_id)
    vids = RadarVideoRepo(session).list(RadarVideo.channel_id == rc.id, order_by=[RadarVideo.published_at.desc()])
    outl = {o.youtube_id for o in OutlierRepo(session).list(Outlier.youtube_id.in_([v.youtube_id for v in vids]))} if vids else set()
    snaps = RadarSnapshotRepo(session).list(RadarSnapshot.channel_id == rc.id, order_by=RadarSnapshot.day)
    return {**channel_out(rc, brief=False), "videos": [video_out(v, outl) for v in vids],
            "snapshots": [{"day": x.day, "subscribers": x.subscribers, "views": x.views} for x in snaps]}


def update_channel(session: Session, channel_id: int, data: dict) -> dict:
    rc = get_channel(session, channel_id)
    for k in ("favorite", "watch"):
        if k in data and data[k] is not None:
            setattr(rc, k, bool(data[k]))
    if "notes" in data and data["notes"] is not None:
        rc.notes = str(data["notes"])[:4000]
    session.commit()
    return channel_out(rc, brief=False)


def refresh_channel(session: Session, channel_id: int, yt) -> dict:
    rc = get_channel(session, channel_id)
    info = yt.channels([rc.youtube_id])
    if not info:
        raise Invalid("Canal não encontrado no YouTube")
    _upsert_channel(session, info[0], rc.last_search_id)
    analyze_one(session, rc, yt)
    session.commit()
    return channel_detail(session, channel_id)


def video_to_outlier(session: Session, video_id: int, channel_id: int | None, niche: str, me: int | None) -> dict:
    from . import ideas as ideas_svc

    v = RadarVideoRepo(session).get(video_id)
    if not v:
        raise NotFound("Vídeo não encontrado no Radar")
    rc = RadarChannelRepo(session).get(v.channel_id)
    if channel_id and not ChannelRepo(session).get(channel_id):
        raise Invalid("Canal/time inválido")
    o, _ = upsert_outlier(session, v, rc, channel_id, niche or (ChannelRepo(session).get(channel_id).niche if channel_id else ""),
                          me, "Do Radar (marcado à mão)")
    session.commit()
    return ideas_svc.outlier_out(o, ideas_svc._names(session), {c.id: c.name for c in ChannelRepo(session).list()})


def video_to_idea(session: Session, video_id: int, channel_id: int | None, me: int | None) -> dict:
    from . import ideas as ideas_svc

    v = RadarVideoRepo(session).get(video_id)
    if not v:
        raise NotFound("Vídeo não encontrado no Radar")
    rc = RadarChannelRepo(session).get(v.channel_id)
    x = f"{v.ratio:.1f}".replace(".", ",") + "×" if v.ratio is not None else "sem razão"
    return ideas_svc.create_idea(session, {
        "title": f"Inspirado em: {v.title}"[:200], "channel_id": channel_id, "refs": [_outlier_url(v)],
        "format": v.kind, "notes": f"Vídeo de {rc.title} com {perf._num(v.views) or 0} views ({x} a mediana do canal)."}, me)
