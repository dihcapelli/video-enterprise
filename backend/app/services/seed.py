"""Dados iniciais: pipeline padrão, métricas da Foto do Dia X e (opcional) demo."""
from __future__ import annotations

from datetime import date, timedelta

from sqlalchemy.orm import Session

from ..models import now as utcnow
from ..repositories import (
    ChannelRepo,
    ItemRepo,
    MetricRepo,
    PipelineRepo,
    PlatformRepo,
    TaskRepo,
)
from . import pipelines as pipelines_svc

DEFAULT_STAGES = [
    {"name": "Ideia / Pauta", "sla_days": 3, "xp_reward": 5},
    {"name": "Roteiro", "sla_days": 3, "xp_reward": 15},
    {"name": "Gravação / Narração", "sla_days": 2, "xp_reward": 15},
    {"name": "Edição", "sla_days": 4, "xp_reward": 25},
    {"name": "Thumbnail & SEO", "sla_days": 2, "xp_reward": 10},
    {"name": "Revisão", "sla_days": 1, "xp_reward": 10},
    {"name": "Publicação", "sla_days": 1, "xp_reward": 20},
]

DEFAULT_METRICS = [
    {"key": "views", "label": "Visualizações", "unit": "", "kind": "number"},
    {"key": "subscribers", "label": "Inscritos / Seguidores", "unit": "", "kind": "number"},
    {"key": "retention", "label": "Retenção média", "unit": "%", "kind": "percent"},
    {"key": "watch_hours", "label": "Horas assistidas", "unit": "h", "kind": "number"},
    {"key": "revenue", "label": "Receita", "unit": "R$", "kind": "currency"},
    {"key": "costs", "label": "Custos", "unit": "R$", "kind": "currency"},
]


def seed_base(session: Session) -> None:
    if not PipelineRepo(session).default():
        pipelines_svc.create(
            session,
            name="Pipeline Padrão",
            description="Fluxo compartilhado entre todos os canais/perfis",
            stages=DEFAULT_STAGES,
            is_default=True,
        )
    if not MetricRepo(session).count():
        for i, m in enumerate(DEFAULT_METRICS):
            MetricRepo(session).create(position=i, **m)
    session.commit()


def seed_demo(session: Session) -> None:
    """Canais e itens de exemplo (só na primeira execução, se SEED_DEMO=1)."""
    if ChannelRepo(session).count():
        return
    p = PipelineRepo(session).default()
    stages = list(p.stages)
    now = utcnow()
    demo = [
        ("Mistérios da História", "youtube", "história", "high", "longform,documentário"),
        ("Finanças em 60s", "tiktok", "finanças", "medium", "shorts,educação"),
        ("Receitas Rápidas", "instagram", "culinária", "low", "reels"),
    ]
    channels = [
        ChannelRepo(session).create(name=n, platform=pl, niche=ni, priority=pr, tags=tg, status="active")
        for n, pl, ni, pr, tg in demo
    ]
    # Cada canal é um time multiplataforma.
    extra = {0: ["tiktok", "instagram"], 1: ["instagram", "youtube"], 2: ["tiktok"]}
    plat_ids: dict[tuple[int, str], int] = {}
    for idx, ch in enumerate(channels):
        for pos, key in enumerate([ch.platform, *extra[idx]]):
            p = PlatformRepo(session).create(channel_id=ch.id, platform=key, position=pos)
            plat_ids[(idx, key)] = p.id
    ItemRepo(session).create(channel_id=channels[0].id, title="O enigma de Voynich", stage_id=stages[3].id,
                             platform_id=plat_ids[(0, "youtube")],
                             priority="high", due_date=date.today() + timedelta(days=1),
                             stage_entered_at=now - timedelta(days=6))
    ItemRepo(session).create(channel_id=channels[0].id, title="Cidades perdidas (corte)", stage_id=stages[1].id,
                             platform_id=plat_ids[(0, "tiktok")],
                             stage_entered_at=now - timedelta(days=1))
    ItemRepo(session).create(channel_id=channels[1].id, title="Reserva de emergência", stage_id=stages[2].id,
                             platform_id=plat_ids[(1, "tiktok")],
                             blocked=True, blocked_reason="Aguardando locução",
                             stage_entered_at=now - timedelta(days=2))
    ItemRepo(session).create(channel_id=channels[1].id, title="Juros compostos", stage_id=stages[0].id,
                             due_date=date.today() - timedelta(days=1), stage_entered_at=now)
    TaskRepo(session).create(title="Fechar custos de edição do mês", module="finance", xp=30,
                             due_date=date.today() + timedelta(days=3))
    TaskRepo(session).create(title="Planejar collab com canal parceiro", module="marketing", priority="high")
    TaskRepo(session).create(title="Registrar Foto do Dia dos canais", module="data", xp=15)
    TaskRepo(session).create(title="Revisar checklist de publicação", module="ops")
    session.commit()
