"""Hub de TI & IA: robôs, agentes, scripts e automações configuráveis pelos diretores.

Cada agente tem um *runner* (como executa) e uma configuração JSON:

- builtin  : ações internas prontas (relatório de KPIs, avisos, backup do banco...)
- llm      : chama um modelo Claude via SDK oficial `anthropic`
- webhook  : faz uma requisição HTTP (n8n, Make, Zapier, APIs próprias, LLMs locais)
- script   : roda um script local da pasta agents/scripts (desligado por padrão)
- manual   : procedimento/checklist executado por uma pessoa; a "execução" só registra
- worker   : agente trabalhador do orquestrador (motor LLM híbrido Ollama/API + ferramentas do
             catálogo fechado, em loop com limite de passos); ver services/workers.py

Segredos nunca ficam no banco: a configuração guarda apenas o NOME de variáveis de
ambiente (ex.: ANTHROPIC_API_KEY) e `${NOME}` em URLs/cabeçalhos de webhooks.
"""
from __future__ import annotations

import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import timedelta
from pathlib import Path

from sqlalchemy.orm import Session

from ..config import DATA_DIR, ROOT_DIR
from ..models import Agent, AgentRun
from ..models import now as utcnow
from ..repositories import (
    AgentRepo,
    AgentRunRepo,
    ChannelRepo,
    DirectorRepo,
    NoteRepo,
    SettingRepo,
    TaskRepo,
)
from .errors import Conflict, DomainError, Invalid, NotFound
from .fmt import br_date

SCRIPTS_DIR = ROOT_DIR / "agents" / "scripts"
MAX_OUTPUT = 20000
KINDS = ["agent", "bot", "script", "automation", "integration"]
RUNNERS = ["builtin", "llm", "webhook", "script", "manual", "worker"]
BUILTIN_ACTIONS = {
    "kpi_report": "Relatório de KPIs (última Foto do Dia por escopo + produção)",
    "alerts_digest": "Resumo de avisos (bloqueados, atrasados, parados)",
    "production_digest": "Resumo da produção por etapa e plataforma",
    "backup_db": "Backup do banco de dados (SQLite) em data/backups; no PostgreSQL use o backup do provedor",
}
DEFAULT_MODEL = "claude-opus-5-5"
VARIABLES = {
    "input": "Texto informado ao executar",
    "data": "Data de hoje",
    "diretor": "Diretor que executou",
    "canal": "Nome do canal/time vinculado",
    "nicho": "Nicho do canal/time",
    "plataforma": "Plataforma vinculada",
    "plataformas": "Todas as plataformas do time",
    "itens": "Itens em produção do escopo",
    "tarefas": "Tarefas abertas do escopo",
    "avisos": "Avisos do escopo",
    "kpis": "Última Foto do Dia do escopo",
}

DEFAULT_CONFIG: dict[str, dict] = {
    "builtin": {"action": "kpi_report", "keep_backups": 10},
    "llm": {"model": DEFAULT_MODEL, "api_key_env": "ANTHROPIC_API_KEY", "effort": "medium",
            "max_tokens": 16000, "system_prompt": "", "prompt_template": "{{input}}"},
    "webhook": {"url": "", "method": "POST", "headers": {}, "body_template": "", "timeout": 30},
    "script": {"script": "", "args": "", "timeout": 120},
    "manual": {"instructions": ""},
    "worker": {"papel": "", "system_prompt": "", "ferramentas": [], "passos_execucao": [],
               "criterio_conclusao": "", "max_steps": 8, "modo": "", "modelo": "", "temperatura": None},
}

