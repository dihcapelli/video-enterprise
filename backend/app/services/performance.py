"""Desempenho dos vídeos publicados (mesma régua do hub-canais e do Radar).

Razão = views do vídeo ÷ mediana das views dos OUTROS vídeos do mesmo formato do canal com 7 dias
ou mais (pede pelo menos 3). Short = até 180 s, pela duração lida do YouTube. Vídeo com menos de
7 dias no ar = "parcial". Faixas: acima da média ≥ 2×, destaque ≥ 5×, possível viral ≥ 10×.

A coleta lê os vídeos com link (published_url / published_url_short), grava uma foto por dia
(video_metrics), recalcula a comparação do canal (channel_performance), lança inscritos e views do
canal na Foto do Dia da plataforma YouTube e avisa o time quando um vídeo passa de 5×.
"""
from __future__ import annotations

import json
import math
from collections import Counter
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import or_
from sqlalchemy.orm import Session

from ..models import ChannelPerformance, ChannelPlatform, ProductionItem, VideoMetric
from ..models import now as utcnow
from ..repositories import (
    ChannelPerformanceRepo,
    ChannelRepo,
    ItemRepo,
    PlatformRepo,
    SettingRepo,
    SnapshotRepo,
    VideoMetricRepo,
)
from . import notifications as notif
from . import youtube as yt_svc
from .errors import DomainError, Invalid, NotFound

TZ = ZoneInfo("America/Sao_Paulo")
SHORT_MAX_S = 180
MATURE_DAYS = 7
MIN_COMPARED = 3
BANDS = {"acima": 2.0, "destaque": 5.0, "viral": 10.0}
HIGHLIGHT = 5.0
AGES = (1, 7, 30)
UPLOADS_READ = 50
SETTING_KEY = "yt_collect"
BAND_TEXT = {
    "sem_dados": "ainda sem base para comparar",
    "normal": "dentro do normal do canal",
    "acima": "acima da média do canal",
    "destaque": "destaque",
    "viral": "possível viral",
}


# ---------------------------------------------------------------- contas puras
def today_br(now: datetime | None = None) -> date:
    """Dia de Brasília. `now` em UTC sem fuso (como o resto do banco)."""
    now = now or utcnow()
    return now.replace(tzinfo=ZoneInfo("UTC")).astimezone(TZ).date()


def median(xs: list[float]) -> float | None:
    if not xs:
        return None
    s = sorted(xs)
    m = len(s) // 2
    return float(s[m]) if len(s) % 2 else (s[m - 1] + s[m]) / 2


def breakout(ratio: float | None) -> int | None:
    """0 a 100 em escala log: 1× = 0, 20× = 100."""
    if ratio is None or not math.isfinite(ratio):
        return None
    if ratio <= 1:
        return 0
    return round(max(0, min(100, math.log2(ratio) / math.log2(20) * 100)))


def band(ratio: float | None) -> str:
    if ratio is None:
        return "sem_dados"
    for name in ("viral", "destaque", "acima"):
        if ratio >= BANDS[name]:
            return name
    return "normal"


def comparison(r: dict | None) -> dict:
    """Texto da comparação, sem inventar número."""
    if not r or r.get("ratio") is None:
        n = f" (tem {r['comparados']})" if r else ""
        return {"band": "sem_dados", "text": "Ainda sem base para comparar: o canal precisa de pelo menos 3 outros "
                f"vídeos do mesmo formato (longo ou Short) com 7 dias ou mais{n}."}
    b = band(r["ratio"])
    x = f"{r['ratio']:.1f}".replace(".", ",")
    return {"band": b, "text": f"{x}× a mediana do canal · {BAND_TEXT[b]}"
            + (" (parcial: menos de 7 dias no ar)" if r.get("parcial") else "")}


def is_short(duration: int | None) -> bool:
    return duration is not None and duration <= SHORT_MAX_S


