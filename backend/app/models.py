"""Modelo de dados (ORM). Portável para PostgreSQL sem alterações."""
from __future__ import annotations

from datetime import UTC, date, datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base


def now() -> datetime:
    """UTC sem tzinfo (compatível com SQLite e PostgreSQL 'timestamp')."""
    return datetime.now(UTC).replace(tzinfo=None, microsecond=0)


class Director(Base):
    __tablename__ = "directors"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(60))
    title: Mapped[str] = mapped_column(String(80), default="Diretor")
    color: Mapped[str] = mapped_column(String(9), default="#3b82f6")  # cor do personagem
    sprite: Mapped[str] = mapped_column(String(20), default="classic")
    slot: Mapped[int] = mapped_column(Integer, unique=True)  # 1..3 = sala
    appearance: Mapped[str] = mapped_column(Text, default="{}")  # JSON do personagem (cabelo, roupa...)
    password_hash: Mapped[str | None] = mapped_column(String(255), nullable=True)  # pbkdf2 (nunca a senha)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class XpEvent(Base):
    """Livro-razão de XP: o total e o level de cada diretor derivam daqui."""

    __tablename__ = "xp_events"

    id: Mapped[int] = mapped_column(primary_key=True)
    director_id: Mapped[int] = mapped_column(ForeignKey("directors.id", ondelete="CASCADE"), index=True)
    amount: Mapped[int] = mapped_column(Integer)
    source: Mapped[str] = mapped_column(String(20))  # task | stage | reversal
    ref: Mapped[str] = mapped_column(String(60), default="", index=True)  # ex.: "task:12", "item:3:stage:7"
    description: Mapped[str] = mapped_column(String(200), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now, index=True)


class Pipeline(Base):
    __tablename__ = "pipelines"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(80))
    description: Mapped[str] = mapped_column(Text, default="")
    is_default: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)

    stages: Mapped[list[PipelineStage]] = relationship(
        back_populates="pipeline",
        order_by="PipelineStage.position",
        cascade="all, delete-orphan",
    )