TEMPLATES = [
    {"key": "blank_llm", "name": "Agente de IA (em branco)", "kind": "agent", "runner": "llm",
     "description": "Comece do zero com um modelo Claude.", "config": {}},
    {"key": "pauta", "name": "Gerador de pautas", "kind": "agent", "runner": "llm",
     "description": "Sugere 10 ideias de conteúdo para o nicho do time, adaptadas por plataforma.",
     "output_action": "note", "output_module": "marketing",
     "config": {"system_prompt": "Você é um estrategista de conteúdo para canais e perfis digitais. "
                "Responda em português do Brasil, em tópicos curtos e acionáveis.",
                "prompt_template": "Time: {{canal}} (nicho: {{nicho}}). Plataformas: {{plataformas}}.\n"
                "Em produção agora:\n{{itens}}\n\nSugira 10 pautas novas que não repitam as atuais, "
                "indicando para qual plataforma cada uma serve melhor e um gancho de abertura.\n"
                "Observações extras: {{input}}"}},
    {"key": "roteiro", "name": "Roteirista", "kind": "agent", "runner": "llm",
     "description": "Escreve um roteiro a partir de um tema informado na execução.",
     "config": {"system_prompt": "Você é roteirista de vídeos. Escreva roteiros com gancho nos primeiros "
                "5 segundos, estrutura clara e chamada para ação. Português do Brasil.",
                "prompt_template": "Canal: {{canal}} | Nicho: {{nicho}} | Plataforma: {{plataforma}}\n"
                "Tema / briefing:\n{{input}}"}},
    {"key": "analista", "name": "Analista de KPIs", "kind": "agent", "runner": "llm",
     "description": "Lê a última Foto do Dia e os avisos e sugere 3 ações prioritárias.",
     "output_action": "task", "output_module": "data",
     "config": {"system_prompt": "Você é analista de dados de canais digitais. Seja direto e numérico.",
                "prompt_template": "Escopo: {{canal}} {{plataforma}}\nÚltima foto: {{kpis}}\n"
                "Avisos: {{avisos}}\nTarefas abertas: {{tarefas}}\n\n"
                "Aponte o que melhorou/piorou e proponha 3 ações prioritárias para esta semana."}},
    {"key": "kpi_report", "name": "Relatório de KPIs", "kind": "bot", "runner": "builtin",
     "description": "Gera um resumo dos KPIs e da produção (sem IA, roda offline).",
     "output_action": "note", "output_module": "data", "config": {"action": "kpi_report"}},
    {"key": "alerts", "name": "Vigia de avisos", "kind": "bot", "runner": "builtin",
     "description": "Resume itens bloqueados, atrasados e parados. Ótimo para rodar a cada hora.",
     "trigger": "interval", "interval_minutes": 60, "config": {"action": "alerts_digest"}},
    {"key": "backup", "name": "Backup do banco", "kind": "script", "runner": "builtin",
     "description": "Copia data/studio.db para data/backups mantendo as últimas 10 cópias.",
     "trigger": "interval", "interval_minutes": 1440, "config": {"action": "backup_db", "keep_backups": 10}},
    {"key": "webhook", "name": "Webhook (n8n / Make / Zapier)", "kind": "integration", "runner": "webhook",
     "description": "Dispara um fluxo externo enviando o contexto do time em JSON.",
     "config": {"url": "https://seu-n8n/webhook/xxxx", "method": "POST",
                "headers": {"Content-Type": "application/json"},
                "body_template": "{\"canal\": \"{{canal}}\", \"plataforma\": \"{{plataforma}}\", "
                "\"texto\": \"{{input}}\", \"data\": \"{{data}}\"}"}},
    {"key": "script", "name": "Script local (Python)", "kind": "script", "runner": "script",
     "description": "Executa um script da pasta agents/scripts (requer ALLOW_SCRIPT_AGENTS=1).",
     "config": {"script": "exemplo_ola.py", "args": "\"{{canal}}\""}},
    {"key": "worker", "name": "Agente trabalhador (Ollama/API)", "kind": "agent", "runner": "worker",
     "description": "Agente com plano, ferramentas do catálogo e loop de execução no motor LLM híbrido.",
     "config": {"papel": "Revisor de documentos",
                "system_prompt": "Você revisa documentos enviados na entrada, aponta divergências e inconsistências "
                                 "com a linha de origem e não inventa dados. Responda em português.",
                "ferramentas": ["analisar_texto", "comparar_textos", "gerar_relatorio"],
                "passos_execucao": ["Analisar a entrada", "Comparar os documentos", "Montar o relatório final"],
                "criterio_conclusao": "Relatório com todas as divergências encontradas entregue.", "max_steps": 6}},
    # Salas da esteira com IA (prompts em app/prompts/salas). Ligue cada uma a uma etapa do pipeline.
    {"key": "sala_pesquisa", "name": "Sala de Pesquisa", "kind": "agent", "runner": "llm",
     "description": "Esteira: ideias de vídeo para o canal, com as três mais fortes recomendadas.",
     "config": {"room": "pesquisa"}},
    {"key": "sala_roteiro", "name": "Sala de Roteiro", "kind": "agent", "runner": "llm",
     "description": "Esteira: roteiro longo + Short, com fontes, [VISUAL] e pontos [DIRETOR].",
     "config": {"room": "roteiro", "max_tokens": 32000}},
    {"key": "sala_embalagem", "name": "Sala de Embalagem", "kind": "agent", "runner": "llm",
     "description": "Esteira: 5 títulos, 3 conceitos de thumb e o prompt de imagem.",
     "config": {"room": "embalagem"}},
    {"key": "sala_producao", "name": "Sala de Produção (animação 2D)", "kind": "agent", "runner": "llm",
     "description": "Esteira: biblioteca de assets e lista de cenas com narração e prompts de imagem.",
     "config": {"room": "producao", "max_tokens": 32000}},
    {"key": "sala_edicao", "name": "Sala de Edição", "kind": "agent", "runner": "llm",
     "description": "Esteira: narração para gravar/TTS, timeline de edição, trilha, efeitos, exportação e legendas.",
     "config": {"room": "edicao", "max_tokens": 32000}},
    {"key": "sala_revisao", "name": "Sala de Revisão", "kind": "agent", "runner": "llm",
     "description": "Esteira: checagem de fatos, promessa do título, riscos de publicação e roteiro de conferência.",
     "config": {"room": "revisao", "max_tokens": 16000}},
    {"key": "sala_publicacao", "name": "Sala de Publicação", "kind": "agent", "runner": "llm",
     "description": "Esteira: descrição, capítulos, tags, legenda do Short e checklist final.",
     "config": {"room": "publicacao"}},
    {"key": "checklist", "name": "Procedimento manual / checklist", "kind": "automation", "runner": "manual",
     "description": "Documente um processo e registre cada vez que ele for feito.",
     "config": {"instructions": "1. ...\n2. ...\n3. ..."}},
]