def ratios(videos: list[dict], now: datetime) -> dict[str, dict]:
    """videos: [{id, views, published_at (datetime UTC), duration_s}] → {id: {ratio, breakout, parcial, base, comparados}}."""
    def mature(v):
        return v["views"] is not None and v["published_at"] is not None and now - v["published_at"] >= timedelta(days=MATURE_DAYS)
    out = {}
    for v in videos:
        comp = [o for o in videos if o["id"] != v["id"] and mature(o) and is_short(o["duration_s"]) == is_short(v["duration_s"])]
        base = median([o["views"] for o in comp]) if len(comp) >= MIN_COMPARED else None
        ratio = round(v["views"] / base, 2) if base and v["views"] is not None else None
        out[v["id"]] = {"ratio": ratio, "breakout": breakout(ratio), "parcial": not mature(v), "base": base,
                        "comparados": len(comp)}
    return out


def channel_medians(videos: list[dict], now: datetime) -> dict:
    mature = [v for v in videos if v["views"] is not None and v["published_at"] is not None
              and now - v["published_at"] >= timedelta(days=MATURE_DAYS)]
    return {"longo": median([v["views"] for v in mature if not is_short(v["duration_s"])]),
            "short": median([v["views"] for v in mature if is_short(v["duration_s"])])}


def views_at_age(photos: list[tuple[date, int | None]], published_at: datetime | None, days: int) -> int | None:
    """Views na idade de N dias: a primeira foto a partir do dia em que o vídeo completou N dias,
    no máximo 2 dias depois (senão a comparação fica injusta)."""
    if not published_at:
        return None
    target = today_br(published_at + timedelta(days=days))
    limit = target + timedelta(days=2)
    for day, views in sorted(photos):
        if target <= day <= limit and views is not None:
            return views
    return None


def median_at_age(others: list[tuple[list, datetime | None]], days: int) -> tuple[float | None, int]:
    vs = [x for x in (views_at_age(p, pub, days) for p, pub in others) if x is not None]
    return (median(vs) if len(vs) >= MIN_COMPARED else None), len(vs)


# ---------------------------------------------------------------- leitura do YouTube
def _num(v) -> int | None:
    try:
        return int(v) if v is not None else None
    except (TypeError, ValueError):
        return None


def _when(iso: str | None) -> datetime | None:
    if not iso:
        return None
    try:
        return datetime.fromisoformat(iso.replace("Z", "+00:00")).astimezone(ZoneInfo("UTC")).replace(tzinfo=None)
    except ValueError:
        return None


def _vm(x: dict) -> dict:
    return {"id": x.get("id"), "views": _num(x.get("statistics", {}).get("viewCount")),
            "likes": _num(x.get("statistics", {}).get("likeCount")),
            "comments": _num(x.get("statistics", {}).get("commentCount")),
            "published_at": _when(x.get("snippet", {}).get("publishedAt")),
            "duration_s": yt_svc.duration_s(x.get("contentDetails", {}).get("duration")),
            "channel": x.get("snippet", {}).get("channelId")}


def tracked(session: Session, channel_id: int | None = None) -> list[tuple[ProductionItem, str]]:
    """(item, id do vídeo) de cada link do YouTube salvo nos itens."""
    rows = ItemRepo(session).list(
        ProductionItem.channel_id == channel_id if channel_id else None,
        or_(ProductionItem.published_url != "", ProductionItem.published_url_short != ""),
        order_by=ProductionItem.id,
    )
    out = []
    for it in rows:
        for url in (it.published_url, it.published_url_short):
            vid = yt_svc.video_id(url)
            if vid and (it, vid) not in out:
                out.append((it, vid))
    return out


def _youtube_platform(session: Session, channel_id: int) -> ChannelPlatform | None:
    rows = PlatformRepo(session).list(ChannelPlatform.channel_id == channel_id, ChannelPlatform.platform == "youtube",
                                      order_by=ChannelPlatform.position)
    return rows[0] if rows else None


def _find_channel(yt, pf: ChannelPlatform | None, found_channels: Counter) -> dict | None:
    """Canal do YouTube do time: pelo @/link da plataforma; sem isso, o que mais aparece nos vídeos."""
    if pf:
        cid = yt_svc.channel_id_of(pf.url) or yt_svc.channel_id_of(pf.handle)
        if cid:
            got = yt.channels([cid])
            if got:
                return got[0]
        handle = yt_svc.handle_of(pf.handle) or yt_svc.handle_of(pf.url)
        if handle:
            got = yt.channels(handle=handle)
            if got:
                return got[0]
    if found_channels:
        got = yt.channels([found_channels.most_common(1)[0][0]])
        return got[0] if got else None
    return None


