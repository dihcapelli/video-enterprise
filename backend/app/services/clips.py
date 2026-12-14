"""Cortes: um vídeo longo vira Shorts, Reels e TikToks, cada um como item filho na produção.

A IA (sala `cortes`) lê o roteiro aprovado do longo e o briefing do canal e propõe os cortes.
Motores, nesta ordem no modo automático: API do Claude (com chave) > Motor LLM (Groq, Ollama...)
> manual (o Studio monta o prompt e o diretor cola a resposta do claude.ai).
Os diretores revisam e só então os cortes viram itens: formato short, plataforma escolhida, roteiro
no briefing, data "Publicar em" e começando na etapa seguinte ao Roteiro.
"""
from __future__ import annotations

import json
import os
from datetime import date

from sqlalchemy.orm import Session

from ..models import ProductionItem
from ..repositories import ChannelRepo, ItemRepo
from . import agents as agents_svc
from . import llm_provider, stage_ai
from . import pipelines as pipelines_svc
from . import platforms as platforms_svc
from . import production as production_svc
from .errors import Conflict, DomainError, Invalid, NotFound

MAX_CLIPS = 5
DURATIONS = (30, 45, 60, 90)
FIELDS = ("titulo", "gancho", "roteiro", "trecho_origem", "texto_na_tela", "chamada_para_o_longo")
FIELD_MAX = {"titulo": 160, "gancho": 300, "roteiro": 4000, "trecho_origem": 300, "texto_na_tela": 200,
             "chamada_para_o_longo": 300}
JSON_ONLY = ("Responda APENAS com um único objeto JSON com os campos descritos em \"Campos de `entregar`\". "
             "Nada de texto antes ou depois.")


def _item(session: Session, item_id: int) -> ProductionItem:
    it = ItemRepo(session).get(item_id)
    if not it:
        raise NotFound("Item não encontrado")
    return it


def script_of(session: Session, it: ProductionItem) -> dict:
    """O roteiro aprovado na esteira (sala roteiro); vazio se ainda não houver."""
    r = stage_ai.approved_by_room(session, it.id).get("roteiro") or {}
    return r if (r.get("roteiro_longo") or r.get("roteiro_short")) else {}


def engines(session: Session) -> dict:
    cfg = llm_provider.get_config(session)
    llm_ok = llm_provider._configured(cfg, cfg["mode"]) or (cfg["fallback"] and llm_provider._configured(
        cfg, "api" if cfg["mode"] == "local" else "local"))
    model = cfg["api_model"] if cfg["mode"] == "api" else cfg["local_model"]
    return {"claude": bool(os.getenv("ANTHROPIC_API_KEY")), "llm": bool(llm_ok),
            "llm_label": f"Motor LLM ({'API' if cfg['mode'] == 'api' else 'local'} · {model})"}


def setup(session: Session, item_id: int) -> dict:
    it = _item(session, item_id)
    sc = script_of(session, it)
    pfs = platforms_svc.list_for(session, it.channel_id)
    return {"item_id": it.id, "title": it.title, "has_script": bool(sc), "clips": production_svc.clip_info(session, [it])[0].get(it.id, 0),
            "platforms": [{"id": p.id, "label": platforms_svc.label(p), "platform": p.platform} for p in pfs],
            "engines": engines(session), "max": MAX_CLIPS, "durations": list(DURATIONS),
            "start_stage": (start_stage(session, it) or {}).get("name", "")}


def _check_opts(session: Session, it: ProductionItem, opts: dict) -> dict:
    n = int(opts.get("quantidade") or 3)
    if not 1 <= n <= MAX_CLIPS:
        raise Invalid(f"Escolha de 1 a {MAX_CLIPS} cortes.")
    dur = int(opts.get("duracao_s") or 60)
    if dur not in DURATIONS:
        raise Invalid("Duração inválida.")
    pids = [int(p) for p in opts.get("platform_ids") or []]
    pfs = {p.id: p for p in platforms_svc.list_for(session, it.channel_id)}
    if any(p not in pfs for p in pids):
        raise Invalid("Plataforma não pertence ao time.")
    return {"quantidade": n, "duracao_s": dur, "plataformas": [platforms_svc.label(pfs[p]) for p in pids] or ["Shorts / Reels / TikTok"]}


def build_input(session: Session, it: ProductionItem, opts: dict) -> dict:
    ch = ChannelRepo(session).get(it.channel_id)
    b = stage_ai.parse_briefing(ch.briefing)
    sc = script_of(session, it)
    return {
        "canal": {"nome": ch.name, "nicho": ch.niche, "tema": b.get("tema", ""), "idioma": b.get("idioma") or "pt-BR",
                  "tom_de_voz": b.get("tom_de_voz", ""), "estilo_visual": b.get("estilo_visual", ""),
                  "publico": b.get("publico", "")},
        "video": {"titulo": it.title, "formato": it.format or "", "angulo_autoral": sc.get("angulo_autoral", ""),
                  "fato_surpreendente": sc.get("fato_surpreendente", ""),
                  "roteiro_longo": sc.get("roteiro_longo") or "", "roteiro_short_existente": sc.get("roteiro_short") or "",
                  "pauta": it.description or it.title, "tem_roteiro_aprovado": bool(sc)},
        "pedido": _check_opts(session, it, opts),
    }


def system_prompt() -> str:
    return f"{stage_ai.prompt_file('cortes')}\n\n{stage_ai.prompt_file('_comum')}"


def _data_block(entrada: dict) -> str:
    return "# DADOS DE ENTRADA\n\n```json\n" + json.dumps(entrada, ensure_ascii=False, indent=2, default=str) + "\n```"


