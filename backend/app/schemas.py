"""Contratos da API (Pydantic). Mantêm a interface desacoplada do ORM."""
from __future__ import annotations

import re
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

Priority = Literal["low", "medium", "high", "critical"]
ChannelStatus = Literal["planning", "active", "paused", "archived"]
Module = Literal["production", "finance", "marketing", "data", "ops"]
MetricKind = Literal["number", "currency", "percent"]



class InModel(BaseModel):
    """Entrada de criação: texto opcional enviado como null (campo vazio no formulário) vira o padrão."""

    @model_validator(mode="before")
    @classmethod
    def _null_text_to_default(cls, data):
        if isinstance(data, dict):
            fields = cls.model_fields
            return {k: v for k, v in data.items()
                    if not (v is None and k in fields and fields[k].annotation is str and not fields[k].is_required())}
        return data

class ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# ---------- Diretores / XP ----------
class LevelInfo(BaseModel):
    level: int
    xp: int
    level_floor_xp: int
    next_level_xp: int
    progress: float  # 0..1 dentro do level atual


class DirectorIn(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    title: str = Field(default="Diretor", max_length=80)
    color: str = Field(default="#3b82f6", pattern=r"^#[0-9a-fA-F]{6}$")
    sprite: str = Field(default="classic", max_length=20)
    slot: int | None = Field(default=None, ge=1, le=999)
    appearance: dict = Field(default_factory=dict)
    password: str = Field(min_length=4, max_length=128)


class DirectorPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=60)
    title: str | None = Field(default=None, max_length=80)
    color: str | None = Field(default=None, pattern=r"^#[0-9a-fA-F]{6}$")
    sprite: str | None = Field(default=None, max_length=20)
    appearance: dict | None = None


class DirectorOut(ORM):
    id: int
    name: str
    title: str
    color: str
    sprite: str
    slot: int
    appearance: dict = Field(default_factory=dict)
    has_password: bool = True
    created_at: datetime
    level: LevelInfo | None = None


class XpEventOut(ORM):
    id: int
    director_id: int
    amount: int
    source: str
    ref: str
    description: str
    created_at: datetime


# ---------- Pipelines ----------
class StageIn(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    sla_days: int = Field(default=3, ge=0, le=365)
    xp_reward: int = Field(default=10, ge=0, le=10000)
    position: int | None = None
    agent_id: int | None = None


class StagePatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=60)
    sla_days: int | None = Field(default=None, ge=0, le=365)
    xp_reward: int | None = Field(default=None, ge=0, le=10000)
    agent_id: int | None = None  # enviar null desliga o agente da etapa


class StageOut(ORM):
    id: int
    pipeline_id: int
    name: str
    position: int
    sla_days: int
    xp_reward: int
    agent_id: int | None = None


class PipelineIn(InModel):
    name: str = Field(min_length=1, max_length=80)
    description: str = ""
    stages: list[StageIn] = Field(default_factory=list)
    clone_from: int | None = None  # copia as etapas de outro pipeline


class PipelinePatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    description: str | None = None


class PipelineOut(ORM):
    id: int
    name: str
    description: str
    is_default: bool
    stages: list[StageOut]
    channel_ids: list[int] = Field(default_factory=list)


class ReorderIn(BaseModel):
    stage_ids: list[int]


class AssignPipelineIn(BaseModel):
    pipeline_id: int | None  # None = volta para o pipeline padrão


# ---------- Canais ----------
def _norm_tags(v):
    if v is None:
        return v
    if isinstance(v, str):
        v = v.split(",")
    seen, out = set(), []
    for t in v:
        t = str(t).strip().lower()
        if t and t not in seen:
            seen.add(t)
            out.append(t)
    return out


class PlatformIn(InModel):
    platform: str = Field(min_length=1, max_length=30)
    handle: str = Field(default="", max_length=80)
    url: str = Field(default="", max_length=300)
    status: ChannelStatus = "active"
    notes: str = ""
    posts_per_week: int | None = Field(default=None, ge=1, le=50)


class PlatformPatch(BaseModel):
    platform: str | None = Field(default=None, min_length=1, max_length=30)
    handle: str | None = Field(default=None, max_length=80)
    url: str | None = Field(default=None, max_length=300)
    status: ChannelStatus | None = None
    notes: str | None = None
    posts_per_week: int | None = Field(default=None, ge=0, le=50)  # 0 = sem meta


