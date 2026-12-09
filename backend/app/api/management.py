"""Rotas: tarefas, financeiro, notas, KPIs e Foto do Dia X."""
from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Query

from .. import schemas as s
from ..services import finance as finance_svc
from ..services import kpis as kpis_svc
from ..services import permissions as perm
from ..services import tasks as tasks_svc
from .deps import DB, Me

router = APIRouter()


# ---------- tarefas ----------
@router.get("/tasks", response_model=list[s.TaskOut], tags=["tarefas"])
def list_tasks(db: DB, me: Me, module: str | None = None, director_id: int | None = None,
               status: str | None = None, channel_id: int | None = None):
    return perm.mark_tasks(db, me, tasks_svc.list_tasks(db, module, director_id, status, channel_id))


@router.post("/tasks", response_model=s.TaskOut, status_code=201, tags=["tarefas"])
def create_task(body: s.TaskIn, db: DB, me: Me):
    data = body.model_dump()
    perm.require_channel(db, me, data.get("channel_id") or perm.channel_of_platform(db, data.get("platform_id")))
    data["created_by"] = me
    return perm.mark_tasks(db, me, [tasks_svc.create(db, data)])[0]


@router.patch("/tasks/{task_id}", response_model=s.TaskOut, tags=["tarefas"])
def update_task(task_id: int, body: s.TaskPatch, db: DB, me: Me):
    changes = body.model_dump(include=body.model_fields_set)
    if changes.get("platform_id") and not changes.get("channel_id"):
        changes["channel_id"] = perm.channel_of_platform(db, changes["platform_id"])
    perm.require_task(db, me, task_id, changes)
    return perm.mark_tasks(db, me, [tasks_svc.update(db, task_id, body.model_dump(), body.model_fields_set)])[0]


@router.delete("/tasks/{task_id}", status_code=204, tags=["tarefas"])
def delete_task(task_id: int, db: DB, me: Me):
    perm.require_task(db, me, task_id, manage=True)
    tasks_svc.delete(db, task_id)


@router.post("/tasks/{task_id}/complete", response_model=s.CompleteOut, tags=["tarefas"])
def complete_task(task_id: int, db: DB, me: Me):
    perm.require_task(db, me, task_id)
    out = tasks_svc.complete(db, task_id, me)
    perm.mark_tasks(db, me, [out["task"]])
    return out


@router.post("/tasks/{task_id}/reopen", response_model=s.TaskOut, tags=["tarefas"])
def reopen_task(task_id: int, db: DB, me: Me):
    perm.require_task(db, me, task_id)
    return perm.mark_tasks(db, me, [tasks_svc.reopen(db, task_id)])[0]


# ---------- financeiro ----------
@router.get("/finance/entries", response_model=list[s.FinanceOut], tags=["financeiro"])
def list_entries(db: DB, start: date | None = None, end: date | None = None,
                 channel_id: int | None = None, kind: str | None = None):
    return finance_svc.list_entries(db, start, end, channel_id, kind)


@router.post("/finance/entries", response_model=s.FinanceOut, status_code=201, tags=["financeiro"])
def create_entry(body: s.FinanceIn, db: DB, me: Me):
    data = body.model_dump()
    perm.require_channel(db, me, data.get("channel_id"))
    data["director_id"] = me
    return finance_svc.create(db, data)


@router.put("/finance/entries/{entry_id}", response_model=s.FinanceOut, tags=["financeiro"])
def update_entry(entry_id: int, body: s.FinanceIn, db: DB, me: Me):
    perm.require_finance(db, me, entry_id)
    perm.require_channel(db, me, body.channel_id)
    return finance_svc.update(db, entry_id, body.model_dump())


@router.delete("/finance/entries/{entry_id}", status_code=204, tags=["financeiro"])
def delete_entry(entry_id: int, db: DB, me: Me):
    perm.require_finance(db, me, entry_id)
    finance_svc.delete(db, entry_id)


@router.get("/finance/summary", tags=["financeiro"])
def finance_summary(db: DB, start: date | None = None, end: date | None = None,
                    channel_id: int | None = None):
    return finance_svc.summary(db, start, end, channel_id)


# ---------- notas ----------
@router.get("/notes", response_model=list[s.NoteOut], tags=["notas"])
def list_notes(db: DB, module: str):
    return finance_svc.list_notes(db, module)


@router.post("/notes", response_model=s.NoteOut, status_code=201, tags=["notas"])
def create_note(body: s.NoteIn, db: DB, me: Me):
    return finance_svc.create_note(db, body.model_dump(), me)


@router.delete("/notes/{note_id}", status_code=204, tags=["notas"])
def delete_note(note_id: int, db: DB, me: Me):
    perm.require_note(db, me, note_id)
    finance_svc.delete_note(db, note_id)


# ---------- KPIs ----------
@router.get("/kpis/overview", tags=["kpis"])
def kpi_overview(db: DB):
    return kpis_svc.overview(db)


@router.get("/metrics", response_model=list[s.MetricOut], tags=["kpis"])
def list_metrics(db: DB, active: bool = False):
    return kpis_svc.list_metrics(db, active)


@router.post("/metrics", response_model=s.MetricOut, status_code=201, tags=["kpis"])
def create_metric(body: s.MetricIn, db: DB):
    return kpis_svc.create_metric(db, body.model_dump())


@router.patch("/metrics/{metric_id}", response_model=s.MetricOut, tags=["kpis"])
def update_metric(metric_id: int, body: s.MetricPatch, db: DB):
    return kpis_svc.update_metric(db, metric_id, body.model_dump())


@router.delete("/metrics/{metric_id}", status_code=204, tags=["kpis"])
def delete_metric(metric_id: int, db: DB):
    kpis_svc.delete_metric(db, metric_id)


# ---------- Foto do Dia X ----------
@router.get("/snapshots", response_model=list[s.SnapshotOut], tags=["foto-do-dia"])
def list_snapshots(db: DB, channel_id: int | None = None,
                   scope: str | None = Query(default=None, pattern="^(global|channel)$"),
                   start: date | None = None, end: date | None = None,
                   platform_id: int | None = None, exact: bool = False):
    """exact=true: só o escopo exato (time todo OU plataforma), sem misturar."""
    return kpis_svc.list_snapshots(db, channel_id, scope, start, end, platform_id, exact)


@router.post("/snapshots", response_model=s.SnapshotOut, status_code=201, tags=["foto-do-dia"])
def save_snapshot(body: s.SnapshotIn, db: DB, me: Me):
    """Registra (ou substitui) a Foto do Dia X para a data + escopo informados."""
    perm.require_channel(db, me, body.channel_id or perm.channel_of_platform(db, body.platform_id))
    return kpis_svc.save_snapshot(db, body.model_dump(), me)


@router.get("/snapshots/series", tags=["foto-do-dia"])
def snapshot_series(db: DB, channel_id: int | None = None, metrics: str | None = None,
                    platform_id: int | None = None):
    keys = [k for k in (metrics or "").split(",") if k] or None
    return kpis_svc.series(db, channel_id, keys, platform_id)


@router.get("/snapshots/{snapshot_id}", response_model=s.SnapshotOut, tags=["foto-do-dia"])
def get_snapshot(snapshot_id: int, db: DB):
    return kpis_svc.get_snapshot(db, snapshot_id)


@router.delete("/snapshots/{snapshot_id}", status_code=204, tags=["foto-do-dia"])
def delete_snapshot(snapshot_id: int, db: DB, me: Me):
    perm.require_snapshot(db, me, snapshot_id)
    kpis_svc.delete_snapshot(db, snapshot_id)