# ---------------------------------------------------------------- utilidades
def _cfg(agent: Agent) -> dict:
    try:
        data = json.loads(agent.config or "{}")
    except json.JSONDecodeError:
        data = {}
    return {**DEFAULT_CONFIG.get(agent.runner, {}), **data}


WEBHOOK_ENV_PREFIX = "WEBHOOK_"


def webhook_env_allowed(name: str) -> bool:
    """Variáveis que um webhook pode usar: as que começam com WEBHOOK_ ou as listadas em WEBHOOK_ENV_ALLOW.

    Sem esta lista, qualquer diretor poderia montar um webhook que envia STUDIO_SECRET (forja o login
    de todos), DATABASE_URL (senha do banco) ou as chaves de IA para um endereço dele.
    """
    extras = {n.strip() for n in os.getenv("WEBHOOK_ENV_ALLOW", "").split(",") if n.strip()}
    return name.startswith(WEBHOOK_ENV_PREFIX) or name in extras


def _env(text: str) -> str:
    """Substitui ${NOME} por variáveis de ambiente permitidas (segredos ficam fora do banco)."""
    def troca(m: re.Match) -> str:
        name = m.group(1)
        if not webhook_env_allowed(name):
            raise Invalid(f"Variável ${{{name}}} não liberada para webhooks. Use um nome que comece com "
                          f"{WEBHOOK_ENV_PREFIX} ou inclua-a em WEBHOOK_ENV_ALLOW no .env.")
        return os.getenv(name, "")
    return re.sub(r"\$\{([A-Z0-9_]+)\}", troca, text or "")


def render(template: str, ctx: dict) -> str:
    return re.sub(r"\{\{\s*(\w+)\s*\}\}", lambda m: str(ctx.get(m.group(1), m.group(0))), template or "")


def _json_safe_ctx(ctx: dict) -> dict:
    """Escapa valores para caberem dentro de strings JSON em body_template."""
    return {k: json.dumps(str(v), ensure_ascii=False)[1:-1] for k, v in ctx.items()}


def to_out(session: Session, a: Agent) -> dict:
    from ..repositories import PlatformRepo
    from . import platforms as platforms_svc

    ch = ChannelRepo(session).get(a.channel_id) if a.channel_id else None
    pl = PlatformRepo(session).get(a.platform_id) if a.platform_id else None
    return {
        "id": a.id, "name": a.name, "description": a.description, "kind": a.kind, "runner": a.runner,
        "status": a.status, "config": _cfg(a), "trigger": a.trigger, "interval_minutes": a.interval_minutes,
        "output_action": a.output_action, "output_module": a.output_module,
        "tags": [t for t in a.tags.split(",") if t], "director_id": a.director_id,
        "channel_id": a.channel_id, "channel_name": ch.name if ch else None,
        "platform_id": a.platform_id, "platform_label": platforms_svc.label(pl) if pl else None,
        "last_run_at": a.last_run_at, "last_status": a.last_status,
        "next_run_at": _next_run(a), "created_at": a.created_at, "updated_at": a.updated_at,
    }


def _next_run(a: Agent):
    if a.status != "active" or a.trigger != "interval" or not a.interval_minutes:
        return None
    return (a.last_run_at or a.created_at) + timedelta(minutes=a.interval_minutes)


def get(session: Session, agent_id: int) -> Agent:
    a = AgentRepo(session).get(agent_id)
    if not a:
        raise NotFound("Agente não encontrado")
    return a


# ---------------------------------------------------------------- CRUD
def _normalize(session: Session, data: dict, current: Agent | None = None) -> dict:
    runner = data.get("runner") or (current.runner if current else "manual")
    if runner not in RUNNERS:
        raise Invalid("Tipo de execução inválido")
    if "config" in data and data["config"] is not None:
        cfg = data["config"]
        if not isinstance(cfg, dict):
            raise Invalid("Configuração deve ser um objeto JSON")
        if runner == "builtin" and cfg.get("action") and cfg["action"] not in BUILTIN_ACTIONS:
            raise Invalid("Ação interna desconhecida")
        if runner == "worker":
            _validate_worker_cfg(cfg)
        if runner == "webhook" and isinstance(cfg.get("headers"), str):
            try:
                cfg["headers"] = json.loads(cfg["headers"] or "{}")
            except json.JSONDecodeError as e:
                raise Invalid("Cabeçalhos do webhook devem ser JSON válido") from e
        data["config"] = json.dumps({**DEFAULT_CONFIG[runner], **cfg}, ensure_ascii=False)
    if "tags" in data and isinstance(data["tags"], list):
        data["tags"] = ",".join(t.strip().lower() for t in data["tags"] if t.strip())
    if data.get("trigger") == "interval" and not (data.get("interval_minutes") or (current and current.interval_minutes)):
        raise Invalid("Informe o intervalo em minutos para execução automática")
    if data.get("interval_minutes") is not None and data["interval_minutes"] < 1:
        raise Invalid("Intervalo mínimo: 1 minuto")
    if data.get("platform_id"):
        from . import platforms as platforms_svc

        p = platforms_svc.get(session, data["platform_id"])
        data["channel_id"] = data.get("channel_id") or p.channel_id
        if data["channel_id"] != p.channel_id:
            raise Invalid("A plataforma não pertence ao canal/time escolhido")
    if data.get("channel_id") and not ChannelRepo(session).get(data["channel_id"]):
        raise Invalid("Canal/time inválido")
    return data


