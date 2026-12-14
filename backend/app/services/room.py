"""Sala do Diretor: hub com progresso, pendências, avisos e atalhos dos módulos."""
from __future__ import annotations

from sqlalchemy.orm import Session

from . import alerts as alerts_svc
from . import channels as channels_svc
from . import directors as directors_svc
from . import production as production_svc
from . import tasks as tasks_svc

MODULES = [
    {"key": "mail", "label": "Correio", "icon": "mail", "route": "#/mail",
     "desc": "Avisos dos seus times, atribuições e gerais"},
    {"key": "production", "label": "Produção", "icon": "film", "route": "#/production",
     "desc": "Pipelines e quadros dos canais/perfis"},
    {"key": "calendar", "label": "Calendário", "icon": "cal", "route": "#/calendar",
     "desc": "Publicações planejadas, no ar e constância"},
    {"key": "channels", "label": "Canais", "icon": "tv", "route": "#/channels",
     "desc": "Canais/perfis, nichos, tags e status"},
    {"key": "pipelines", "label": "Pipelines", "icon": "flow", "route": "#/pipelines",
     "desc": "Pipeline padrão e específicos"},
    {"key": "ideas", "label": "Ideias & Radar", "icon": "lupa", "route": "#/ideas",
     "desc": "Radar, outliers, ideias e insights"},
    {"key": "finance", "label": "Financeiro", "icon": "coin", "route": "#/module/finance",
     "desc": "Receitas, custos e saldo"},
    {"key": "marketing", "label": "Marketing", "icon": "mega", "route": "#/module/marketing",
     "desc": "Campanhas, parcerias e divulgação"},
    {"key": "ai", "label": "TI & IA", "icon": "robot", "route": "#/ai",
     "desc": "Robôs, agentes, scripts e automações"},
    {"key": "data", "label": "Dados / KPIs", "icon": "chart", "route": "#/data",
     "desc": "KPIs e Foto do Dia X"},
    {"key": "ops", "label": "Operações", "icon": "gear", "route": "#/module/ops",
     "desc": "Geral, processos e equipe"},
    {"key": "settings", "label": "Ajustes", "icon": "wrench", "route": "#/settings",
     "desc": "XP, level e limites de alerta"},
]


def room(session: Session, director_id: int) -> dict:
    d = directors_svc.get(session, director_id)
    alerts = alerts_svc.all_alerts(session, director_id=director_id)
    return {
        "director": directors_svc.to_out(session, d),
        "modules": MODULES,
        "alerts": alerts[:30],
        "alert_counts": {lvl: sum(1 for a in alerts if a["level"] == lvl) for lvl in ("critical", "warning", "info")},
        "my_tasks": tasks_svc.list_tasks(session, director_id=director_id, status="open")[:15],
        "my_items": production_svc.list_items(session, director_id=director_id)[:15],
        "my_channels": channels_svc.list_channels(session, member_id=director_id),
        "xp_history": directors_svc.xp_history(session, director_id, 8),
    }