class PlatformOut(BaseModel):
    id: int
    channel_id: int
    platform: str
    label: str
    handle: str
    url: str
    status: str
    notes: str
    position: int
    active_items: int = 0
    posts_per_week: int | None = None


class ChannelIn(InModel):
    name: str = Field(min_length=1, max_length=80)
    platform: str = Field(default="youtube", max_length=30)
    niche: str = Field(default="", max_length=60)
    status: ChannelStatus = "active"
    priority: Priority = "medium"
    tags: list[str] = Field(default_factory=list)
    notes: str = ""
    briefing: dict = Field(default_factory=dict)
    director_id: int | None = None
    pipeline_id: int | None = None
    platforms: list[PlatformIn] = Field(default_factory=list)
    collaborators: list[int] = Field(default_factory=list, max_length=20)

    _tags = field_validator("tags", mode="before")(_norm_tags)


class ChannelPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    platform: str | None = Field(default=None, max_length=30)
    niche: str | None = Field(default=None, max_length=60)
    status: ChannelStatus | None = None
    priority: Priority | None = None
    tags: list[str] | None = None
    notes: str | None = None
    briefing: dict | None = None
    director_id: int | None = None

    _tags = field_validator("tags", mode="before")(_norm_tags)


class ChannelOut(BaseModel):
    id: int
    name: str
    platform: str
    niche: str
    status: str
    priority: str
    tags: list[str]
    notes: str
    briefing: dict = Field(default_factory=dict)
    director_id: int | None
    collaborators: list[int] = Field(default_factory=list)
    pipeline_id: int | None
    effective_pipeline_id: int | None
    effective_pipeline_name: str | None
    uses_custom_pipeline: bool
    active_items: int = 0
    done_items: int = 0
    alerts: int = 0
    worst_alert: str | None = None
    platforms: list[PlatformOut] = Field(default_factory=list)
    created_at: datetime
    can_edit: bool = False
    can_manage: bool = False
    is_collab: bool = False


class CollaboratorsIn(BaseModel):
    director_ids: list[int] = Field(default_factory=list, max_length=20)


# ---------- Produção ----------
ItemFormat = Literal["", "longo", "short", "longo+short"]


def _empty_format(v):
    """A caixa "— do canal —" chega como null: vale o mesmo que vazio (usa o formato do canal)."""
    return "" if v is None else v


class ItemIn(InModel):
    channel_id: int
    platform_id: int | None = None
    title: str = Field(min_length=1, max_length=160)
    description: str = ""
    director_id: int | None = None
    priority: Priority = "medium"
    due_date: date | None = None
    planned_publish_date: date | None = None
    stage_id: int | None = None
    format: ItemFormat = ""

    _fmt = field_validator("format", mode="before")(_empty_format)


class ItemPatch(BaseModel):
    platform_id: int | None = None
    title: str | None = Field(default=None, min_length=1, max_length=160)
    description: str | None = None
    director_id: int | None = None
    priority: Priority | None = None
    due_date: date | None = None
    published_url: str | None = Field(default=None, max_length=300)
    published_url_short: str | None = Field(default=None, max_length=300)
    published_at: date | None = None
    planned_publish_date: date | None = None
    format: ItemFormat | None = None


class BlockIn(BaseModel):
    reason: str = Field(default="", max_length=200)


class MoveIn(BaseModel):
    stage_id: int


class ItemOut(ORM):
    id: int
    channel_id: int
    platform_id: int | None = None
    stage_id: int | None
    title: str
    description: str
    director_id: int | None
    priority: str
    due_date: date | None
    blocked: bool
    blocked_reason: str
    status: str
    stage_entered_at: datetime
    created_at: datetime
    completed_at: datetime | None
    published_url: str = ""
    published_url_short: str = ""
    published_at: date | None = None
    planned_publish_date: date | None = None
    parent_id: int | None = None
    parent_title: str = ""
    clips: int = 0
    format: str = ""
    comments: int = 0
    alerts: list[dict] = Field(default_factory=list)
    can_edit: bool = False


class CommentIn(BaseModel):
    text: str = Field(min_length=1, max_length=1000)


# ---------- Esteira com IA por etapa ----------
class StageWorkIn(BaseModel):
    feedback: str = Field(default="", max_length=4000)


class PasteIn(BaseModel):
    resposta: str | None = None  # texto colado do claude.ai (modo manual)
    objeto: dict | None = None  # saída escrita direto por um diretor ("já tenho isso")
    feedback: str = Field(default="", max_length=4000)