def _validate_worker_cfg(cfg: dict) -> None:
    """Validação leve ao salvar (rascunhos podem estar incompletos; a completa ocorre ao executar)."""
    from . import workers

    cfg["ferramentas"] = workers.parse_tools(cfg.get("ferramentas"))
    unknown = [t for t in cfg["ferramentas"] if t not in workers.REGISTRY.names()]
    if unknown:
        raise Invalid(f"Ferramentas fora do catálogo: {', '.join(unknown)}")
    if isinstance(cfg.get("passos_execucao"), str):
        cfg["passos_execucao"] = workers._lines(cfg["passos_execucao"])
    try:
        steps = int(cfg.get("max_steps") or 8)
    except (TypeError, ValueError) as e:
        raise Invalid("Máximo de passos deve ser um número") from e
    if not 1 <= steps <= workers.MAX_STEPS_LIMIT:
        raise Invalid(f"Máximo de passos entre 1 e {workers.MAX_STEPS_LIMIT}")
    cfg["max_steps"] = steps
    if cfg.get("modo") not in (None, "", "local", "api"):
        raise Invalid("Modo do motor deve ser vazio (padrão), 'local' ou 'api'")
    if cfg.get("temperatura") in ("", None):
        cfg["temperatura"] = None
    else:
        try:
            cfg["temperatura"] = float(cfg["temperatura"])
        except (TypeError, ValueError) as e:
            raise Invalid("Temperatura deve ser um número") from e


def list_agents(session: Session, kind: str | None = None, status: str | None = None,
                channel_id: int | None = None, q: str | None = None) -> list[dict]:
    rows = AgentRepo(session).list(
        Agent.kind == kind if kind else None,
        Agent.status == status if status else None,
        Agent.channel_id == channel_id if channel_id else None,
        order_by=[Agent.status, Agent.name],
    )
    if q:
        ql = q.lower()
        rows = [a for a in rows if ql in a.name.lower() or ql in a.description.lower() or ql in a.tags]
    return [to_out(session, a) for a in rows]


def create(session: Session, data: dict, director_id: int | None) -> dict:
    data = _normalize(session, {"config": {}, **data})
    data.setdefault("director_id", director_id)
    a = AgentRepo(session).create(**data)
    session.commit()
    return to_out(session, a)


def create_from_template(session: Session, key: str, director_id: int | None, overrides: dict | None = None) -> dict:
    tpl = next((t for t in TEMPLATES if t["key"] == key), None)
    if not tpl:
        raise NotFound("Modelo não encontrado")
    data = {k: v for k, v in tpl.items() if k != "key"}
    data["config"] = dict(tpl.get("config", {}))
    data["status"] = "draft"
    data.update({k: v for k, v in (overrides or {}).items() if v is not None})
    return create(session, data, director_id)


def update(session: Session, agent_id: int, data: dict, fields_set: set[str]) -> dict:
    a = get(session, agent_id)
    changes = {k: v for k, v in data.items() if k in fields_set}
    if "runner" in changes and changes["runner"] != a.runner and "config" not in changes:
        changes["config"] = {}
    if "config" in changes and changes["config"] is not None:
        runner = changes.get("runner") or a.runner
        base = _cfg(a) if runner == a.runner else {}
        changes["config"] = {**base, **changes["config"]}
    changes = _normalize(session, changes, a)
    for k in ("name", "kind", "runner", "status", "trigger", "output_action", "output_module"):
        if k in changes and changes[k] is None:
            changes.pop(k)
    changes["updated_at"] = utcnow()
    AgentRepo(session).update(a, **changes)
    session.commit()
    return to_out(session, a)


def duplicate(session: Session, agent_id: int, director_id: int | None) -> dict:
    a = get(session, agent_id)
    copy = AgentRepo(session).create(
        name=f"{a.name} (cópia)"[:80], description=a.description, kind=a.kind, runner=a.runner,
        status="draft", config=a.config, trigger=a.trigger, interval_minutes=a.interval_minutes,
        output_action=a.output_action, output_module=a.output_module, tags=a.tags,
        director_id=director_id or a.director_id, channel_id=a.channel_id, platform_id=a.platform_id,
    )
    session.commit()
    return to_out(session, copy)


def delete(session: Session, agent_id: int) -> None:
    from sqlalchemy import update as sql_update

    from ..models import PipelineStage

    a = get(session, agent_id)
    # Bancos migrados não têm a FK de pipeline_stages.agent_id: a etapa volta a ser manual.
    session.execute(sql_update(PipelineStage).where(PipelineStage.agent_id == a.id).values(agent_id=None))
    AgentRepo(session).delete(a)
    session.commit()


