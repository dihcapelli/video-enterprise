"""Vista do escritório (tela inicial): salas dos diretores no topo e os times trabalhando.

Pública (aparece antes do login), então traz só nomes, contagens e estados — nada de
valores financeiros, textos de tarefas ou dados de KPIs.
"""
from __future__ import annotations

from datetime import timedelta

from sqlalchemy.orm import Session

from ..models import Director, Task, XpEvent
from ..models import now as utcnow
from ..repositories import DirectorRepo, TaskRepo, XpRepo
from . import channels as channels_svc
from . import directors as directors_svc
from . import notifications as notifications_svc


def overview(session: Session) -> dict:
    directors = {d.slot: directors_svc.to_out(session, d) for d in DirectorRepo(session).list(order_by=Director.slot)}
    names = {d["id"]: d["name"] for d in directors.values()}
    # uma sala por diretor, mais uma vaga no fim (o botão de contratar um novo diretor)
    rooms = [{"slot": slot, "director": d} for slot, d in directors.items()]
    rooms.append({"slot": directors_svc.next_free_slot(set(directors)), "director": None})
    open_tasks = TaskRepo(session).list(Task.status == "open")
    since = utcnow() - timedelta(hours=24)
    teams = []
    for c in channels_svc.list_channels(session):
        if c["status"] == "archived":
            continue
        teams.append({
            "id": c["id"], "name": c["name"], "status": c["status"], "priority": c["priority"],
            "responsible_id": c["director_id"], "responsible": names.get(c["director_id"]),
            "collaborators": [names[i] for i in c["collaborators"] if i in names],
            "platforms": [p["platform"] for p in c["platforms"]],
            "active_items": c["active_items"], "done_items": c["done_items"],
            "tasks_open": sum(1 for t in open_tasks if t.channel_id == c["id"]),
            "alerts": c["alerts"], "worst_alert": c["worst_alert"],
        })
    recent = XpRepo(session).list(XpEvent.created_at >= since, order_by=XpEvent.created_at.desc())
    done_today = TaskRepo(session).list(Task.status == "done", Task.completed_at >= since)
    return {
        "rooms": [{"slot": n, "director": directors.get(n)} for n in range(1, app_settings.max_directors + 1)],
        # caixas de correio do corredor: só a contagem de não lidos (o conteúdo exige login)
        "mailboxes": {str(d_id): n for d_id, n in notifications_svc.unread_counts(session).items()},
        "teams": teams,
        "stats": {
            "items_active": sum(t["active_items"] for t in teams),
            "tasks_open": len(open_tasks),
            "tasks_done_24h": len(done_today),
            "alerts_critical": sum(1 for t in teams if t["worst_alert"] == "critical"),
            "xp_24h": sum(e.amount for e in recent if e.amount > 0),
        },
        "activity": [{"director": names.get(e.director_id, "?"), "director_id": e.director_id,
                      "text": e.description, "xp": e.amount, "at": e.created_at} for e in recent[:8]],
    }