class OutputEditIn(BaseModel):
    content: dict


class ApproveIn(BaseModel):
    choice: dict = Field(default_factory=dict)  # pesquisa: {"ideia": i}; embalagem: {"titulo": i, "thumb": j}
    use_title: bool = True  # usar a ideia/título escolhido como título do card
    keep_others: bool = True  # Pesquisa: guardar as ideias não escolhidas no banco de ideias


class AdvanceOut(BaseModel):
    item: ItemOut
    xp_awarded: int
    director: DirectorOut | None = None
    level_up: bool = False


# ---------- Tarefas ----------
class TaskIn(InModel):
    title: str = Field(min_length=1, max_length=160)
    description: str = ""
    module: Module = "ops"
    director_id: int | None = None
    channel_id: int | None = None
    platform_id: int | None = None
    priority: Priority = "medium"
    xp: int | None = Field(default=None, ge=0, le=10000)
    due_date: date | None = None


class TaskPatch(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=160)
    description: str | None = None
    module: Module | None = None
    director_id: int | None = None
    channel_id: int | None = None
    platform_id: int | None = None
    priority: Priority | None = None
    xp: int | None = Field(default=None, ge=0, le=10000)
    due_date: date | None = None


class TaskOut(ORM):
    id: int
    title: str
    description: str
    module: str
    director_id: int | None
    channel_id: int | None
    platform_id: int | None = None
    priority: str
    xp: int | None
    effective_xp: int = 0
    due_date: date | None
    status: str
    created_at: datetime
    completed_at: datetime | None
    completed_by: int | None
    created_by: int | None = None
    can_edit: bool = False


class CompleteOut(BaseModel):
    task: TaskOut
    xp_awarded: int
    director: DirectorOut | None = None
    level_up: bool = False


# ---------- Financeiro ----------
class FinanceIn(InModel):
    date: date
    kind: Literal["income", "expense"]
    category: str = Field(default="geral", max_length=60)
    amount: float = Field(gt=0)
    description: str = Field(default="", max_length=200)
    channel_id: int | None = None
    director_id: int | None = None


class FinanceOut(ORM):
    id: int
    date: date
    kind: str
    category: str
    amount: float
    description: str
    channel_id: int | None
    director_id: int | None


# ---------- Notas ----------
class NoteIn(InModel):
    module: Module
    content: str = Field(min_length=1, max_length=4000)
    pinned: bool = False


class NoteOut(ORM):
    id: int
    module: str
    content: str
    director_id: int | None
    pinned: bool
    created_at: datetime


# ---------- KPIs / Foto do Dia X ----------
class MetricIn(BaseModel):
    key: str = Field(min_length=1, max_length=40, pattern=r"^[a-z0-9_]+$")
    label: str = Field(min_length=1, max_length=60)
    unit: str = Field(default="", max_length=10)
    kind: MetricKind = "number"
    position: int | None = None
    active: bool = True


class MetricPatch(BaseModel):
    label: str | None = Field(default=None, min_length=1, max_length=60)
    unit: str | None = Field(default=None, max_length=10)
    kind: MetricKind | None = None
    position: int | None = None
    active: bool | None = None


class MetricOut(ORM):
    id: int
    key: str
    label: str
    unit: str
    kind: str
    position: int
    active: bool


class SnapshotIn(BaseModel):
    date: date
    channel_id: int | None = None  # None = escopo global
    platform_id: int | None = None  # plataforma específica do time (opcional)
    values: dict[str, float | None]  # metric_key -> valor (None/ausente = não informado)
    notes: str = ""


class SnapshotOut(BaseModel):
    id: int
    date: date
    channel_id: int | None
    platform_id: int | None = None
    scope_label: str
    notes: str
    director_id: int | None
    values: dict[str, float]
    deltas: dict[str, float] = Field(default_factory=dict)  # vs. foto anterior do mesmo escopo
    created_at: datetime


# ---------- Configurações ----------
class SettingsOut(BaseModel):
    task_xp_default: int
    level_base_xp: int
    level_growth: float
    stall_days: int
    due_soon_days: int
    idle_days: int = 7
    publish_risk_days: int = 2
    checklist_on: bool = True
    checklist_questions: str = ""
    currency: str