# ---------------------------------------------------------------- execuções
def run_to_out(session: Session, r: AgentRun, names: dict[int, str] | None = None) -> dict:
    if names is None:
        a = AgentRepo(session).get(r.agent_id)
        names = {r.agent_id: a.name if a else "?"}
    return {
        "id": r.id, "agent_id": r.agent_id, "agent_name": names.get(r.agent_id, "?"), "status": r.status,
        "trigger": r.trigger, "input": r.input, "output": r.output, "error": r.error,
        "director_id": r.director_id, "started_at": r.started_at, "finished_at": r.finished_at,
        "duration_ms": r.duration_ms, "steps": _steps(r),
    }


def _steps(r: AgentRun) -> list:
    try:
        return json.loads(r.steps or "[]")
    except json.JSONDecodeError:
        return []


def list_runs(session: Session, agent_id: int | None = None, limit: int = 30) -> list[dict]:
    rows = AgentRunRepo(session).list(
        AgentRun.agent_id == agent_id if agent_id else None,
        order_by=[AgentRun.started_at.desc(), AgentRun.id.desc()],
    )[: max(1, min(limit, 200))]
    names = {a.id: a.name for a in AgentRepo(session).list()}
    return [run_to_out(session, r, names) for r in rows]


def clear_runs(session: Session, agent_id: int) -> None:
    get(session, agent_id)
    for r in AgentRunRepo(session).list(AgentRun.agent_id == agent_id):
        session.delete(r)
    session.commit()


def build_context(session: Session, agent: Agent, input_text: str, director_id: int | None) -> dict:
    from datetime import date

    from ..models import Snapshot
    from ..repositories import PlatformRepo, SnapshotRepo
    from . import alerts as alerts_svc
    from . import kpis as kpis_svc
    from . import platforms as platforms_svc
    from . import production as production_svc
    from . import tasks as tasks_svc

    d = DirectorRepo(session).get(director_id) if director_id else None
    ch = ChannelRepo(session).get(agent.channel_id) if agent.channel_id else None
    pl = PlatformRepo(session).get(agent.platform_id) if agent.platform_id else None
    ctx = {"input": input_text or "", "data": date.today().strftime("%d/%m/%Y"),
           "diretor": d.name if d else "", "canal": ch.name if ch else "operação inteira",
           "nicho": ch.niche if ch else "", "plataforma": platforms_svc.label(pl) if pl else "",
           "plataformas": ""}
    if ch:
        ctx["plataformas"] = ", ".join(platforms_svc.label(p) for p in platforms_svc.list_for(session, ch.id))
    items = production_svc.list_items(session, channel_id=ch.id if ch else None)
    if pl:
        items = [i for i in items if i["platform_id"] == pl.id]
    ctx["itens"] = "\n".join(f"- {i['title']} (prazo {br_date(i['due_date'])})" for i in items[:30]) or "(nenhum)"
    tasks = tasks_svc.list_tasks(session, channel_id=ch.id if ch else None, status="open")
    if pl:
        tasks = [t for t in tasks if t["platform_id"] == pl.id]
    ctx["tarefas"] = "\n".join(f"- {t['title']}" for t in tasks[:30]) or "(nenhuma)"
    alerts = alerts_svc.all_alerts(session, channel_id=ch.id if ch else None)
    if pl:
        alerts = [a for a in alerts if a.get("platform_id") in (None, pl.id)]
    ctx["avisos"] = "\n".join(f"- [{a['level']}] {a.get('title', '')}: {a['message']}" for a in alerts[:30]) or "(nenhum)"
    key = (f"channel:{ch.id}:platform:{pl.id}" if pl else f"channel:{ch.id}") if ch else "global"
    snaps = SnapshotRepo(session).list(Snapshot.scope_key == key, order_by=Snapshot.date.desc())
    if snaps:
        s = kpis_svc.to_out(session, snaps[0])
        ctx["kpis"] = f"{br_date(s['date'])}: " + ", ".join(f"{k}={v}" for k, v in s["values"].items())
    else:
        ctx["kpis"] = "(sem Foto do Dia registrada)"
    return ctx


