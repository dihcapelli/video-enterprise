"""Calendário editorial: o que foi publicado, o que está planejado e a constância por plataforma.

- Publicado: `published_at` do item ou, se ele foi concluído sem essa data, o dia em que foi concluído.
- Planejado: `planned_publish_date` de um item ainda ativo. O risco considera os dias que faltam e a
  etapa em que ele está (planejado para daqui a 2 dias e ainda longe da última etapa = em risco).
- Constância: plataformas com meta (`posts_per_week`) mostram, semana a semana, publicados contra a meta.
- Avisos diários: "Canal sem publicar" e "Publicação em risco" (uma vez por situação, sem repetir).
"""
from __future__ import annotations

import math
from datetime import date, datetime, timedelta

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from ..models import (
    Channel,
    ChannelPlatform,
    Director,
    Notification,
    PipelineStage,
    ProductionItem,
)
from ..repositories import SettingRepo
from . import notifications as notif_svc
from . import platforms as platforms_svc
from . import settings as settings_svc
from .errors import Invalid

MAX_DAYS = 62  # um mês com folga (a visão de mês mostra semanas inteiras)
CHECK_KEY = "calendar_last_check"


def _today() -> date:
    from .performance import today_br

    return today_br()


def pub_date(it: ProductionItem) -> date | None:
    if it.published_at:
        return it.published_at
    if it.status == "done" and it.completed_at:
        return it.completed_at.date()
    return None


def _stage_maps(session: Session) -> tuple[dict[int, PipelineStage], dict[int, int]]:
    """Etapas por id e, por pipeline, a posição da última etapa."""
    stages = list(session.scalars(select(PipelineStage)))
    last: dict[int, int] = {}
    for st in stages:
        last[st.pipeline_id] = max(last.get(st.pipeline_id, st.position), st.position)
    return {st.id: st for st in stages}, last


def risk_of(it: ProductionItem, stage: PipelineStage | None, last_pos: dict[int, int], today: date,
            risk_days: int) -> str:
    """ok | risk | late para um item planejado e ainda não publicado."""
    if not it.planned_publish_date:
        return "ok"
    left = (it.planned_publish_date - today).days
    if left < 0:
        return "late"
    if left <= risk_days and (it.blocked or not stage or stage.position < last_pos.get(stage.pipeline_id, stage.position)):
        return "risk"
    return "ok"


def view(session: Session, start: date, end: date, channel_id: int | None = None, platform_id: int | None = None,
         director_id: int | None = None) -> dict:
    if end < start:
        raise Invalid("A data final vem antes da inicial.")
    if (end - start).days > MAX_DAYS:
        raise Invalid(f"Peça no máximo {MAX_DAYS} dias por vez.")
    cfg = settings_svc.get_all(session)
    today = _today()
    conds = []
    if channel_id:
        conds.append(ProductionItem.channel_id == channel_id)
    if platform_id:
        conds.append(ProductionItem.platform_id == platform_id)
    if director_id:
        conds.append(ProductionItem.director_id == director_id)
    in_range = or_(
        and_(ProductionItem.published_at >= start, ProductionItem.published_at <= end),
        and_(ProductionItem.published_at.is_(None), ProductionItem.completed_at >= datetime.combine(start, datetime.min.time()),
             ProductionItem.completed_at < datetime.combine(end + timedelta(days=1), datetime.min.time())),
        and_(ProductionItem.planned_publish_date >= start, ProductionItem.planned_publish_date <= end),
        and_(ProductionItem.due_date >= start, ProductionItem.due_date <= end),
    )
    items = list(session.scalars(select(ProductionItem).where(in_range, *conds)))
    stages, last_pos = _stage_maps(session)
    chans = {c.id: c for c in session.scalars(select(Channel))}
    plats = {p.id: p for p in session.scalars(select(ChannelPlatform))}
    names = dict(session.execute(select(Director.id, Director.name)).all())

    events = []
    for it in items:
        st = stages.get(it.stage_id) if it.stage_id else None
        pf = plats.get(it.platform_id) if it.platform_id else None
        base = {"item_id": it.id, "title": it.title, "channel_id": it.channel_id,
                "channel": chans[it.channel_id].name if it.channel_id in chans else "",
                "platform_id": it.platform_id, "platform": platforms_svc.label(pf) if pf else "Geral",
                "director": names.get(it.director_id, ""), "stage": st.name if st else "", "format": it.format or "",
                "status": it.status}
        pd = pub_date(it)
        if pd and start <= pd <= end:
            events.append({**base, "date": pd, "kind": "published", "risk": None})
        if it.planned_publish_date and not pd and it.status == "active" and start <= it.planned_publish_date <= end:
            events.append({**base, "date": it.planned_publish_date, "kind": "planned",
                           "risk": risk_of(it, st, last_pos, today, cfg["publish_risk_days"])})
        if it.due_date and it.status == "active" and start <= it.due_date <= end:
            events.append({**base, "date": it.due_date, "kind": "due", "risk": "late" if it.due_date < today else None})
    events.sort(key=lambda e: (e["date"], {"published": 0, "planned": 1, "due": 2}[e["kind"]], e["title"].lower()))
    return {"start": start, "end": end, "today": today, "events": events,
            "constancy": constancy(session, start, end, channel_id, platform_id, chans, plats)}