class SettingsPatch(BaseModel):
    task_xp_default: int | None = Field(default=None, ge=0, le=10000)
    level_base_xp: int | None = Field(default=None, ge=10, le=100000)
    level_growth: float | None = Field(default=None, ge=1.0, le=3.0)
    stall_days: int | None = Field(default=None, ge=1, le=365)
    due_soon_days: int | None = Field(default=None, ge=0, le=60)
    idle_days: int | None = Field(default=None, ge=1, le=90)
    publish_risk_days: int | None = Field(default=None, ge=0, le=14)
    checklist_on: bool | None = None
    checklist_questions: str | None = Field(default=None, max_length=4000)
    currency: str | None = Field(default=None, min_length=3, max_length=3, pattern=r"^[A-Za-z]{3}$")  # ISO 4217 (BRL, USD...)

    @field_validator("currency")
    @classmethod
    def _upper_currency(cls, v):
        return v.upper() if v else v


# ---------- TI & IA: agentes ----------
AgentKind = Literal["agent", "bot", "script", "automation", "integration"]
AgentRunner = Literal["builtin", "llm", "webhook", "script", "manual", "worker"]
AgentStatus = Literal["active", "paused", "draft"]


class AgentIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    description: str = ""
    kind: AgentKind = "agent"
    runner: AgentRunner = "manual"
    status: AgentStatus = "draft"
    config: dict = Field(default_factory=dict)
    trigger: Literal["manual", "interval"] = "manual"
    interval_minutes: int | None = Field(default=None, ge=1, le=525600)
    output_action: Literal["none", "note", "task"] = "none"
    output_module: Module = "ops"
    tags: list[str] = Field(default_factory=list)
    director_id: int | None = None
    channel_id: int | None = None
    platform_id: int | None = None

    _tags = field_validator("tags", mode="before")(_norm_tags)


class AgentPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    description: str | None = None
    kind: AgentKind | None = None
    runner: AgentRunner | None = None
    status: AgentStatus | None = None
    config: dict | None = None
    trigger: Literal["manual", "interval"] | None = None
    interval_minutes: int | None = Field(default=None, ge=1, le=525600)
    output_action: Literal["none", "note", "task"] | None = None
    output_module: Module | None = None
    tags: list[str] | None = None
    director_id: int | None = None
    channel_id: int | None = None
    platform_id: int | None = None

    _tags = field_validator("tags", mode="before")(_norm_tags)


class FromTemplateIn(BaseModel):
    template: str
    name: str | None = Field(default=None, max_length=80)
    channel_id: int | None = None
    platform_id: int | None = None


class RunIn(BaseModel):
    input: str = Field(default="", max_length=200000)


# ---------------------------------------------------------------- motor LLM / orquestrador
class LlmConfigIn(BaseModel):
    mode: Literal["local", "api"] | None = None
    local_base_url: str | None = Field(default=None, max_length=200)
    local_model: str | None = Field(default=None, max_length=120)
    api_base_url: str | None = Field(default=None, max_length=200)
    api_model: str | None = Field(default=None, max_length=120)
    api_key_env: str | None = Field(default=None, max_length=60, pattern=r"^[A-Z_][A-Z0-9_]*$")
    temperature: float | None = Field(default=None, ge=0, le=2)
    max_tokens: int | None = Field(default=None, ge=16, le=32000)
    timeout: int | None = Field(default=None, ge=5, le=1800)
    fallback: bool | None = None
    json_retries: int | None = Field(default=None, ge=0, le=5)


class LlmTestIn(BaseModel):
    mode: Literal["local", "api"] | None = None
    model: str | None = Field(default=None, max_length=120)


class ArchitectIn(BaseModel):
    objetivo: str = Field(min_length=5, max_length=4000)
    mode: Literal["local", "api"] | None = None
    model: str | None = Field(default=None, max_length=120)


# ---------------------------------------------------------------- login
class LoginIn(BaseModel):
    director_id: int
    password: str = Field(min_length=1, max_length=128)


class PasswordChangeIn(BaseModel):
    current: str = Field(min_length=1, max_length=128)
    new: str = Field(min_length=4, max_length=128)


# ---------------------------------------------------------------- Enterprise (CRM comercial)
CrmStatus = Literal["target", "prospect", "client", "inactive"]
CrmPriority = Literal["A", "B", "C"]
CrmSize = Literal["", "micro", "small", "medium", "large"]
CrmRole = Literal["", "decisor", "influenciador", "usuario", "bloqueador"]
CrmRelationship = Literal["frio", "morno", "quente"]