def execute(session: Session, agent_id: int, input_text: str = "", director_id: int | None = None,
            trigger: str = "manual") -> dict:
    a = get(session, agent_id)
    if trigger == "interval" and a.status != "active":
        raise Conflict("Agente não está ativo")
    run = AgentRunRepo(session).create(agent_id=a.id, status="running", trigger=trigger,
                                       input=(input_text or "")[:MAX_OUTPUT], director_id=director_id)
    a.last_run_at, a.last_status = utcnow(), "running"
    session.commit()
    t0 = time.monotonic()
    steps: list[dict] = []
    try:
        ctx = build_context(session, a, input_text, director_id)
        ctx["_steps"] = steps
        output = RUNNERS_IMPL[a.runner](session, a, _cfg(a), ctx)
        run.status, run.output = "success", (output or "")[:MAX_OUTPUT]
        _apply_output(session, a, run.output, director_id)
    except Exception as e:  # noqa: BLE001 - qualquer falha vira registro de erro
        session.rollback()
        run = AgentRunRepo(session).get(run.id)
        a = get(session, agent_id)
        msg = e.message if isinstance(e, DomainError) else f"{type(e).__name__}: {e}"
        run.status, run.error = "error", msg[:MAX_OUTPUT]
    if steps:
        run.steps = json.dumps(steps, ensure_ascii=False, default=str)[:200000]
    run.finished_at = utcnow()
    run.duration_ms = int((time.monotonic() - t0) * 1000)
    a.last_status = run.status
    _trim_runs(session, a.id)
    session.commit()
    if run.status == "error":
        from . import notifications as notif_svc

        when = "agendada" if trigger == "interval" else "manual"
        notif_svc.emit(session, "agent_failed", f'O agente "{a.name}" falhou (execução {when})', actor=director_id,
                       channel_id=a.channel_id, to=a.director_id, body=(run.error or "")[:300],
                       link=f"#/ai/{a.id}", ref=f"agent:{a.id}:failed")
    return run_to_out(session, run, {a.id: a.name})


def _trim_runs(session: Session, agent_id: int, keep: int = 200) -> None:
    rows = AgentRunRepo(session).list(AgentRun.agent_id == agent_id, order_by=AgentRun.id.desc())
    for r in rows[keep:]:
        session.delete(r)


def _apply_output(session: Session, a: Agent, output: str, director_id: int | None) -> None:
    if not output.strip() or a.output_action == "none":
        return
    if a.output_action == "note":
        NoteRepo(session).create(module=a.output_module or "ops", director_id=director_id or a.director_id,
                                 content=f"🤖 {a.name}:\n{output}"[:4000])
    elif a.output_action == "task":
        first = next((ln.strip(" -#*") for ln in output.splitlines() if ln.strip()), a.name)
        TaskRepo(session).create(title=f"[{a.name}] {first}"[:160], description=output,
                                 module=a.output_module or "ops", director_id=a.director_id,
                                 channel_id=a.channel_id, platform_id=a.platform_id)


# ---------------------------------------------------------------- runners
def _run_manual(session, a, cfg, ctx) -> str:
    return f"Procedimento registrado como executado em {ctx['data']} por {ctx['diretor'] or '—'}." + (
        f"\nObservações: {ctx['input']}" if ctx["input"] else "")


def _run_builtin(session, a, cfg, ctx) -> str:
    action = cfg.get("action")
    if action == "kpi_report":
        from . import kpis as kpis_svc

        ov = kpis_svc.overview(session)
        p = ov["production"]
        lines = [f"RELATÓRIO DE KPIs — {ctx['data']}",
                 (f"Canais ativos: {p['channels_active']}/{p['channels_total']} · Em produção: {p['items_active']} "
                  f"(bloqueados {p['items_blocked']}) · Publicados 30d: {p['items_done_30d']}"),
                 f"Tarefas abertas: {p['tasks_open']} · Concluídas 30d: {p['tasks_done_30d']}", "",
                 "XP 30 dias: " + (", ".join(f"{k}: {v}" for k, v in ov["xp_30d"].items()) or "—"), "",
                 "Última Foto do Dia por escopo:"]
        for s in ov["latest_snapshots"]:
            vals = ", ".join(f"{k}={v:g}" + (f" ({s['deltas'][k]:+g})" if k in s["deltas"] else "")
                             for k, v in s["values"].items())
            lines.append(f"- {s['scope_label']} [{br_date(s['date'])}]: {vals}")
        if not ov["latest_snapshots"]:
            lines.append("- (nenhuma registrada)")
        return "\n".join(lines)
    if action == "alerts_digest":
        return f"AVISOS — {ctx['canal']} {ctx['plataforma']}".strip() + "\n" + ctx["avisos"]
    if action == "production_digest":
        from . import production as production_svc

        if not a.channel_id:
            chans = ChannelRepo(session).list()
        else:
            chans = [ChannelRepo(session).get(a.channel_id)]
        out = [f"PRODUÇÃO — {ctx['data']}"]
        for ch in chans:
            b = production_svc.board(session, ch.id)
            out.append(f"\n{ch.name}:")
            for col in b["columns"]:
                if col["items"]:
                    out.append(f"  {col['stage']['name']}: " + "; ".join(i["title"] for i in col["items"]))
        return "\n".join(out)
    if action == "backup_db":
        from ..config import settings

        url = settings.database_url
        if not url.startswith("sqlite:///") or ":memory:" in url:
            raise Invalid("Backup automático disponível apenas para SQLite em arquivo. No PostgreSQL "
                          "(ex.: Supabase) use os backups do provedor ou pg_dump.")
        src = Path(url.replace("sqlite:///", "", 1))
        dest_dir = DATA_DIR / "backups"
        dest_dir.mkdir(parents=True, exist_ok=True)
        dest = dest_dir / f"studio-{utcnow().strftime('%Y%m%d-%H%M%S')}.db"
        import sqlite3

        with sqlite3.connect(src) as s_conn, sqlite3.connect(dest) as d_conn:
            s_conn.backup(d_conn)  # cópia consistente mesmo com o app rodando
        keep = int(cfg.get("keep_backups") or 10)
        olds = sorted(dest_dir.glob("studio-*.db"))[:-keep]
        for f in olds:
            f.unlink(missing_ok=True)
        return f"Backup salvo em {dest.relative_to(ROOT_DIR)} ({dest.stat().st_size // 1024} KB). Removidos: {len(olds)}."
    raise Invalid(f"Ação interna desconhecida: {action}")