def collect(session: Session, yt, channel_id: int | None = None, now: datetime | None = None) -> dict:
    """Coleta do dia (de um canal ou de todos). Erro de um canal fica gravado nele e não para os outros,
    exceto cota esgotada, que para tudo."""
    now = now or utcnow()
    day = today_br(now)
    targets = tracked(session, channel_id)
    found = {v["id"]: v for v in (_vm(x) for x in yt.videos([vid for _, vid in targets])) if v["id"]} if targets else {}

    photos = 0
    repo = VideoMetricRepo(session)
    for it, vid in targets:
        v = found.get(vid)
        if not v:
            continue  # ainda não público (ou link errado)
        kind = "short" if is_short(v["duration_s"]) else "longo"
        m = repo.first(VideoMetric.item_id == it.id, VideoMetric.kind == kind, VideoMetric.day == day)
        fields = {"youtube_id": vid, "views": v["views"], "likes": v["likes"], "comments": v["comments"],
                  "published_at": v["published_at"], "duration_s": v["duration_s"], "collected_at": now}
        if m:
            repo.update(m, **fields)
        else:
            repo.create(item_id=it.id, kind=kind, day=day, **fields)
        if v["published_at"] and yt_svc.video_id(it.published_url) == vid:
            it.published_at = today_br(v["published_at"])  # data real em que foi ao ar (link principal)
        photos += 1
    session.commit()

    channel_ids = {it.channel_id for it, _ in targets}
    channel_ids |= {p.channel_id for p in PlatformRepo(session).list(ChannelPlatform.platform == "youtube")
                    if (p.handle or p.url) and (not channel_id or p.channel_id == channel_id)}
    errors, done = [], 0
    for cid in sorted(channel_ids):
        try:
            _collect_channel(session, yt, cid, [(it, vid) for it, vid in targets if it.channel_id == cid], found, now, day)
            done += 1
        except DomainError as e:
            _save_perf(session, cid, error=e.message, updated_at=now)
            errors.append(f"{ChannelRepo(session).get(cid).name}: {e.message}")
            if "Cota" in e.message:
                break
    return {"photos": photos, "channels": done, "units": getattr(yt, "units", 0), "errors": errors}


def _save_perf(session: Session, channel_id: int, **fields) -> ChannelPerformance:
    repo = ChannelPerformanceRepo(session)
    cp = repo.get(channel_id) or repo.create(channel_id=channel_id)
    repo.update(cp, **fields)
    session.commit()
    return cp


def _collect_channel(session: Session, yt, cid: int, mine: list, found: dict, now: datetime, day: date) -> None:
    pf = _youtube_platform(session, cid)
    seen = Counter(found[vid]["channel"] for _, vid in mine if vid in found and found[vid]["channel"])
    ch = _find_channel(yt, pf, seen)
    if not ch:
        if mine:
            raise Invalid("Não achei o canal no YouTube: preencha o @ da plataforma YouTube do time.")
        return
    yt_cid = ch["id"]
    playlist = ch.get("contentDetails", {}).get("relatedPlaylists", {}).get("uploads")
    upload_ids = yt.uploads(playlist, UPLOADS_READ) if playlist else []
    my_ids = [vid for _, vid in mine if vid in found and found[vid]["channel"] == yt_cid]
    missing = [v for v in upload_ids if v not in found]
    videos = {**{v: found[v] for v in my_ids + [u for u in upload_ids if u in found]},
              **{v["id"]: v for v in (_vm(x) for x in (yt.videos(missing) if missing else []))}}
    vm = list(videos.values())
    rs = ratios(vm, now)

    cp_old = ChannelPerformanceRepo(session).get(cid)
    old = json.loads(cp_old.results or "{}") if cp_old else {}
    results = {v: rs[v] for v in my_ids if v in rs}
    stats = ch.get("statistics", {})
    _save_perf(session, cid, youtube_channel_id=yt_cid, youtube_title=(ch.get("snippet", {}).get("title") or "")[:120],
               medians=json.dumps(channel_medians(vm, now)), results=json.dumps(results), videos_read=len(vm),
               subscribers=_num(stats.get("subscriberCount")), total_views=_num(stats.get("viewCount")),
               error="", updated_at=now)
    if pf:
        _daily_snapshot(session, pf, day, _num(stats.get("subscriberCount")), _num(stats.get("viewCount")))
    for it, vid in mine:
        r = results.get(vid)
        before = (old.get(vid) or {}).get("ratio")
        if r and r["ratio"] is not None and r["ratio"] >= HIGHLIGHT and (before is None or before < HIGHLIGHT):
            x = f"{r['ratio']:.1f}".replace(".", ",")
            notif.emit(session, "video_highlight", f'"{it.title}" está com {x}× a mediana do canal',
                       channel_id=cid, body=BAND_TEXT[band(r["ratio"])].capitalize()
                       + (" (parcial: menos de 7 dias no ar)" if r["parcial"] else ""),
                       link=f"#/results/{cid}", ref=f"item:{it.id}:highlight:{vid}")


