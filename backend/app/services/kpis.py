"""KPIs, métricas configuráveis e "Foto do Dia X" (snapshots datados manuais)."""
from __future__ import annotations

from datetime import date, timedelta

from sqlalchemy.orm import Session

from ..models import MetricDefinition, Snapshot, SnapshotValue, XpEvent
from ..models import now as utcnow
from ..repositories import (
    ChannelRepo,
    DirectorRepo,
    ItemRepo,
    MetricRepo,
    SnapshotRepo,
    TaskRepo,
    XpRepo,
)
from .errors import Conflict, Invalid, NotFound


# ----- métricas -----
def list_metrics(session: Session, only_active: bool = False) -> list[MetricDefinition]:
    return MetricRepo(session).list(
        MetricDefinition.active.is_(True) if only_active else None,
        order_by=[MetricDefinition.position, MetricDefinition.id],
    )


def create_metric(session: Session, data: dict) -> MetricDefinition:
    repo = MetricRepo(session)
    if repo.first(MetricDefinition.key == data["key"]):
        raise Conflict("Já existe uma métrica com essa chave")
    if data.get("position") is None:
        data["position"] = repo.count()
    m = repo.create(**data)
    session.commit()
    return m


def update_metric(session: Session, metric_id: int, data: dict) -> MetricDefinition:
    m = MetricRepo(session).get(metric_id)
    if not m:
        raise NotFound("Métrica não encontrada")
    MetricRepo(session).update(m, **{k: v for k, v in data.items() if v is not None})
    session.commit()
    return m


def delete_metric(session: Session, metric_id: int) -> None:
    m = MetricRepo(session).get(metric_id)
    if not m:
        raise NotFound("Métrica não encontrada")
    MetricRepo(session).delete(m)
    session.commit()


# ----- snapshots -----
def _scope_key(channel_id: int | None, platform_id: int | None = None) -> str:
    if channel_id and platform_id:
        return f"channel:{channel_id}:platform:{platform_id}"
    return f"channel:{channel_id}" if channel_id else "global"


def _scope_label(session: Session, s: Snapshot, names: dict[int, str]) -> str:
    if not s.channel_id:
        return "Global (operação)"
    base = names.get(s.channel_id, "?")
    if s.platform_id:
        from ..repositories import PlatformRepo
        from . import platforms as platforms_svc

        return f"{base} › {platforms_svc.label(PlatformRepo(session).get(s.platform_id)) or '?'}"
    return f"{base} (time todo)"


def _values(s: Snapshot) -> dict[str, float]:
    return {v.metric.key: v.value for v in s.values}


def _previous(session: Session, s: Snapshot) -> Snapshot | None:
    rows = SnapshotRepo(session).list(
        Snapshot.scope_key == s.scope_key, Snapshot.date < s.date, order_by=Snapshot.date.desc()
    )
    return rows[0] if rows else None


def to_out(session: Session, s: Snapshot, names: dict[int, str] | None = None,
           with_deltas: bool = True) -> dict:
    if names is None:
        names = {c.id: c.name for c in ChannelRepo(session).list()}
    vals = _values(s)
    deltas: dict[str, float] = {}
    if with_deltas:
        prev = _previous(session, s)
        if prev:
            pv = _values(prev)
            deltas = {k: round(v - pv[k], 4) for k, v in vals.items() if k in pv}
    return {
        "id": s.id,
        "date": s.date,
        "channel_id": s.channel_id,
        "platform_id": s.platform_id,
        "scope_label": _scope_label(session, s, names),
        "notes": s.notes,
        "director_id": s.director_id,
        "values": vals,
        "deltas": deltas,
        "created_at": s.created_at,
    }


def save_snapshot(session: Session, data: dict, director_id: int | None) -> dict:
    """Cria ou substitui a Foto do Dia X para (data, escopo)."""
    channel_id = data.get("channel_id")
    platform_id = data.get("platform_id")
    if platform_id:
        from . import platforms as platforms_svc

        p = platforms_svc.get(session, platform_id)
        if channel_id and channel_id != p.channel_id:
            raise Invalid("A plataforma não pertence a este canal/time")
        channel_id = p.channel_id
    if channel_id and not ChannelRepo(session).get(channel_id):
        raise Invalid("Canal/perfil inválido")
    metrics = {m.key: m for m in list_metrics(session)}
    values = {k: v for k, v in (data.get("values") or {}).items() if v is not None}
    unknown = set(values) - set(metrics)
    if unknown:
        raise Invalid(f"Métricas desconhecidas: {', '.join(sorted(unknown))}")
    if not values:
        raise Invalid("Informe ao menos um valor")
    if data["date"] > date.today() + timedelta(days=1):
        raise Invalid("A data da foto não pode estar no futuro")

    repo = SnapshotRepo(session)
    key = _scope_key(channel_id, platform_id)
    snap = repo.first(Snapshot.date == data["date"], Snapshot.scope_key == key)
    if snap:
        snap.values.clear()
        session.flush()
        snap.notes = data.get("notes", "")
        snap.director_id = director_id or snap.director_id
        snap.created_at = utcnow()
    else:
        snap = repo.create(date=data["date"], channel_id=channel_id, platform_id=platform_id, scope_key=key,
                           notes=data.get("notes", ""), director_id=director_id)
    for k, v in values.items():
        snap.values.append(SnapshotValue(metric_id=metrics[k].id, value=float(v)))
    session.commit()
    session.refresh(snap)
    return to_out(session, snap)