def claude_call(cfg: dict, params: dict):
    """Chama a API da Anthropic com a credencial do agente e traduz os erros para o diretor.

    `cfg` é a configuração do runner llm (modelo, variável da chave, effort, fallbacks);
    `params` traz messages/system/tools. Devolve a resposta do SDK (já sem recusa)."""
    try:
        import anthropic
    except ImportError as e:  # pragma: no cover
        raise Invalid("Pacote 'anthropic' não instalado (pip install anthropic)") from e
    env_name = (cfg.get("api_key_env") or "").strip()
    key = os.getenv(env_name) if env_name else None
    # Sem a variável, o SDK ainda resolve credenciais sozinho (ANTHROPIC_API_KEY, `ant auth login`...).
    client = anthropic.Anthropic(api_key=key) if key else anthropic.Anthropic()
    model = cfg.get("model") or DEFAULT_MODEL
    params = {"model": model, "max_tokens": int(cfg.get("max_tokens") or 16000), **params}
    if cfg.get("effort"):
        params["output_config"] = {"effort": cfg["effort"]}
    try:
        if cfg.get("fallbacks", True):
            # Se o modelo recusar por política, a API refaz a chamada num modelo de reserva.
            resp = client.beta.messages.create(betas=["server-side-fallback-2026-07-01"], fallbacks="default", **params)
        else:
            resp = client.messages.create(**params)
    except TypeError as e:
        # sem chave e sem login: o SDK não encontra credencial antes de chamar a API
        if "authentication" not in str(e).lower():
            raise
        raise Invalid(f"Nenhuma credencial encontrada. Defina a variável {env_name or 'ANTHROPIC_API_KEY'} "
                      "ou rode `ant auth login` neste computador e reinicie o Studio.") from e
    except anthropic.AuthenticationError as e:
        raise Invalid(f"Credencial recusada. Defina a variável {env_name or 'ANTHROPIC_API_KEY'} ou rode `ant auth login`.") from e
    except anthropic.NotFoundError as e:
        raise Invalid(f"Modelo não encontrado: {model}") from e
    except anthropic.RateLimitError as e:
        raise Invalid("Limite de uso da API atingido; tente mais tarde.") from e
    except anthropic.APIConnectionError as e:
        raise Invalid("Sem conexão com a API da Anthropic.") from e
    if resp.stop_reason == "refusal":
        detail = getattr(resp, "stop_details", None)
        raise Invalid(f"O modelo recusou o pedido ({getattr(detail, 'category', None) or 'sem categoria'}).")
    return resp


def _run_llm(session, a, cfg, ctx) -> str:
    prompt = render(cfg.get("prompt_template") or "{{input}}", ctx).strip()
    if not prompt:
        raise Invalid("O prompt ficou vazio: preencha o modelo de prompt ou o texto de entrada")
    params: dict = {"messages": [{"role": "user", "content": prompt}]}
    system = render(cfg.get("system_prompt") or "", ctx).strip()
    if system:
        params["system"] = system
    resp = claude_call(cfg, params)
    text = "\n".join(b.text for b in resp.content if getattr(b, "type", "") == "text").strip()
    if resp.stop_reason == "max_tokens":
        text += "\n\n[resposta cortada: aumente max_tokens]"
    return text


def _run_webhook(session, a, cfg, ctx) -> str:
    url = _env(cfg.get("url", "")).strip()
    if not re.match(r"^https?://", url):
        raise Invalid("URL do webhook inválida (use http:// ou https://)")
    method = (cfg.get("method") or "POST").upper()
    headers = {str(k): _env(str(v)) for k, v in (cfg.get("headers") or {}).items()}
    body = None
    if method not in ("GET", "DELETE"):
        tpl = cfg.get("body_template") or ""
        if tpl.strip():
            raw = render(tpl, _json_safe_ctx(ctx))
        else:
            raw = json.dumps({"agent": a.name, **ctx}, ensure_ascii=False)
            headers.setdefault("Content-Type", "application/json")
        body = raw.encode("utf-8")
    headers.setdefault("User-Agent", "Studio16-Agent/1.0")
    req = urllib.request.Request(url, data=body, method=method, headers=headers)
    from .netguard import safe_urlopen

    try:
        with safe_urlopen(req, timeout=float(cfg.get("timeout") or 30)) as resp:
            text = resp.read(MAX_OUTPUT).decode("utf-8", "replace")
            return f"HTTP {resp.status}\n{text}"
    except urllib.error.HTTPError as e:
        raise Invalid(f"HTTP {e.code}: {e.read(2000).decode('utf-8', 'replace')}") from e
    except urllib.error.URLError as e:
        raise Invalid(f"Falha de conexão: {e.reason}") from e


