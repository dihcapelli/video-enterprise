"""Rotas: diretores, sala, configurações, alertas."""
from __future__ import annotations

from fastapi import APIRouter

from .. import schemas as s
from ..services import alerts as alerts_svc
from ..services import auth as auth_svc
from ..services import directors as directors_svc
from ..services import office as office_svc
from ..services import room as room_svc
from ..services import settings as settings_svc
from ..services import xp as xp_svc
from ..services.errors import Forbidden
from .deps import DB, Actor, Me

router = APIRouter()


@router.get("/directors", response_model=list[s.DirectorOut], tags=["diretores"])
def list_directors(db: DB):
    return directors_svc.list_directors(db)


@router.post("/directors", response_model=s.DirectorOut, status_code=201, tags=["diretores"])
def create_director(body: s.DirectorIn, db: DB, actor: Actor):
    """Contrata um diretor. Só o primeiro é criado sem login; os demais exigem um diretor logado."""
    from ..services import notifications as notif_svc

    d = directors_svc.create(db, body.model_dump(), actor)
    notif_svc.emit(db, "director_joined", f"{d['name']} foi contratado(a) para a Sala {d['slot']}", actor=d["id"],
                   body=d.get("title") or "", link="#/office")
    return d


@router.patch("/directors/{director_id}", response_model=s.DirectorOut, tags=["diretores"])
def update_director(director_id: int, body: s.DirectorPatch, db: DB, me: Me):
    if director_id != me:
        raise Forbidden("Cada diretor só edita o próprio perfil e personagem.")
    return directors_svc.update(db, director_id, body.model_dump())


@router.delete("/directors/{director_id}", status_code=204, tags=["diretores"])
def delete_director(director_id: int, db: DB, me: Me):
    if director_id != me:
        raise Forbidden("Só o próprio diretor pode excluir a sua sala.")
    directors_svc.delete(db, director_id)


@router.get("/directors/{director_id}/xp", response_model=list[s.XpEventOut], tags=["diretores"])
def director_xp(director_id: int, db: DB, _me: Me, limit: int = 30):
    return directors_svc.xp_history(db, director_id, limit)


@router.get("/directors/{director_id}/room", tags=["sala"])
def director_room(director_id: int, db: DB, me: Me):
    from ..services import permissions as perm

    r = room_svc.room(db, director_id)
    perm.mark_tasks(db, me, r["my_tasks"])
    perm.mark_items(db, me, r["my_items"])
    perm.mark_channels(db, me, r["my_channels"])
    return r


@router.get("/alerts", tags=["alertas"])
def list_alerts(db: DB, _me: Me, director_id: int | None = None, channel_id: int | None = None):
    return alerts_svc.all_alerts(db, director_id=director_id, channel_id=channel_id)


@router.get("/settings", response_model=s.SettingsOut, tags=["config"])
def get_settings(db: DB):
    return settings_svc.get_all(db)


@router.patch("/settings", response_model=s.SettingsOut, tags=["config"])
def update_settings(body: s.SettingsPatch, db: DB, _me: Me):
    return settings_svc.update(db, body.model_dump(exclude_unset=True))


@router.get("/xp/curve", tags=["config"])
def xp_curve(db: DB, levels: int = 15):
    """Tabela de XP acumulado necessário por level com a configuração atual."""
    cfg = settings_svc.get_all(db)
    base, growth = cfg["level_base_xp"], cfg["level_growth"]
    out, total, cost = [{"level": 1, "xp": 0}], 0.0, float(base)
    for lvl in range(2, max(2, min(levels, 100)) + 1):
        total += cost
        cost *= growth
        out.append({"level": lvl, "xp": int(round(total))})
    return out


@router.get("/office", tags=["escritório"])
def office(db: DB):
    """Vista do escritório (tela inicial): salas dos diretores e times trabalhando. Pública, sem detalhes sensíveis."""
    return office_svc.overview(db)


@router.post("/auth/login", tags=["acesso"])
def login(body: s.LoginIn, db: DB):
    d, token = auth_svc.login(db, body.director_id, body.password)
    return {"token": token, "director": directors_svc.to_out(db, d)}


@router.post("/auth/setup", tags=["acesso"])
def setup_password(body: s.LoginIn, db: DB):
    """Define a senha de uma sala criada antes do login existir (primeiro acesso)."""
    d, token = auth_svc.setup_password(db, body.director_id, body.password)
    return {"token": token, "director": directors_svc.to_out(db, d)}


@router.post("/auth/password", tags=["acesso"])
def change_password(body: s.PasswordChangeIn, db: DB, me: Me):
    return {"token": auth_svc.change_password(db, me, body.current, body.new)}


@router.get("/me", tags=["sala"])
def me(db: DB, actor: Actor):
    """Diretor da sessão (token de login)."""
    if not actor:
        return {"director": None}
    return {"director": directors_svc.to_out(db, directors_svc.get(db, actor)),
            "level": xp_svc.progress_for(db, actor)}