def list_snapshots(session: Session, channel_id: int | None = None, scope: str | None = None,
                   start: date | None = None, end: date | None = None,
                   platform_id: int | None = None, exact: bool = False) -> list[dict]:
    """scope: 'global' | 'channel' | None (todos). channel_id filtra um canal."""
    conds = [
        Snapshot.channel_id == channel_id if channel_id else None,
        Snapshot.platform_id == platform_id if platform_id else None,
        Snapshot.scope_key == _scope_key(channel_id, platform_id) if exact and channel_id else None,
        Snapshot.scope_key == "global" if scope == "global" else None,
        Snapshot.channel_id.is_not(None) if scope == "channel" else None,
        Snapshot.date >= start if start else None,
        Snapshot.date <= end if end else None,
    ]
    rows = SnapshotRepo(session).list(*conds, order_by=[Snapshot.date.desc(), Snapshot.id.desc()])
    names = {c.id: c.name for c in ChannelRepo(session).list()}
    # deltas calculados em memória (lista já ordenada por data desc por escopo)
    by_scope: dict[str, list[Snapshot]] = {}
    for r in sorted(rows, key=lambda s: s.date):
        by_scope.setdefault(r.scope_key, []).append(r)
    out = []
    for r in rows:
        o = to_out(session, r, names, with_deltas=False)
        seq = by_scope[r.scope_key]
        i = seq.index(r)
        prev = seq[i - 1] if i > 0 else (_previous(session, r) if not start else None)
        if prev:
            pv = _values(prev)
            o["deltas"] = {k: round(v - pv[k], 4) for k, v in o["values"].items() if k in pv}
        out.append(o)
    return out


def get_snapshot(session: Session, snapshot_id: int) -> dict:
    s = SnapshotRepo(session).get(snapshot_id)
    if not s:
        raise NotFound("Foto não encontrada")
    return to_out(session, s)


def delete_snapshot(session: Session, snapshot_id: int) -> None:
    s = SnapshotRepo(session).get(snapshot_id)
    if not s:
        raise NotFound("Foto não encontrada")
    SnapshotRepo(session).delete(s)
    session.commit()


def series(session: Session, channel_id: int | None, metric_keys: list[str] | None = None,
           platform_id: int | None = None) -> dict:
    """Evolução temporal de um escopo: lista de pontos {date, metric: value}."""
    key = _scope_key(channel_id, platform_id)
    rows = SnapshotRepo(session).list(Snapshot.scope_key == key, order_by=Snapshot.date)
    metrics = list_metrics(session)
    keys = metric_keys or [m.key for m in metrics]
    points = []
    for r in rows:
        vals = _values(r)
        points.append({"date": r.date.isoformat(), **{k: vals[k] for k in keys if k in vals}})
    return {"scope": key, "metrics": [m for m in metrics if m.key in keys], "points": points}


# ----- visão geral de KPIs -----
def overview(session: Session) -> dict:
    today = date.today()
    since = utcnow() - timedelta(days=30)
    items = ItemRepo(session).list()
    tasks = TaskRepo(session).list()
    channels = ChannelRepo(session).list()
    xp_30 = XpRepo(session).list(XpEvent.created_at >= since)
    directors = DirectorRepo(session).list()

    done_30 = [i for i in items if i.status == "done" and i.completed_at and i.completed_at >= since]
    tasks_done_30 = [t for t in tasks if t.status == "done" and t.completed_at and t.completed_at >= since]

    # throughput semanal (últimas 8 semanas) de itens publicados/concluídos
    weeks = []
    start_week = today - timedelta(days=today.weekday())
    for w in range(7, -1, -1):
        ws = start_week - timedelta(weeks=w)
        we = ws + timedelta(days=7)
        weeks.append({
            "week": ws.isoformat(),
            "items": sum(1 for i in items if i.completed_at and ws <= i.completed_at.date() < we),
            "tasks": sum(1 for t in tasks if t.completed_at and ws <= t.completed_at.date() < we),
        })

    latest: dict[str, dict] = {}
    names = {c.id: c.name for c in channels}
    for s in SnapshotRepo(session).list(order_by=Snapshot.date.desc()):
        if s.scope_key not in latest:
            latest[s.scope_key] = to_out(session, s, names)

    return {
        "production": {
            "channels_active": sum(1 for c in channels if c.status == "active"),
            "channels_total": len(channels),
            "items_active": sum(1 for i in items if i.status == "active"),
            "items_blocked": sum(1 for i in items if i.status == "active" and i.blocked),
            "items_done_30d": len(done_30),
            "tasks_open": sum(1 for t in tasks if t.status == "open"),
            "tasks_done_30d": len(tasks_done_30),
        },
        "xp_30d": {d.name: sum(e.amount for e in xp_30 if e.director_id == d.id) for d in directors},
        "throughput": weeks,
        "latest_snapshots": list(latest.values()),
    }