def scripts_enabled() -> bool:
    return os.getenv("ALLOW_SCRIPT_AGENTS", "0") == "1"


def list_scripts() -> list[str]:
    if not SCRIPTS_DIR.exists():
        return []
    return sorted(p.name for p in SCRIPTS_DIR.iterdir() if p.is_file() and not p.name.startswith((".", "_")))


def _run_script(session, a, cfg, ctx) -> str:
    if not scripts_enabled():
        raise Invalid("Execução de scripts desligada. Inicie com ALLOW_SCRIPT_AGENTS=1 para permitir.")
    name = (cfg.get("script") or "").strip()
    path = (SCRIPTS_DIR / name).resolve()
    if not name or SCRIPTS_DIR.resolve() not in path.parents or not path.is_file():
        raise Invalid(f"Script não encontrado em agents/scripts: {name or '(vazio)'}")
    args = shlex.split(render(cfg.get("args") or "", ctx), posix=os.name != "nt")
    if path.suffix == ".py":
        cmd = [sys.executable, str(path), *args]
    elif path.suffix in (".bat", ".cmd") and os.name == "nt":
        cmd = ["cmd", "/c", str(path), *args]
    elif path.suffix == ".ps1":
        cmd = [shutil.which("powershell") or "pwsh", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(path), *args]
    else:
        cmd = [str(path), *args]
    env = {**os.environ, "STUDIO_INPUT": ctx["input"], "STUDIO_CONTEXT": json.dumps(ctx, ensure_ascii=False)}
    proc = subprocess.run(cmd, input=ctx["input"], capture_output=True, text=True, cwd=str(SCRIPTS_DIR),
                          timeout=float(cfg.get("timeout") or 120), env=env, check=False)
    out = (proc.stdout or "") + (f"\n[stderr]\n{proc.stderr}" if proc.stderr else "")
    if proc.returncode != 0:
        raise Invalid(f"Script terminou com código {proc.returncode}\n{out}")
    return out.strip()


def _run_worker(session: Session, a: Agent, cfg: dict, ctx: dict) -> str:
    from . import workers

    data = {k: v for k, v in ctx.items() if not k.startswith("_")}
    return workers.run_worker(session, cfg, a.name, ctx.get("input", ""), data, ctx["_steps"])


RUNNERS_IMPL = {"manual": _run_manual, "builtin": _run_builtin, "llm": _run_llm,
                "webhook": _run_webhook, "script": _run_script, "worker": _run_worker}


# ---------------------------------------------------------------- conexões / agendador
def environment(session: Session) -> dict:
    names = {"ANTHROPIC_API_KEY"}
    for a in AgentRepo(session).list():
        cfg = _cfg(a)
        if cfg.get("api_key_env"):
            names.add(cfg["api_key_env"])
        for text in [cfg.get("url", ""), *map(str, (cfg.get("headers") or {}).values())]:
            names.update(re.findall(r"\$\{([A-Z0-9_]+)\}", text))
    try:
        import anthropic  # noqa: F401

        sdk = True
    except ImportError:  # pragma: no cover
        sdk = False
    return {
        "env": [{"name": n, "set": bool(os.getenv(n))} for n in sorted(names)],
        "anthropic_sdk": sdk,
        "scripts_enabled": scripts_enabled(),
        "scripts": list_scripts(),
        "scheduler": os.getenv("AGENT_SCHEDULER", "1") == "1",
        "builtin_actions": BUILTIN_ACTIONS,
        "variables": VARIABLES,
        "default_model": DEFAULT_MODEL,
    }


def due_agents(session: Session) -> list[int]:
    now = utcnow()
    out = []
    for a in AgentRepo(session).list(Agent.status == "active", Agent.trigger == "interval"):
        nxt = _next_run(a)
        if nxt and nxt <= now and a.last_status != "running":
            out.append(a.id)
    return out


def stats(session: Session) -> dict:
    since = utcnow() - timedelta(hours=24)
    agents = AgentRepo(session).list()
    runs = AgentRunRepo(session).list(AgentRun.started_at >= since)
    return {
        "total": len(agents),
        "active": sum(1 for a in agents if a.status == "active"),
        "scheduled": sum(1 for a in agents if a.status == "active" and a.trigger == "interval"),
        "runs_24h": len(runs),
        "errors_24h": sum(1 for r in runs if r.status == "error"),
    }


def seed_examples(session: Session, demo: bool) -> None:
    """Na primeira execução com dados de exemplo, cria dois agentes prontos para testar."""
    flag = SettingRepo(session).get("agents_seeded")
    if flag:
        return
    if demo and not AgentRepo(session).count():
        create_from_template(session, "kpi_report", None, {"status": "active"})
        create_from_template(session, "pauta", None, {"channel_id": (ChannelRepo(session).first() or Agent()).id})
    SettingRepo(session).create(key="agents_seeded", value="1")
    session.commit()