class PipelineStage(Base):
    __tablename__ = "pipeline_stages"

    id: Mapped[int] = mapped_column(primary_key=True)
    pipeline_id: Mapped[int] = mapped_column(ForeignKey("pipelines.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(60))
    position: Mapped[int] = mapped_column(Integer, default=0)
    sla_days: Mapped[int] = mapped_column(Integer, default=3)  # tempo máximo saudável na etapa
    xp_reward: Mapped[int] = mapped_column(Integer, default=10)  # XP ao concluir a etapa
    # Agente (sala da esteira com IA) que trabalha nesta etapa. None = etapa manual.
    agent_id: Mapped[int | None] = mapped_column(ForeignKey("agents.id", ondelete="SET NULL"), nullable=True)

    pipeline: Mapped[Pipeline] = relationship(back_populates="stages")


class Channel(Base):
    """Canal ou perfil próprio (YouTube, TikTok, Instagram...)."""

    __tablename__ = "channels"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(80))
    platform: Mapped[str] = mapped_column(String(30), default="youtube")
    niche: Mapped[str] = mapped_column(String(60), default="")
    status: Mapped[str] = mapped_column(String(20), default="active")  # active|paused|planning|archived
    priority: Mapped[str] = mapped_column(String(10), default="medium")  # low|medium|high|critical
    tags: Mapped[str] = mapped_column(String(300), default="")  # separadas por vírgula
    notes: Mapped[str] = mapped_column(Text, default="")
    # JSON com o que os agentes da esteira precisam saber do canal: tema, idioma, tom de voz,
    # estilo visual, estilo de thumb, formatos e público.
    briefing: Mapped[str] = mapped_column(Text, default="{}")
    director_id: Mapped[int | None] = mapped_column(
        ForeignKey("directors.id", ondelete="SET NULL"), nullable=True, index=True
    )
    # None = usa o pipeline padrão.
    pipeline_id: Mapped[int | None] = mapped_column(
        ForeignKey("pipelines.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class ChannelCollaborator(Base):
    """Collab: diretor convidado pelo responsável para editar o time junto com ele."""

    __tablename__ = "channel_collaborators"

    channel_id: Mapped[int] = mapped_column(ForeignKey("channels.id", ondelete="CASCADE"), primary_key=True)
    director_id: Mapped[int] = mapped_column(ForeignKey("directors.id", ondelete="CASCADE"), primary_key=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class ChannelPlatform(Base):
    """Presença de um time/canal numa plataforma (o canal é um departamento multiplataforma)."""

    __tablename__ = "channel_platforms"

    id: Mapped[int] = mapped_column(primary_key=True)
    channel_id: Mapped[int] = mapped_column(ForeignKey("channels.id", ondelete="CASCADE"), index=True)
    platform: Mapped[str] = mapped_column(String(30))  # youtube | tiktok | instagram | ...
    handle: Mapped[str] = mapped_column(String(80), default="")  # @perfil
    url: Mapped[str] = mapped_column(String(300), default="")
    status: Mapped[str] = mapped_column(String(20), default="active")
    notes: Mapped[str] = mapped_column(Text, default="")
    position: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    # Meta de constância no calendário: publicações por semana nesta plataforma (None = sem meta).
    posts_per_week: Mapped[int | None] = mapped_column(Integer, nullable=True)


class ProductionItem(Base):
    """Uma peça de conteúdo (vídeo, post, short...) atravessando o pipeline."""

    __tablename__ = "production_items"

    id: Mapped[int] = mapped_column(primary_key=True)
    channel_id: Mapped[int] = mapped_column(ForeignKey("channels.id", ondelete="CASCADE"), index=True)
    stage_id: Mapped[int | None] = mapped_column(
        ForeignKey("pipeline_stages.id", ondelete="SET NULL"), nullable=True
    )
    # Plataforma do time onde o conteúdo será publicado (None = todas/geral).
    platform_id: Mapped[int | None] = mapped_column(
        ForeignKey("channel_platforms.id", ondelete="SET NULL"), nullable=True
    )
    title: Mapped[str] = mapped_column(String(160))
    description: Mapped[str] = mapped_column(Text, default="")
    director_id: Mapped[int | None] = mapped_column(
        ForeignKey("directors.id", ondelete="SET NULL"), nullable=True
    )
    priority: Mapped[str] = mapped_column(String(10), default="medium")
    due_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    blocked: Mapped[bool] = mapped_column(Boolean, default=False)
    blocked_reason: Mapped[str] = mapped_column(String(200), default="")
    status: Mapped[str] = mapped_column(String(10), default="active")  # active|done
    stage_entered_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    # Depois de publicado: link do conteúdo no ar e a data em que foi ao ar.
    format: Mapped[str] = mapped_column(String(20), default="")  # ""|longo|short|longo+short
    published_url: Mapped[str] = mapped_column(String(300), default="")  # link do vídeo (ou do longo)
    published_url_short: Mapped[str] = mapped_column(String(300), default="")  # Short de um item longo+short
    published_at: Mapped[date | None] = mapped_column(Date, nullable=True)
    # Calendário editorial: dia em que deve ir ao ar (o prazo acima é até quando fica pronto).
    planned_publish_date: Mapped[date | None] = mapped_column(Date, nullable=True, index=True)
    # Checklist de risco antes de publicar: respostas, quem confirmou e quando (JSON).
    checklist_json: Mapped[str] = mapped_column(Text, default="")
    # Corte (Short/Reels/TikTok) gerado a partir de um vídeo longo: o item de origem.
    parent_id: Mapped[int | None] = mapped_column(
        ForeignKey("production_items.id", ondelete="SET NULL"), nullable=True, index=True
    )


class ItemComment(Base):
    """Comentário num item de produção: conversa do time que fica no próprio card."""

    __tablename__ = "item_comments"

    id: Mapped[int] = mapped_column(primary_key=True)
    item_id: Mapped[int] = mapped_column(ForeignKey("production_items.id", ondelete="CASCADE"), index=True)
    director_id: Mapped[int | None] = mapped_column(ForeignKey("directors.id", ondelete="SET NULL"), nullable=True)
    text: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class ItemHistory(Base):
    """Linha do tempo de um item: criado, etapa concluída, retrabalho, movido, finalizado, reaberto."""

    __tablename__ = "item_history"

    id: Mapped[int] = mapped_column(primary_key=True)
    item_id: Mapped[int] = mapped_column(ForeignKey("production_items.id", ondelete="CASCADE"), index=True)
    action: Mapped[str] = mapped_column(String(20))
    from_stage: Mapped[str] = mapped_column(String(120), default="")  # nomes: a etapa pode ser apagada depois
    to_stage: Mapped[str] = mapped_column(String(120), default="")
    director_id: Mapped[int | None] = mapped_column(ForeignKey("directors.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class StageOutput(Base):
    """Versão do trabalho de uma etapa na esteira com IA (gerada pelo agente, colada do claude.ai
    ou escrita por um diretor). Aprovar uma versão conclui a etapa do item."""

    __tablename__ = "stage_outputs"

    id: Mapped[int] = mapped_column(primary_key=True)
    item_id: Mapped[int] = mapped_column(ForeignKey("production_items.id", ondelete="CASCADE"), index=True)
    stage_id: Mapped[int | None] = mapped_column(ForeignKey("pipeline_stages.id", ondelete="SET NULL"), nullable=True)
    stage_name: Mapped[str] = mapped_column(String(60), default="")
    room: Mapped[str] = mapped_column(String(40), default="")  # pesquisa|roteiro|... ou stage:<id>
    version: Mapped[int] = mapped_column(Integer, default=1)
    source: Mapped[str] = mapped_column(String(10), default="ia")  # ia|manual|diretor
    agent_id: Mapped[int | None] = mapped_column(ForeignKey("agents.id", ondelete="SET NULL"), nullable=True)
    feedback: Mapped[str] = mapped_column(Text, default="")
    input_json: Mapped[str] = mapped_column(Text, default="")
    output_raw: Mapped[str] = mapped_column(Text, default="")
    output_json: Mapped[str] = mapped_column(Text, default="")
    final_json: Mapped[str] = mapped_column(Text, default="")  # saída editada pelos diretores
    status: Mapped[str] = mapped_column(String(10), default="draft")  # running|draft|approved|discarded|error
    error: Mapped[str] = mapped_column(Text, default="")
    director_id: Mapped[int | None] = mapped_column(ForeignKey("directors.id", ondelete="SET NULL"), nullable=True)
    approved_by: Mapped[int | None] = mapped_column(ForeignKey("directors.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now, index=True)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class VideoMetric(Base):
    """Foto diária de um vídeo publicado (dados públicos da YouTube Data API)."""

    __tablename__ = "video_metrics"
    __table_args__ = (UniqueConstraint("item_id", "kind", "day", name="uq_video_metric_day"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    item_id: Mapped[int] = mapped_column(ForeignKey("production_items.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(10))  # longo | short (pela duração lida do YouTube)
    youtube_id: Mapped[str] = mapped_column(String(20), index=True)
    day: Mapped[date] = mapped_column(Date, index=True)  # dia de Brasília
    views: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    likes: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    comments: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    published_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    duration_s: Mapped[int | None] = mapped_column(Integer, nullable=True)
    collected_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class ChannelPerformance(Base):
    """Canal do Studio no YouTube e a comparação de cada vídeo com a mediana do próprio canal."""

    __tablename__ = "channel_performance"

    channel_id: Mapped[int] = mapped_column(ForeignKey("channels.id", ondelete="CASCADE"), primary_key=True)
    youtube_channel_id: Mapped[str] = mapped_column(String(40), default="")
    youtube_title: Mapped[str] = mapped_column(String(120), default="")
    medians: Mapped[str] = mapped_column(Text, default="{}")  # {"longo": n|null, "short": n|null}
    results: Mapped[str] = mapped_column(Text, default="{}")  # {youtube_id: {ratio, breakout, parcial, base, comparados}}
    videos_read: Mapped[int] = mapped_column(Integer, default=0)
    subscribers: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    total_views: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    error: Mapped[str] = mapped_column(Text, default="")
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class Outlier(Base):
    """Vídeo de referência que fez muito mais views que a mediana do próprio canal.
    A Sala de Pesquisa usa os do canal, os do mesmo nicho e os gerais."""

    __tablename__ = "outliers"

    id: Mapped[int] = mapped_column(primary_key=True)
    channel_id: Mapped[int | None] = mapped_column(ForeignKey("channels.id", ondelete="SET NULL"), nullable=True, index=True)
    niche: Mapped[str] = mapped_column(String(60), default="", index=True)  # vazio = vale para todos
    youtube_id: Mapped[str] = mapped_column(String(20), default="", index=True)
    url: Mapped[str] = mapped_column(String(300), default="")
    title: Mapped[str] = mapped_column(String(200), default="")
    ref_channel: Mapped[str] = mapped_column(String(120), default="")  # canal de referência (nome)
    ref_channel_id: Mapped[str] = mapped_column(String(40), default="")
    views: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    multiplier: Mapped[float | None] = mapped_column(Float, nullable=True)  # views ÷ mediana do canal de referência
    base: Mapped[float | None] = mapped_column(Float, nullable=True)  # a mediana usada
    kind: Mapped[str] = mapped_column(String(10), default="longo")  # longo | short
    published_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    thumb_url: Mapped[str] = mapped_column(String(300), default="")
    notes: Mapped[str] = mapped_column(Text, default="")  # thumb, gatilho, padrão do título
    origin: Mapped[str] = mapped_column(String(10), default="manual")  # manual | youtube
    created_by: Mapped[int | None] = mapped_column(ForeignKey("directors.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class RadarSearch(Base):
    """Pesquisa do Radar: fila de etapas guardada no banco (retoma de onde parou)."""

    __tablename__ = "radar_searches"

    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(15), default="rapido")  # rapido | personalizado | atualizar
    country: Mapped[str] = mapped_column(String(2), default="BR")
    language: Mapped[str] = mapped_column(String(5), default="pt")
    category: Mapped[str] = mapped_column(String(30), default="")  # chave de radar_terms.json (historia, ciencia...)
    terms: Mapped[str] = mapped_column(Text, default="[]")  # JSON
    links: Mapped[str] = mapped_column(Text, default="[]")  # JSON: links e @ de canais e vídeos
    pages: Mapped[int] = mapped_column(Integer, default=1)
    max_channels: Mapped[int] = mapped_column(Integer, default=30)
    min_ratio: Mapped[float] = mapped_column(Float, default=5.0)  # vídeo longo vira outlier a partir deste ×
    min_ratio_short: Mapped[float] = mapped_column(Float, default=10.0)  # Short: corte próprio (Shorts estouram mais)
    ai_check: Mapped[bool] = mapped_column(Boolean, default=True)  # IA confere o tema antes de criar os outliers
    channel_id: Mapped[int | None] = mapped_column(ForeignKey("channels.id", ondelete="SET NULL"), nullable=True)
    niche: Mapped[str] = mapped_column(String(60), default="")  # nicho dos outliers criados
    status: Mapped[str] = mapped_column(String(12), default="fila", index=True)  # fila|rodando|pausada|aguarda_ia|concluida|erro|cancelada
    step: Mapped[str] = mapped_column(String(20), default="buscar")
    state: Mapped[str] = mapped_column(Text, default="{}")  # JSON: candidatos, canais escolhidos, posição
    progress: Mapped[str] = mapped_column(String(200), default="")
    units_estimated: Mapped[int] = mapped_column(Integer, default=0)
    units_spent: Mapped[int] = mapped_column(Integer, default=0)
    channels_analyzed: Mapped[int] = mapped_column(Integer, default=0)
    outliers_added: Mapped[int] = mapped_column(Integer, default=0)
    error: Mapped[str] = mapped_column(Text, default="")
    created_by: Mapped[int | None] = mapped_column(ForeignKey("directors.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now, index=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class RadarChannel(Base):
    """Canal do YouTube analisado pelo Radar, com as notas de 0 a 100."""

    __tablename__ = "radar_channels"

    id: Mapped[int] = mapped_column(primary_key=True)
    youtube_id: Mapped[str] = mapped_column(String(40), unique=True)
    title: Mapped[str] = mapped_column(String(200), default="")
    handle: Mapped[str] = mapped_column(String(100), default="")
    country: Mapped[str] = mapped_column(String(2), default="")
    language: Mapped[str] = mapped_column(String(5), default="")
    description: Mapped[str] = mapped_column(Text, default="")
    thumb_url: Mapped[str] = mapped_column(String(300), default="")
    created_yt: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    subscribers: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    views: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    video_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    uploads_playlist: Mapped[str] = mapped_column(String(60), default="")
    scores: Mapped[str] = mapped_column(Text, default="{}")  # JSON: notas com a conta (como)
    metrics: Mapped[str] = mapped_column(Text, default="{}")  # JSON: média, mediana, ritmo, formato...
    score: Mapped[float | None] = mapped_column(Float, nullable=True, index=True)  # nota final
    incomplete: Mapped[bool] = mapped_column(Boolean, default=False)
    favorite: Mapped[bool] = mapped_column(Boolean, default=False)
    watch: Mapped[bool] = mapped_column(Boolean, default=False)
    notes: Mapped[str] = mapped_column(Text, default="")
    category: Mapped[str] = mapped_column(String(30), default="")
    last_search_id: Mapped[int | None] = mapped_column(ForeignKey("radar_searches.id", ondelete="SET NULL"), nullable=True)
    analyzed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class RadarVideo(Base):
    __tablename__ = "radar_videos"

    id: Mapped[int] = mapped_column(primary_key=True)
    youtube_id: Mapped[str] = mapped_column(String(20), unique=True)
    channel_id: Mapped[int] = mapped_column(ForeignKey("radar_channels.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(200), default="")
    published_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    views: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    likes: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    comments: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    duration_s: Mapped[int | None] = mapped_column(Integer, nullable=True)
    kind: Mapped[str] = mapped_column(String(10), default="longo")
    thumb_url: Mapped[str] = mapped_column(String(300), default="")
    category: Mapped[str] = mapped_column(String(5), default="")  # videoCategoryId do YouTube
    ratio: Mapped[float | None] = mapped_column(Float, nullable=True, index=True)
    breakout: Mapped[int | None] = mapped_column(Integer, nullable=True)
    partial: Mapped[bool] = mapped_column(Boolean, default=False)
    base: Mapped[float | None] = mapped_column(Float, nullable=True)
    compared: Mapped[int] = mapped_column(Integer, default=0)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class RadarSnapshot(Base):
    """Uma leitura por canal e dia (variação de inscritos no crescimento)."""

    __tablename__ = "radar_channel_snapshots"
    __table_args__ = (UniqueConstraint("channel_id", "day", name="uq_radar_snapshot_day"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    channel_id: Mapped[int] = mapped_column(ForeignKey("radar_channels.id", ondelete="CASCADE"), index=True)
    day: Mapped[date] = mapped_column(Date)
    subscribers: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    views: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    videos: Mapped[int | None] = mapped_column(Integer, nullable=True)


class RadarCall(Base):
    """Cada chamada à YouTube Data API (sem a chave), para o medidor de cota."""

    __tablename__ = "radar_calls"

    id: Mapped[int] = mapped_column(primary_key=True)
    at: Mapped[datetime] = mapped_column(DateTime, default=now, index=True)
    source: Mapped[str] = mapped_column(String(15), default="radar")  # radar | resultados | outliers
    endpoint: Mapped[str] = mapped_column(String(20))
    units: Mapped[int] = mapped_column(Integer, default=1)
    status: Mapped[str] = mapped_column(String(10), default="ok")  # ok | erro
    ms: Mapped[int] = mapped_column(Integer, default=0)
    search_id: Mapped[int | None] = mapped_column(ForeignKey("radar_searches.id", ondelete="SET NULL"), nullable=True)


class RadarNiche(Base):
    """Subnicho achado pelo Radar: vídeos de canais diferentes que repetem o mesmo par de palavras no título.
    O agrupamento é só contagem (sem IA); o nome legível, os padrões de título e os temas são sugestão da IA."""

    __tablename__ = "radar_niches"
    __table_args__ = (UniqueConstraint("market", "name", name="uq_radar_niche_market_name"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    market: Mapped[str] = mapped_column(String(10), index=True)  # país-idioma, ex.: BR-pt
    name: Mapped[str] = mapped_column(String(80))  # termo principal ("buraco negro")
    terms: Mapped[str] = mapped_column(Text, default="[]")  # JSON
    category: Mapped[str] = mapped_column(String(30), default="")
    channels: Mapped[str] = mapped_column(Text, default="[]")  # JSON: ids de radar_channels
    videos: Mapped[int] = mapped_column(Integer, default=0)
    views: Mapped[int] = mapped_column(BigInteger, default=0)
    ratio_avg: Mapped[float | None] = mapped_column(Float, nullable=True)  # média de × a mediana do canal
    examples: Mapped[str] = mapped_column(Text, default="[]")  # JSON: até 3 vídeos
    search_id: Mapped[int | None] = mapped_column(ForeignKey("radar_searches.id", ondelete="SET NULL"), nullable=True)
    ai_name: Mapped[str] = mapped_column(String(80), default="")
    patterns: Mapped[str] = mapped_column(Text, default="[]")  # JSON (IA)
    topics: Mapped[str] = mapped_column(Text, default="[]")  # JSON (IA)
    ai_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    hidden: Mapped[bool] = mapped_column(Boolean, default=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class Idea(Base):
    """Banco de ideias: anotadas à mão ou guardadas da Sala de Pesquisa; viram item de produção."""

    __tablename__ = "ideas"

    id: Mapped[int] = mapped_column(primary_key=True)
    channel_id: Mapped[int | None] = mapped_column(ForeignKey("channels.id", ondelete="SET NULL"), nullable=True, index=True)
    niche: Mapped[str] = mapped_column(String(60), default="")
    title: Mapped[str] = mapped_column(String(200))
    notes: Mapped[str] = mapped_column(Text, default="")
    refs: Mapped[str] = mapped_column(Text, default="[]")  # JSON: lista de links de referência
    format: Mapped[str] = mapped_column(String(20), default="")
    status: Mapped[str] = mapped_column(String(15), default="nova", index=True)  # nova|boa|virou_item|descartada
    item_id: Mapped[int | None] = mapped_column(ForeignKey("production_items.id", ondelete="SET NULL"), nullable=True)
    origin: Mapped[str] = mapped_column(String(10), default="manual")  # manual | pesquisa
    details: Mapped[str] = mapped_column(Text, default="")  # JSON: a ideia completa da Sala de Pesquisa
    created_by: Mapped[int | None] = mapped_column(ForeignKey("directors.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now, index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class Insight(Base):
    """Aprendizado dos diretores (thumb, título, gancho...). Os marcados vão para os agentes."""

    __tablename__ = "insights"

    id: Mapped[int] = mapped_column(primary_key=True)
    channel_id: Mapped[int | None] = mapped_column(ForeignKey("channels.id", ondelete="SET NULL"), nullable=True, index=True)
    niche: Mapped[str] = mapped_column(String(60), default="")
    category: Mapped[str] = mapped_column(String(15), default="geral")  # thumb|titulo|gancho|roteiro|formato|geral
    text: Mapped[str] = mapped_column(Text)
    source: Mapped[str] = mapped_column(String(300), default="")
    use_in_agents: Mapped[bool] = mapped_column(Boolean, default=True)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("directors.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now, index=True)


class Task(Base):
    """Tarefa genérica (produção ou módulos transversais). Concluir concede XP."""

    __tablename__ = "tasks"

    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(160))
    description: Mapped[str] = mapped_column(Text, default="")
    module: Mapped[str] = mapped_column(String(20), default="ops", index=True)
    director_id: Mapped[int | None] = mapped_column(
        ForeignKey("directors.id", ondelete="SET NULL"), nullable=True, index=True
    )
    channel_id: Mapped[int | None] = mapped_column(
        ForeignKey("channels.id", ondelete="SET NULL"), nullable=True
    )
    platform_id: Mapped[int | None] = mapped_column(
        ForeignKey("channel_platforms.id", ondelete="SET NULL"), nullable=True
    )
    priority: Mapped[str] = mapped_column(String(10), default="medium")
    xp: Mapped[int | None] = mapped_column(Integer, nullable=True)  # None = usa XP padrão
    due_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    status: Mapped[str] = mapped_column(String(10), default="open")  # open|done
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    completed_by: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_by: Mapped[int | None] = mapped_column(Integer, nullable=True)  # quem criou/atribuiu


class FinanceEntry(Base):
    __tablename__ = "finance_entries"

    id: Mapped[int] = mapped_column(primary_key=True)
    date: Mapped[date] = mapped_column(Date, index=True)
    kind: Mapped[str] = mapped_column(String(10))  # income|expense
    category: Mapped[str] = mapped_column(String(60), default="geral")
    amount: Mapped[float] = mapped_column(Float)
    description: Mapped[str] = mapped_column(String(200), default="")
    channel_id: Mapped[int | None] = mapped_column(
        ForeignKey("channels.id", ondelete="SET NULL"), nullable=True
    )
    director_id: Mapped[int | None] = mapped_column(
        ForeignKey("directors.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class Note(Base):
    """Notas/quadro de avisos por módulo transversal."""

    __tablename__ = "notes"

    id: Mapped[int] = mapped_column(primary_key=True)
    module: Mapped[str] = mapped_column(String(20), index=True)
    content: Mapped[str] = mapped_column(Text)
    director_id: Mapped[int | None] = mapped_column(
        ForeignKey("directors.id", ondelete="SET NULL"), nullable=True
    )
    pinned: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class MetricDefinition(Base):
    """Campo configurável da "Foto do Dia X" (visualizações, inscritos, receita...)."""

    __tablename__ = "metric_definitions"

    id: Mapped[int] = mapped_column(primary_key=True)
    key: Mapped[str] = mapped_column(String(40), unique=True)
    label: Mapped[str] = mapped_column(String(60))
    unit: Mapped[str] = mapped_column(String(10), default="")
    kind: Mapped[str] = mapped_column(String(10), default="number")  # number|currency|percent
    position: Mapped[int] = mapped_column(Integer, default=0)
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class Snapshot(Base):
    """Foto do Dia X: valores observados manualmente numa data para um escopo."""

    __tablename__ = "snapshots"
    __table_args__ = (UniqueConstraint("date", "scope_key", name="uq_snapshot_date_scope"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    date: Mapped[date] = mapped_column(Date, index=True)
    # Escopo: canal específico ou "global" (operação inteira).
    channel_id: Mapped[int | None] = mapped_column(
        ForeignKey("channels.id", ondelete="CASCADE"), nullable=True, index=True
    )
    platform_id: Mapped[int | None] = mapped_column(
        ForeignKey("channel_platforms.id", ondelete="CASCADE"), nullable=True
    )
    scope_key: Mapped[str] = mapped_column(String(40))  # "global" | "channel:<id>" | "channel:<id>:platform:<id>"
    notes: Mapped[str] = mapped_column(Text, default="")
    director_id: Mapped[int | None] = mapped_column(
        ForeignKey("directors.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)

    values: Mapped[list[SnapshotValue]] = relationship(
        back_populates="snapshot", cascade="all, delete-orphan"
    )


class SnapshotValue(Base):
    __tablename__ = "snapshot_values"
    __table_args__ = (UniqueConstraint("snapshot_id", "metric_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    snapshot_id: Mapped[int] = mapped_column(ForeignKey("snapshots.id", ondelete="CASCADE"), index=True)
    metric_id: Mapped[int] = mapped_column(ForeignKey("metric_definitions.id", ondelete="CASCADE"))
    value: Mapped[float] = mapped_column(Float)

    snapshot: Mapped[Snapshot] = relationship(back_populates="values")
    metric: Mapped[MetricDefinition] = relationship()


class AppSetting(Base):
    __tablename__ = "app_settings"

    key: Mapped[str] = mapped_column(String(40), primary_key=True)
    value: Mapped[str] = mapped_column(String(200))


class Agent(Base):
    """Robô / agente / script / automação gerenciado no hub de TI & IA."""

    __tablename__ = "agents"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(80))
    description: Mapped[str] = mapped_column(Text, default="")
    kind: Mapped[str] = mapped_column(String(20), default="agent")  # agent|bot|script|automation|integration
    runner: Mapped[str] = mapped_column(String(20), default="manual")  # builtin|llm|webhook|script|manual
    status: Mapped[str] = mapped_column(String(20), default="draft")  # active|paused|draft
    config: Mapped[str] = mapped_column(Text, default="{}")  # JSON específico do runner
    trigger: Mapped[str] = mapped_column(String(20), default="manual")  # manual|interval
    interval_minutes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    output_action: Mapped[str] = mapped_column(String(20), default="none")  # none|note|task
    output_module: Mapped[str] = mapped_column(String(20), default="ops")
    tags: Mapped[str] = mapped_column(String(300), default="")
    director_id: Mapped[int | None] = mapped_column(
        ForeignKey("directors.id", ondelete="SET NULL"), nullable=True
    )
    channel_id: Mapped[int | None] = mapped_column(
        ForeignKey("channels.id", ondelete="SET NULL"), nullable=True
    )
    platform_id: Mapped[int | None] = mapped_column(
        ForeignKey("channel_platforms.id", ondelete="SET NULL"), nullable=True
    )
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    last_status: Mapped[str] = mapped_column(String(20), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class AgentRun(Base):
    __tablename__ = "agent_runs"

    id: Mapped[int] = mapped_column(primary_key=True)
    agent_id: Mapped[int] = mapped_column(ForeignKey("agents.id", ondelete="CASCADE"), index=True)
    status: Mapped[str] = mapped_column(String(20), default="running")  # running|success|error
    trigger: Mapped[str] = mapped_column(String(20), default="manual")  # manual|interval|test
    input: Mapped[str] = mapped_column(Text, default="")
    output: Mapped[str] = mapped_column(Text, default="")
    error: Mapped[str] = mapped_column(Text, default="")
    steps: Mapped[str] = mapped_column(Text, default="")  # JSON: log de passos (agentes trabalhadores)
    director_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    started_at: Mapped[datetime] = mapped_column(DateTime, default=now, index=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)


# ---------------------------------------------------------------- Enterprise (CRM comercial)
class CrmCompany(Base):
    """Empresa do CRM comercial: Target (alvo), prospect, cliente ou inativa."""

    __tablename__ = "crm_companies"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120), index=True)
    segment: Mapped[str] = mapped_column(String(60), default="")
    size: Mapped[str] = mapped_column(String(10), default="")  # ""|micro|small|medium|large
    city: Mapped[str] = mapped_column(String(60), default="")
    state: Mapped[str] = mapped_column(String(2), default="")
    website: Mapped[str] = mapped_column(String(200), default="")
    status: Mapped[str] = mapped_column(String(10), default="target")  # target|prospect|client|inactive
    priority: Mapped[str] = mapped_column(String(1), default="B")  # A|B|C
    source: Mapped[str] = mapped_column(String(80), default="")  # de onde veio o contato
    tags: Mapped[str] = mapped_column(String(200), default="")
    notes: Mapped[str] = mapped_column(Text, default="")
    director_id: Mapped[int | None] = mapped_column(
        ForeignKey("directors.id", ondelete="SET NULL"), nullable=True, index=True
    )  # responsável comercial
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class CrmContact(Base):
    """Pessoa de uma empresa. `reports_to_id` aponta para o chefe e forma o organograma."""

    __tablename__ = "crm_contacts"

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("crm_companies.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    job_title: Mapped[str] = mapped_column(String(100), default="")
    department: Mapped[str] = mapped_column(String(80), default="")
    email: Mapped[str] = mapped_column(String(150), default="")
    phone: Mapped[str] = mapped_column(String(40), default="")
    linkedin: Mapped[str] = mapped_column(String(200), default="")
    role_in_deal: Mapped[str] = mapped_column(String(15), default="")  # ""|decisor|influenciador|usuario|bloqueador
    relationship: Mapped[str] = mapped_column(String(10), default="frio")  # frio|morno|quente
    reports_to_id: Mapped[int | None] = mapped_column(
        ForeignKey("crm_contacts.id", ondelete="SET NULL"), nullable=True
    )
    last_contact_at: Mapped[date | None] = mapped_column(Date, nullable=True)
    notes: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class Notification(Base):
    """Aviso no correio de um diretor (quadro de avisos). Um registro por destinatário."""

    __tablename__ = "notifications"

    id: Mapped[int] = mapped_column(primary_key=True)
    director_id: Mapped[int] = mapped_column(ForeignKey("directors.id", ondelete="CASCADE"), index=True)
    type: Mapped[str] = mapped_column(String(40), index=True)
    category: Mapped[str] = mapped_column(String(20), default="geral")  # times | voce | geral
    title: Mapped[str] = mapped_column(String(300))
    body: Mapped[str] = mapped_column(Text, default="")
    link: Mapped[str] = mapped_column(String(200), default="")
    channel_id: Mapped[int | None] = mapped_column(ForeignKey("channels.id", ondelete="SET NULL"), nullable=True)
    actor_id: Mapped[int | None] = mapped_column(ForeignKey("directors.id", ondelete="SET NULL"), nullable=True)
    ref: Mapped[str] = mapped_column(String(80), default="")  # ex.: item:12 (agrupa avisos repetidos)
    count: Mapped[int] = mapped_column(Integer, default=1)  # quantas vezes se repetiu (agrupado)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now, index=True)
    read_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class NotificationPref(Base):
    """Liga/desliga um tipo de aviso para um diretor (base para parametrizar os gatilhos)."""

    __tablename__ = "notification_prefs"

    director_id: Mapped[int] = mapped_column(ForeignKey("directors.id", ondelete="CASCADE"), primary_key=True)
    type: Mapped[str] = mapped_column(String(40), primary_key=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    # aviso também no celular (web push); None = padrão do tipo (services/push.py)
    push: Mapped[bool | None] = mapped_column(Boolean, nullable=True)



class PushSubscription(Base):
    """Um aparelho de um diretor inscrito para receber avisos no celular (web push)."""

    __tablename__ = "push_subscriptions"

    id: Mapped[int] = mapped_column(primary_key=True)
    director_id: Mapped[int] = mapped_column(ForeignKey("directors.id", ondelete="CASCADE"), index=True)
    endpoint: Mapped[str] = mapped_column(String(800), unique=True)
    p256dh: Mapped[str] = mapped_column(String(200))
    auth: Mapped[str] = mapped_column(String(100))
    device: Mapped[str] = mapped_column(String(80), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    last_sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    failures: Mapped[int] = mapped_column(Integer, default=0)
    last_error: Mapped[str] = mapped_column(String(200), default="")


# ---------------------------------------------------------------- índices de performance
# Cobrem os filtros e ordenações usados de verdade (auditoria de 11/12/2026) e as chaves estrangeiras
# cujos pais são apagados pelo Studio (etapas, times, pesquisas do Radar). Bancos que já existem recebem
# os que faltam em db.migrate; nenhum índice antigo é removido.
PERFORMANCE_INDEXES = (
    # Correio: contador de não lidos (consultado a cada 30 s por diretor) e caixa de entrada por data
    Index("ix_notifications_director_unread", Notification.director_id, Notification.read_at),
    Index("ix_notifications_director_created", Notification.director_id, Notification.created_at),
    # Produção: quadro por etapa, "meus itens" e apagar etapa
    Index("ix_production_items_stage_id", ProductionItem.stage_id),
    Index("ix_production_items_director_status", ProductionItem.director_id, ProductionItem.status),
    Index("ix_production_items_channel_status", ProductionItem.channel_id, ProductionItem.status),
    # Tarefas e times
    Index("ix_tasks_channel_id", Task.channel_id),
    Index("ix_channels_pipeline_id", Channel.pipeline_id),
    Index("ix_stage_outputs_stage_id", StageOutput.stage_id),
    # Radar: filtro "canais desta pesquisa", subnichos da pesquisa e apagar pesquisa
    Index("ix_radar_channels_last_search_id", RadarChannel.last_search_id),
    Index("ix_radar_calls_search_id", RadarCall.search_id),
    Index("ix_radar_niches_search_id", RadarNiche.search_id),
    Index("ix_radar_searches_channel_id", RadarSearch.channel_id),
    # Métricas, finanças e agentes por time
    Index("ix_snapshot_values_metric_id", SnapshotValue.metric_id),
    Index("ix_finance_entries_channel_id", FinanceEntry.channel_id),
    Index("ix_agents_channel_id", Agent.channel_id),
)


class IntegrationKey(Base):
    """Chave fixa para ferramentas externas (n8n, Make...) chamarem a API como um diretor.

    O token só aparece uma vez, ao criar; aqui fica apenas o hash SHA-256 e o começo dele
    (para reconhecer qual é qual). Age com as permissões do diretor dono, limitada aos escopos."""

    __tablename__ = "integration_keys"

    id: Mapped[int] = mapped_column(primary_key=True)
    director_id: Mapped[int] = mapped_column(ForeignKey("directors.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(60))
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    prefix: Mapped[str] = mapped_column(String(20))
    scopes: Mapped[str] = mapped_column(String(300), default="")  # separados por vírgula
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    uses: Mapped[int] = mapped_column(Integer, default=0)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