def manual_prompt(session: Session, item_id: int, opts: dict) -> dict:
    entrada = build_input(session, _item(session, item_id), opts)
    return {"text": f"{system_prompt()}\n\n{stage_ai.MANUAL_INSTRUCTION}\n\n---\n\n{_data_block(entrada)}"}


def normalize(obj: dict, n: int | None = None) -> list[dict]:
    raw = obj.get("cortes") if isinstance(obj, dict) else None
    if not isinstance(raw, list) or not raw:
        raise Invalid('A resposta não trouxe a lista "cortes".')
    out = []
    for c in raw:
        if not isinstance(c, dict):
            continue
        row = {k: str(c.get(k) or "").strip()[:FIELD_MAX[k]] for k in FIELDS}
        if row["titulo"] and row["roteiro"]:
            out.append(row)
    if not out:
        raise Invalid("Nenhum corte com título e roteiro na resposta.")
    return out[: n or MAX_CLIPS]


def generate(session: Session, item_id: int, opts: dict, engine: str = "auto") -> dict:
    it = _item(session, item_id)
    entrada = build_input(session, it, opts)
    n = entrada["pedido"]["quantidade"]
    eng = engines(session)
    order = {"auto": ["claude", "llm"], "claude": ["claude"], "llm": ["llm"]}.get(engine)
    if order is None:
        raise Invalid("Motor inválido.")
    errors = []
    for name in order:
        if not eng[name]:
            continue
        try:
            if name == "claude":
                resp = agents_svc.claude_call({"max_tokens": 8000}, {
                    "system": system_prompt(),
                    "messages": [{"role": "user", "content": _data_block(entrada)}],
                    "tools": [stage_ai.ENTREGAR_TOOL], "tool_choice": {"type": "tool", "name": "entregar"}})
                block = next((b for b in resp.content if getattr(b, "type", "") == "tool_use"), None)
                if not block or not isinstance(block.input, dict):
                    raise Invalid("O Claude não usou a ferramenta entregar.")
                return {"engine": "claude", "cortes": normalize(block.input, n)}
            res = llm_provider.chat(session, [
                {"role": "system", "content": f"{system_prompt()}\n\n{JSON_ONLY}"},
                {"role": "user", "content": _data_block(entrada)}], json_mode=True, max_tokens=4000)
            try:
                obj = llm_provider.extract_json(res.text)
            except ValueError as e:
                raise Invalid(f"O modelo não devolveu um JSON válido ({e}).") from e
            return {"engine": "llm", "model": res.model, "cortes": normalize(obj, n)}
        except DomainError as e:
            errors.append(f"{'Claude' if name == 'claude' else 'Motor LLM'}: {e.message}")
    if errors:
        raise Conflict("Não consegui gerar os cortes. " + " · ".join(errors) + " Use o modo manual (copiar/colar).")
    raise Conflict("Nenhum motor de IA configurado. Use o modo manual (copiar o prompt e colar a resposta do claude.ai), "
                   "ou configure o Motor LLM em TI & IA.")


def parse_pasted(text: str, n: int | None = None) -> list[dict]:
    return normalize(stage_ai.parse_pasted(text), n)


def start_stage(session: Session, it: ProductionItem) -> dict | None:
    """A etapa seguinte ao Roteiro no pipeline do canal (sem etapa de roteiro: a primeira)."""
    stages = list(pipelines_svc.effective_for(session, ChannelRepo(session).get(it.channel_id)).stages)
    if not stages:
        return None
    for i, st in enumerate(stages):
        agent = stage_ai._stage_agent(session, st)
        if stage_ai.agent_room(agent) == "roteiro" or "roteiro" in st.name.lower():
            nxt = stages[i + 1] if i + 1 < len(stages) else st
            return {"id": nxt.id, "name": nxt.name}
    return {"id": stages[0].id, "name": stages[0].name}


def description(c: dict, parent_title: str) -> str:
    parts = [f"✂ Corte de: {parent_title}"]
    for key, label in (("gancho", "Gancho (3 s)"), ("roteiro", "Roteiro"), ("trecho_origem", "Trecho do longo"),
                       ("texto_na_tela", "Texto na tela"), ("chamada_para_o_longo", "Chamada para o longo")):
        if c.get(key):
            parts.append(f"{label}:\n{c[key]}" if key == "roteiro" else f"{label}: {c[key]}")
    return "\n\n".join(parts)


def create_children(session: Session, item_id: int, cortes: list[dict]) -> list[dict]:
    it = _item(session, item_id)
    if not cortes:
        raise Invalid("Nenhum corte para criar.")
    if len(cortes) > MAX_CLIPS:
        raise Invalid(f"No máximo {MAX_CLIPS} cortes por vez.")
    st = start_stage(session, it)
    pfs = {p.id for p in platforms_svc.list_for(session, it.channel_id)}
    rows = []
    for c in cortes:
        title = str(c.get("titulo") or "").strip()[:160]
        if not title:
            raise Invalid("Todo corte precisa de título.")
        pid = c.get("platform_id")
        if pid is not None and pid not in pfs:
            raise Invalid("Plataforma não pertence ao time.")
        when = c.get("planned_publish_date")
        if when and not isinstance(when, date):
            when = date.fromisoformat(str(when))
        rows.append({"channel_id": it.channel_id, "platform_id": pid, "title": title,
                     "description": description({k: str(c.get(k) or "") for k in FIELDS}, it.title),
                     "director_id": it.director_id, "priority": it.priority or "medium", "due_date": None,
                     "planned_publish_date": when, "format": "short", "stage_id": st["id"] if st else None,
                     "parent_id": it.id})
    return [production_svc.create(session, r) for r in rows]