def _week_start(d: date) -> date:
    return d - timedelta(days=d.weekday())  # semana começa na segunda


def constancy(session: Session, start: date, end: date, channel_id: int | None = None, platform_id: int | None = None,
              chans: dict | None = None, plats: dict | None = None) -> list[dict]:
    """Por plataforma com meta: semanas do período com publicados, planejados e a meta."""
    chans = chans if chans is not None else {c.id: c for c in session.scalars(select(Channel))}
    plats = plats if plats is not None else {p.id: p for p in session.scalars(select(ChannelPlatform))}
    targets = [p for p in plats.values() if p.posts_per_week and p.status == "active"
               and (not channel_id or p.channel_id == channel_id) and (not platform_id or p.id == platform_id)
               and p.channel_id in chans]
    if not targets:
        return []
    w0, w1 = _week_start(start), _week_start(end)
    weeks = []
    w = w0
    while w <= w1:
        weeks.append(w)
        w += timedelta(days=7)
    lo, hi = w0, w1 + timedelta(days=6)
    rows = list(session.scalars(select(ProductionItem).where(
        ProductionItem.platform_id.in_([p.id for p in targets]),
        or_(and_(ProductionItem.published_at >= lo, ProductionItem.published_at <= hi),
            and_(ProductionItem.published_at.is_(None), ProductionItem.status == "done"),
            and_(ProductionItem.planned_publish_date >= lo, ProductionItem.planned_publish_date <= hi)))))
    today = _today()
    out = []
    for p in sorted(targets, key=lambda x: (chans[x.channel_id].name.lower(), x.position)):
        per = {wk: {"week": wk, "published": 0, "planned": 0} for wk in weeks}
        for it in rows:
            if it.platform_id != p.id:
                continue
            pd = pub_date(it)
            if pd and lo <= pd <= hi:
                per[_week_start(pd)]["published"] += 1
            elif it.status == "active" and it.planned_publish_date and lo <= it.planned_publish_date <= hi:
                per[_week_start(it.planned_publish_date)]["planned"] += 1
        wk_list = []
        for wk in weeks:
            r = per[wk]
            past = wk + timedelta(days=6) < today
            short = r["published"] < p.posts_per_week if past else r["published"] + r["planned"] < p.posts_per_week
            wk_list.append({**r, "gap": short, "past": past})
        out.append({"platform_id": p.id, "channel_id": p.channel_id, "channel": chans[p.channel_id].name,
                    "platform": platforms_svc.label(p), "target": p.posts_per_week, "weeks": wk_list})
    return out