def _web_link(v):
    """Site/LinkedIn: aceita 'empresa.com.br' ou http(s)://...; recusa outros esquemas (javascript:, data:...)."""
    if v is None:
        return v
    v = str(v).strip()
    if v and re.match(r"^[a-z][a-z0-9+.-]*:", v, re.IGNORECASE) and not re.match(r"^https?://", v, re.IGNORECASE):
        raise ValueError("use um endereço da web (https://... ou empresa.com.br)")
    return v


def _email(v):
    if v is None:
        return v
    v = str(v).strip()
    if v and not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", v):
        raise ValueError("e-mail inválido (ex.: nome@empresa.com.br)")
    return v


class CrmCompanyIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    segment: str = Field(default="", max_length=60)
    size: CrmSize = ""
    city: str = Field(default="", max_length=60)
    state: str = Field(default="", max_length=2)
    website: str = Field(default="", max_length=200)
    status: CrmStatus = "target"
    priority: CrmPriority = "B"
    source: str = Field(default="", max_length=80)
    tags: list[str] = Field(default_factory=list)
    notes: str = ""
    director_id: int | None = None
    _tags = field_validator("tags", mode="before")(_norm_tags)

    @field_validator("state")
    @classmethod
    def _uf(cls, v: str) -> str:
        return v.strip().upper()

    _site = field_validator("website", mode="before")(_web_link)


class CrmCompanyPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    segment: str | None = Field(default=None, max_length=60)
    size: CrmSize | None = None
    city: str | None = Field(default=None, max_length=60)
    state: str | None = Field(default=None, max_length=2)
    website: str | None = Field(default=None, max_length=200)
    status: CrmStatus | None = None
    priority: CrmPriority | None = None
    source: str | None = Field(default=None, max_length=80)
    tags: list[str] | None = None
    notes: str | None = None
    director_id: int | None = None
    _tags = field_validator("tags", mode="before")(_norm_tags)

    @field_validator("state")
    @classmethod
    def _uf(cls, v: str | None) -> str | None:
        return v.strip().upper() if v is not None else v

    _site = field_validator("website", mode="before")(_web_link)


class CrmCompanyOut(BaseModel):
    id: int
    name: str
    segment: str
    size: str
    city: str
    state: str
    website: str
    status: str
    priority: str
    source: str
    tags: list[str]
    notes: str
    director_id: int | None
    contacts_count: int = 0
    can_edit: bool = False
    created_at: datetime
    updated_at: datetime


class CrmContactIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    job_title: str = Field(default="", max_length=100)
    department: str = Field(default="", max_length=80)
    email: str = Field(default="", max_length=150)
    phone: str = Field(default="", max_length=40)
    linkedin: str = Field(default="", max_length=200)
    role_in_deal: CrmRole = ""
    relationship: CrmRelationship = "frio"
    reports_to_id: int | None = None
    last_contact_at: date | None = None
    notes: str = ""

    _link = field_validator("linkedin", mode="before")(_web_link)
    _mail = field_validator("email", mode="before")(_email)


class CrmContactPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    job_title: str | None = Field(default=None, max_length=100)
    department: str | None = Field(default=None, max_length=80)
    email: str | None = Field(default=None, max_length=150)
    phone: str | None = Field(default=None, max_length=40)
    linkedin: str | None = Field(default=None, max_length=200)
    role_in_deal: CrmRole | None = None
    relationship: CrmRelationship | None = None
    reports_to_id: int | None = None
    last_contact_at: date | None = None
    notes: str | None = None

    _link = field_validator("linkedin", mode="before")(_web_link)
    _mail = field_validator("email", mode="before")(_email)


class CrmContactOut(ORM):
    id: int
    company_id: int
    name: str
    job_title: str
    department: str
    email: str
    phone: str
    linkedin: str
    role_in_deal: str
    relationship: str
    reports_to_id: int | None
    last_contact_at: date | None
    notes: str
    created_at: datetime
    can_edit: bool = False


class CrmOrgNode(BaseModel):
    id: int
    name: str
    job_title: str
    department: str
    role_in_deal: str
    relationship: str
    children: list[CrmOrgNode] = Field(default_factory=list)