def _daily_snapshot(session: Session, pf: ChannelPlatform, day: date, subscribers: int | None, views: int | None) -> None:
    """Inscritos e views totais na Foto do Dia da plataforma YouTube. Mantém os outros valores do dia."""
    from ..models import Snapshot
    from . import kpis as kpis_svc

    metrics = {m.key for m in kpis_svc.list_metrics(session)}
    new = {k: v for k, v in (("subscribers", subscribers), ("views", views)) if v is not None and k in metrics}
    if not new:
        return
    key = kpis_svc._scope_key(pf.channel_id, pf.id)
    snap = SnapshotRepo(session).first(Snapshot.date == day, Snapshot.scope_key == key)
    values = {sv.metric.key: sv.value for sv in snap.values} if snap else {}
    try:
        kpis_svc.save_snapshot(session, {"date": day, "channel_id": pf.channel_id, "platform_id": pf.id,
                                         "values": {**values, **new},
                                         "notes": snap.notes if snap else "Automática (YouTube Data API)"},
                               snap.director_id if snap else None)
    except DomainError:
        session.rollback()


def collect_in_background(bind, channel_id: int) -> None:
    """Primeira leitura logo depois de salvar um link (sessão própria; erro fica no canal, nunca sobe)."""
    if not yt_svc.api_key():
        return
    with Session(bind=bind, autoflush=False, expire_on_commit=False) as session:
        try:
            collect(session, yt_svc.client(), channel_id)
        except DomainError as e:
            session.rollback()
            _save_perf(session, channel_id, error=e.message, updated_at=utcnow())


# ---------------------------------------------------------------- coleta diária
def last_run(session: Session) -> dict:
    s = SettingRepo(session).get(SETTING_KEY)
    day, photos, err = ((s.value if s else "") + "||").split("|")[:3]
    return {"day": day or None, "photos": int(photos) if photos.isdigit() else 0, "error": err}


def daily_due(session: Session, now: datetime | None = None) -> bool:
    if not yt_svc.api_key():
        return False
    if last_run(session)["day"] == today_br(now).isoformat():
        return False
    return bool(tracked(session)) or bool(PlatformRepo(session).first(ChannelPlatform.platform == "youtube",
                                                                       or_(ChannelPlatform.handle != "", ChannelPlatform.url != "")))


def run_daily(session: Session, yt=None, now: datetime | None = None) -> dict:
    """Roda a coleta de todos os canais e registra o dia (uma falha não tenta de novo até amanhã)."""
    now = now or utcnow()
    try:
        if yt is None:
            from .radar import (
                call_logger,  # registra a cota gasta no medidor (radar importa este módulo)
            )

            yt = yt_svc.client(on_call=call_logger(session.get_bind(), "resultados"))
        out = collect(session, yt, None, now)
        err = "; ".join(out["errors"])
    except DomainError as e:
        session.rollback()
        out, err = {"photos": 0, "channels": 0, "units": 0, "errors": [e.message]}, e.message
    value = f"{today_br(now).isoformat()}|{out['photos']}|{yt_svc.hide_key(err)}"[:200]
    repo = SettingRepo(session)
    s = repo.get(SETTING_KEY)
    if s:
        s.value = value
    else:
        repo.create(key=SETTING_KEY, value=value)
    session.commit()
    return out