# ---------------------------------------------------------------- avisos diários
def idle_limit(p: ChannelPlatform, default_days: int) -> int:
    """Dias sem publicar que disparam o aviso: pela meta (um dia de folga) ou o padrão dos Ajustes."""
    if p.posts_per_week:
        return math.ceil(7 / p.posts_per_week) + 1
    return default_days


def _already(session: Session, type_: str, ref: str, since: datetime | None = None) -> bool:
    q = select(Notification.id).where(Notification.type == type_, Notification.ref == ref)
    if since is not None:
        q = q.where(Notification.created_at >= since)
    return session.scalar(q.limit(1)) is not None


def daily_due(session: Session) -> bool:
    s = SettingRepo(session).get(CHECK_KEY)
    return not s or s.value != _today().isoformat()


def run_daily(session: Session, today: date | None = None) -> dict:
    """Confere constância e publicações em risco. Cada situação avisa uma vez (ou de novo após 7 dias)."""
    today = today or _today()
    cfg = settings_svc.get_all(session)
    sent = {"idle": 0, "risk": 0}
    chans = {c.id: c for c in session.scalars(select(Channel).where(Channel.status == "active"))}
    plats = [p for p in session.scalars(select(ChannelPlatform).where(ChannelPlatform.status == "active"))
             if p.channel_id in chans]
    for p in plats:
        last = None
        for it in session.scalars(select(ProductionItem).where(ProductionItem.platform_id == p.id,
                                                               or_(ProductionItem.published_at.is_not(None),
                                                                   ProductionItem.status == "done"))):
            d = pub_date(it)
            if d and (last is None or d > last):
                last = d
        if last is None and not p.posts_per_week:
            continue  # nunca publicou e não tem meta: provavelmente só cadastrada (não enche o Correio)
        since = last or p.created_at.date()
        idle = (today - since).days
        if idle < idle_limit(p, cfg["idle_days"]):
            continue
        ref = f"idle:{p.id}:{since.isoformat()}"
        if _already(session, "channel_idle", ref, datetime.combine(today - timedelta(days=6), datetime.min.time())):
            continue
        what = f"última publicação em {since.strftime('%d/%m/%Y')}" if last else "nenhuma publicação registrada ainda"
        title = f"{chans[p.channel_id].name} · {platforms_svc.label(p)} está há {idle} dias sem publicar"
        if notif_svc.emit(session, "channel_idle", title, channel_id=p.channel_id, body=what.capitalize(),
                          link="#/calendar", ref=ref):
            sent["idle"] += 1

    stages, last_pos = _stage_maps(session)
    horizon = today + timedelta(days=cfg["publish_risk_days"])
    for it in session.scalars(select(ProductionItem).where(
            ProductionItem.status == "active", ProductionItem.planned_publish_date.is_not(None),
            ProductionItem.planned_publish_date >= today, ProductionItem.planned_publish_date <= horizon)):
        if it.channel_id not in chans:
            continue
        st = stages.get(it.stage_id) if it.stage_id else None
        if risk_of(it, st, last_pos, today, cfg["publish_risk_days"]) != "risk":
            continue
        ref = f"risk:{it.id}:{it.planned_publish_date.isoformat()}"
        if _already(session, "publish_risk", ref):
            continue
        quando = "hoje" if it.planned_publish_date == today else f"em {it.planned_publish_date.strftime('%d/%m')}"
        where = "bloqueado" if it.blocked else f"ainda em {st.name}" if st else "sem etapa"
        if notif_svc.emit(session, "publish_risk", f'"{it.title}" vai ao ar {quando} e está {where}',
                          channel_id=it.channel_id, to=it.director_id, body=chans[it.channel_id].name,
                          link="#/calendar", ref=ref):
            sent["risk"] += 1

    row = SettingRepo(session).get(CHECK_KEY)
    if row:
        row.value = today.isoformat()
    else:
        SettingRepo(session).create(key=CHECK_KEY, value=today.isoformat())
    session.commit()
    return sent
