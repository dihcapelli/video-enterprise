"""Configurações de negócio editáveis (XP, curva de level, limites de alerta)."""
from __future__ import annotations

from sqlalchemy.orm import Session

from ..repositories import SettingRepo

DEFAULTS: dict[str, object] = {
    "task_xp_default": 20,  # XP de uma tarefa sem valor próprio
    "level_base_xp": 100,  # XP para ir do level 1 ao 2
    "level_growth": 1.25,  # cada level exige 25% a mais que o anterior
    "stall_days": 5,  # item sem movimentação há N dias = "parado"
    "due_soon_days": 2,  # prazo vencendo em até N dias = aviso
    "idle_days": 7,  # calendário: plataforma sem meta e sem publicar há N dias = aviso
    "publish_risk_days": 2,  # calendário: vai ao ar em até N dias e não está na última etapa = em risco
    "currency": "BRL",
}


def _cast(key: str, raw: str):
    default = DEFAULTS[key]
    if isinstance(default, bool):
        return raw in ("1", "true", "True")
    if isinstance(default, int):
        return int(float(raw))
    if isinstance(default, float):
        return float(raw)
    return raw


def get_all(session: Session) -> dict:
    from .request_cache import cached

    def load() -> dict:
        stored = {s.key: s.value for s in SettingRepo(session).list()}
        return {k: _cast(k, stored[k]) if k in stored else v for k, v in DEFAULTS.items()}

    return dict(cached(session, "settings", load))  # cópia: quem chama pode alterar o dict


def update(session: Session, changes: dict) -> dict:
    repo = SettingRepo(session)
    for key, value in changes.items():
        if key not in DEFAULTS or value is None:
            continue
        row = repo.get(key)
        if row:
            row.value = str(value)
        else:
            repo.create(key=key, value=str(value))
    session.commit()
    return get_all(session)