# ---------------------------------------------------------------- página Resultados
def _embalagem(session: Session, item_id: int) -> dict:
    from . import stage_ai

    emb = stage_ai.approved_by_room(session, item_id).get("embalagem") or {}
    titulo = emb.get("titulo_escolhido")
    formula = next((t.get("formula") for t in emb.get("titulos", []) if isinstance(t, dict) and t.get("texto") == titulo), None)
    thumb = emb.get("thumb_escolhida") if isinstance(emb.get("thumb_escolhida"), dict) else {}
    return {"title": titulo if isinstance(titulo, str) else None, "formula": formula,
            "thumb": " · ".join(x for x in (thumb.get("nome"), f'"{thumb["texto_na_thumb"]}"' if thumb.get("texto_na_thumb") else None) if x) or None}


def results(session: Session, channel_id: int) -> dict:
    ch = ChannelRepo(session).get(channel_id)
    if not ch:
        raise NotFound("Canal/perfil não encontrado")
    cp = ChannelPerformanceRepo(session).get(channel_id)
    res = json.loads(cp.results or "{}") if cp else {}
    items = {it.id: it for it, _ in tracked(session, channel_id)}
    photos = VideoMetricRepo(session).list(VideoMetric.item_id.in_(items) if items else VideoMetric.id < 0,
                                           order_by=[VideoMetric.day])
    series: dict[tuple[int, str], list[VideoMetric]] = {}
    for p in photos:
        series.setdefault((p.item_id, p.kind), []).append(p)

    rows = []
    for (item_id, kind), ps in series.items():
        last = ps[-1]
        r = res.get(last.youtube_id)
        others = [([(x.day, x.views) for x in s], s[-1].published_at) for (i, k), s in series.items()
                  if k == kind and i != item_id]
        ages = []
        for d in AGES:
            v = views_at_age([(x.day, x.views) for x in ps], last.published_at, d)
            base, n = median_at_age(others, d)
            ages.append({"days": d, "views": v, "median": base, "compared": n,
                         "ratio": round(v / base, 2) if v is not None and base else None})
        it = items[item_id]
        rows.append({
            "item_id": item_id, "title": it.title, "kind": kind, "youtube_id": last.youtube_id,
            "url": f"https://www.youtube.com/{'shorts/' if kind == 'short' else 'watch?v='}{last.youtube_id}",
            "views": last.views, "likes": last.likes, "comments": last.comments,
            "published_at": last.published_at, "day": last.day,
            "ratio": r.get("ratio") if r else None, "breakout": r.get("breakout") if r else None,
            "comparison": comparison(r), "ages": ages, "packaging": _embalagem(session, item_id),
        })
    with_photo = {i for i, _ in series}
    pending = [{"item_id": it.id, "title": it.title} for it in items.values() if it.id not in with_photo]
    return {
        "channel": {"id": ch.id, "name": ch.name},
        "youtube": {"channel_id": cp.youtube_channel_id, "title": cp.youtube_title, "subscribers": cp.subscribers,
                    "total_views": cp.total_views, "videos_read": cp.videos_read, "updated_at": cp.updated_at,
                    "error": cp.error} if cp else None,
        "medians": json.loads(cp.medians or "{}") if cp else {},
        "rows": rows, "pending": pending,
        "has_key": bool(yt_svc.api_key()), "last_run": last_run(session),
    }


def board_badges(session: Session, channel_id: int) -> dict[int, dict]:
    """Melhor razão de cada item com link (para o selo em "Concluídos recentes")."""
    cp = ChannelPerformanceRepo(session).get(channel_id)
    if not cp:
        return {}
    res = json.loads(cp.results or "{}")
    out: dict[int, dict] = {}
    for it, vid in tracked(session, channel_id):
        r = res.get(vid)
        if r and r.get("ratio") is not None and r["ratio"] > out.get(it.id, {}).get("ratio", -1):
            out[it.id] = {"ratio": r["ratio"], "band": band(r["ratio"]), "parcial": r.get("parcial", False)}
    return out