# ---------- Ideias, outliers e insights ----------
class OutlierIn(BaseModel):
    url: str = Field(min_length=1, max_length=300)
    channel_id: int | None = None  # None = vale para o nicho (ou para todos)
    niche: str = Field(default="", max_length=60)
    title: str = Field(default="", max_length=200)
    ref_channel: str = Field(default="", max_length=120)
    views: int | None = Field(default=None, ge=0)
    multiplier: float | None = Field(default=None, ge=0)
    median: float | None = Field(default=None, gt=0)  # sem chave: o Studio calcula views ÷ mediana
    kind: Literal["longo", "short"] = "longo"
    notes: str = Field(default="", max_length=4000)
    fetch: bool = True  # ler título, views e multiplicador no YouTube (se houver chave)


class OutlierPatch(BaseModel):
    channel_id: int | None = None
    niche: str | None = Field(default=None, max_length=60)
    title: str | None = Field(default=None, max_length=200)
    ref_channel: str | None = Field(default=None, max_length=120)
    views: int | None = Field(default=None, ge=0)
    multiplier: float | None = Field(default=None, ge=0)
    kind: Literal["longo", "short"] | None = None
    notes: str | None = Field(default=None, max_length=4000)


class IdeaIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    notes: str = Field(default="", max_length=8000)
    refs: list[str] = Field(default_factory=list, max_length=20)
    format: ItemFormat = ""
    channel_id: int | None = None
    niche: str = Field(default="", max_length=60)
    status: Literal["nova", "boa", "descartada"] = "nova"

    _fmt = field_validator("format", mode="before")(_empty_format)


class IdeaPatch(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    notes: str | None = Field(default=None, max_length=8000)
    refs: list[str] | None = Field(default=None, max_length=20)
    format: ItemFormat | None = None
    channel_id: int | None = None
    niche: str | None = Field(default=None, max_length=60)
    status: Literal["nova", "boa", "descartada"] | None = None


class IdeaToItemIn(BaseModel):
    channel_id: int | None = None  # None = o canal da ideia


class RefIn(BaseModel):
    url: str = Field(min_length=1, max_length=300)


InsightCategory = Literal["thumb", "titulo", "gancho", "roteiro", "formato", "geral"]


class InsightIn(BaseModel):
    text: str = Field(min_length=1, max_length=2000)
    category: InsightCategory = "geral"
    source: str = Field(default="", max_length=300)
    channel_id: int | None = None
    niche: str = Field(default="", max_length=60)
    use_in_agents: bool = True


class InsightPatch(BaseModel):
    text: str | None = Field(default=None, min_length=1, max_length=2000)
    category: InsightCategory | None = None
    source: str | None = Field(default=None, max_length=300)
    channel_id: int | None = None
    niche: str | None = Field(default=None, max_length=60)
    use_in_agents: bool | None = None


# ---------- Radar ----------
class RadarSearchIn(BaseModel):
    kind: Literal["rapido", "profundo", "personalizado", "atualizar"] = "rapido"
    country: str = Field(default="BR", max_length=2)
    language: str | None = Field(default=None, max_length=5)
    category: str = Field(default="", max_length=30)
    terms: list[str] = Field(default_factory=list, max_length=10)
    links: list[str] = Field(default_factory=list, max_length=50)
    pages: int = Field(default=1, ge=1, le=3)
    max_channels: int | None = Field(default=None, ge=5, le=100)  # vazio: 30 (Profundo: 60)
    min_ratio: float = Field(default=5.0, ge=1.5, le=100)  # corte dos vídeos longos
    min_ratio_short: float = Field(default=10.0, ge=1.5, le=1000)  # corte dos Shorts
    ai_check: bool = True  # IA confere o tema antes de criar os outliers
    channel_id: int | None = None  # canal do Studio que recebe os outliers (None = todos do nicho)
    niche: str = Field(default="", max_length=60)
    estimate_only: bool = False


class RadarAiAnswerIn(BaseModel):
    resposta: str | None = None  # JSON colado do claude.ai
    skip: bool = False  # pular a checagem: cria todos os candidatos


class RadarChannelPatch(BaseModel):
    favorite: bool | None = None
    watch: bool | None = None
    notes: str | None = Field(default=None, max_length=4000)


class RadarNicheAiIn(BaseModel):
    resposta: str = Field(min_length=2, max_length=200_000)  # JSON colado do claude.ai


class RadarNichePatch(BaseModel):
    hidden: bool


class RadarNicheIdeaIn(BaseModel):
    topic: str = Field(min_length=1, max_length=200)
    channel_id: int | None = None


class RadarVideoActionIn(BaseModel):
    channel_id: int | None = None
    niche: str = Field(default="", max_length=60)
