"""Plataformas de um time/canal: cada canal é um departamento operando em várias redes."""
from __future__ import annotations

from sqlalchemy.orm import Session

from ..models import ChannelPlatform, ProductionItem, Snapshot, Task
from ..repositories import ChannelRepo, ItemRepo, PlatformRepo, SnapshotRepo, TaskRepo
from .errors import Invalid, NotFound

PLATFORM_LABELS = {
    "youtube": "YouTube", "tiktok": "TikTok", "instagram": "Instagram", "kwai": "Kwai",
    "facebook": "Facebook", "x": "X / Twitter", "threads": "Threads", "linkedin": "LinkedIn",
    "pinterest": "Pinterest", "twitch": "Twitch", "podcast": "Podcast", "site": "Site / Blog",
    "newsletter": "Newsletter", "outro": "Outro",
}


def label(p: ChannelPlatform | None) -> str:
    if not p:
        return ""
    base = PLATFORM_LABELS.get(p.platform, p.platform)
    return f"{base} {p.handle}".strip() if p.handle else base


def to_out(p: ChannelPlatform) -> dict:
    return {
        "id": p.id, "channel_id": p.channel_id, "platform": p.platform, "label": label(p),
        "handle": p.handle, "url": p.url, "status": p.status, "notes": p.notes, "position": p.position,
        "posts_per_week": p.posts_per_week,
    }


def list_for(session: Session, channel_id: int) -> list[ChannelPlatform]:
    return PlatformRepo(session).list(
        ChannelPlatform.channel_id == channel_id, order_by=[ChannelPlatform.position, ChannelPlatform.id]
    )


def get(session: Session, platform_id: int) -> ChannelPlatform:
    p = PlatformRepo(session).get(platform_id)
    if not p:
        raise NotFound("Plataforma não encontrada")
    return p


def check_belongs(session: Session, platform_id: int | None, channel_id: int | None) -> None:
    """Valida que a plataforma pertence ao time informado."""
    if platform_id is None:
        return
    p = get(session, platform_id)
    if channel_id is not None and p.channel_id != channel_id:
        raise Invalid("A plataforma não pertence a este canal/time")


def create(session: Session, channel_id: int, data: dict, commit: bool = True) -> ChannelPlatform:
    if not ChannelRepo(session).get(channel_id):
        raise NotFound("Canal/time não encontrado")
    if not data.get("platform"):
        raise Invalid("Informe a plataforma")
    pos = PlatformRepo(session).count(ChannelPlatform.channel_id == channel_id)
    p = PlatformRepo(session).create(channel_id=channel_id, position=pos, **data)
    _sync_primary(session, channel_id)
    if commit:
        session.commit()
    return p


def update(session: Session, platform_id: int, data: dict) -> ChannelPlatform:
    p = get(session, platform_id)
    ppw = data.pop("posts_per_week", None)
    PlatformRepo(session).update(p, **{k: v for k, v in data.items() if v is not None})
    if ppw is not None:  # 0 = tirar a meta de constância
        p.posts_per_week = ppw or None
    _sync_primary(session, p.channel_id)
    session.commit()
    return p


def delete(session: Session, platform_id: int) -> None:
    p = get(session, platform_id)
    channel_id = p.channel_id
    # Itens/tarefas da plataforma passam para "geral" do time; fotos da plataforma são removidas.
    for it in ItemRepo(session).list(ProductionItem.platform_id == p.id):
        it.platform_id = None
    for t in TaskRepo(session).list(Task.platform_id == p.id):
        t.platform_id = None
    for s in SnapshotRepo(session).list(Snapshot.platform_id == p.id):
        session.delete(s)
    session.flush()
    PlatformRepo(session).delete(p)
    _sync_primary(session, channel_id)
    session.commit()


def _sync_primary(session: Session, channel_id: int) -> None:
    """Mantém Channel.platform (campo legado) igual à primeira plataforma do time."""
    ch = ChannelRepo(session).get(channel_id)
    first = list_for(session, channel_id)
    if ch and first:
        ch.platform = first[0].platform
    session.flush()


def ensure_platforms(session: Session) -> None:
    """Migração: canais antigos (uma plataforma só) ganham sua plataforma como registro."""
    for ch in ChannelRepo(session).list():
        if not PlatformRepo(session).count(ChannelPlatform.channel_id == ch.id):
            PlatformRepo(session).create(channel_id=ch.id, platform=ch.platform or "youtube", position=0)
    session.commit()
