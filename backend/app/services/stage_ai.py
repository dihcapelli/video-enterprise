"""Esteira com IA por etapa.

Cada etapa do pipeline pode ter um agente (runner llm) ligado a ela. Agentes das "salas"
(pesquisa, roteiro, embalagem, producao, publicacao) usam os prompts de app/prompts/salas,
herdados do hub-canais. Cada rodada vira uma versão (StageOutput) do item naquela etapa:

- gerada pela API da Anthropic, com a ferramenta `entregar` obrigatória (saída sempre JSON);
- colada do claude.ai (modo manual: o Studio monta o prompt, o diretor cola a resposta);
- escrita direto por um diretor ("já tenho isso").

Aprovar uma versão grava a escolha (ideia, título, thumb) e conclui a etapa pelo mesmo caminho
do "Concluir" (XP uma única vez por item/etapa). As salas seguintes recebem só o que usam das
etapas aprovadas.
"""
from __future__ import annotations

import json
import os
import re
from datetime import timedelta
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Agent, ProductionItem, StageOutput
from ..models import now as utcnow
from ..repositories import (
    AgentRepo,
    ChannelRepo,
    CollaboratorRepo,
    DirectorRepo,
    ItemRepo,
    PipelineRepo,
    StageOutputRepo,
    StageRepo,
)
from . import agents as agents_svc
from . import ideas as ideas_svc
from . import item_talk
from . import notifications as notif
from . import pipelines as pipelines_svc
from .errors import Conflict, DomainError, Invalid, NotFound

PROMPTS_DIR = Path(__file__).resolve().parents[1] / "prompts" / "salas"

# Salas herdadas do hub-canais. choice = o que a aprovação pede para escolher.
ROOMS: dict[str, dict] = {
    "pesquisa": {"name": "Pesquisa", "approval": "Escolher 1 ideia", "choice": "ideia"},
    "roteiro": {"name": "Roteiro", "approval": "Conferir o ângulo autoral e as fontes", "choice": None},
    "embalagem": {"name": "Embalagem", "approval": "Escolher título e thumb", "choice": "embalagem"},
    "producao": {"name": "Plano de animação", "approval": "Revisar a lista de cenas", "choice": None},
    "edicao": {"name": "Edição", "approval": "Conferir o pacote de edição", "choice": None},
    "revisao": {"name": "Revisão", "approval": "Conferir a revisão depois de assistir ao vídeo", "choice": None},
    "publicacao": {"name": "Publicação", "approval": "Último ok antes de publicar", "choice": None},
}

# Briefing do canal (channels.briefing). Os agentes leem esses campos.
BRIEFING_FIELDS = ("tema", "idioma", "publico", "formatos", "tom_de_voz", "estilo_visual", "estilo_thumb",
                   "abordagem", "exemplos_de_temas", "numero_ideias")
BRIEFING_MAX = 2000
FORMATS = ("", "longo", "short", "longo+short")
RUNNING_TIMEOUT = timedelta(minutes=20)
FEEDBACK_MAX = 4000
PASTE_MAX = 400_000

MANUAL_INSTRUCTION = """## Modo manual (chat do claude.ai)

Neste chat não existe a ferramenta `entregar`. Responda APENAS com um único bloco de código ```json contendo o objeto descrito em "Campos de `entregar`". Nada de texto antes ou depois do bloco."""

ENTREGAR_TOOL = {
    "name": "entregar",
    "description": "Entrega o resultado da sala, com exatamente os campos pedidos em \"Campos de `entregar`\".",
    "input_schema": {"type": "object", "additionalProperties": True},
}

# Pipeline pronto com as salas na ordem do hub: (nome, SLA, XP, sala).
ANIMATION_PIPELINE = "Esteira Animação 2D"
ANIMATION_STAGES = [
    ("Pesquisa", 3, 5, "pesquisa"),
    ("Roteiro", 3, 15, "roteiro"),
    ("Embalagem", 2, 10, "embalagem"),
    ("Plano de animação", 2, 15, "producao"),
    ("Animação / Edição", 5, 25, "edicao"),
    ("Revisão", 1, 10, "revisao"),
    ("Publicação", 1, 20, "publicacao"),
]


# ---------------------------------------------------------------- briefing e formato
def clean_briefing(data: dict | None) -> dict:
    """Mantém só os campos conhecidos, como texto curto (numero_ideias: inteiro de 1 a 30)."""
    out: dict = {}
    for k in BRIEFING_FIELDS:
        v = (data or {}).get(k)
        if v is None or v == "":
            continue
        if k == "numero_ideias":
            try:
                n = int(v)
            except (TypeError, ValueError) as e:
                raise Invalid("Número de ideias deve ser um número inteiro") from e
            if not 1 <= n <= 30:
                raise Invalid("Número de ideias: de 1 a 30")
            out[k] = n
            continue
        v = str(v).strip()
        if len(v) > BRIEFING_MAX:
            raise Invalid(f"Briefing do canal: campo muito longo ({k}, máx. {BRIEFING_MAX} caracteres)")
        if v:
            out[k] = v
    return out


def parse_briefing(text: str | None) -> dict:
    try:
        data = json.loads(text or "{}")
    except json.JSONDecodeError:
        return {}
    return data if isinstance(data, dict) else {}


# ---------------------------------------------------------------- salas e prompts
def agent_room(agent: Agent | None) -> str | None:
    if not agent:
        return None
    room = agents_svc._cfg(agent).get("room")
    return room if room in ROOMS else None


def _stage_agent(session: Session, stage) -> Agent | None:
    return AgentRepo(session).get(stage.agent_id) if stage and stage.agent_id else None


def room_key(stage, agent: Agent | None) -> str:
    """Sala do agente; agente genérico (sem sala) trabalha na "sala" da própria etapa."""
    return agent_room(agent) or f"stage:{stage.id}"


def prompt_file(name: str) -> str:
    return (PROMPTS_DIR / f"{name}.md").read_text(encoding="utf-8")


def system_prompt(agent: Agent, room: str) -> str:
    """Prompt escrito no agente > arquivo da sala. As regras comuns vêm sempre no fim."""
    custom = (agents_svc._cfg(agent).get("system_prompt") or "").strip()
    base = custom or (prompt_file(room) if room in ROOMS else "")
    if not base:
        raise Invalid(f'O agente "{agent.name}" não tem sala nem prompt de sistema. Escreva o prompt na tela de IA.')
    return f"{base}\n\n{prompt_file('_comum')}"


# ---------------------------------------------------------------- entrada da rodada
def _load(text: str) -> dict | None:
    try:
        data = json.loads(text or "")
    except json.JSONDecodeError:
        return None
    return data if isinstance(data, dict) else None


def content_of(o: StageOutput) -> dict | None:
    """A saída que vale: a editada pelos diretores ou, sem edição, a do agente."""
    return _load(o.final_json) or _load(o.output_json)


def _versions(session: Session, item_id: int, room: str | None = None) -> list[StageOutput]:
    return StageOutputRepo(session).list(
        StageOutput.item_id == item_id,
        StageOutput.room == room if room else None,
        order_by=[StageOutput.version.desc(), StageOutput.id.desc()],
    )


def approved_by_room(session: Session, item_id: int, before: ProductionItem | None = None) -> dict[str, dict]:
    """Última versão aprovada de cada sala (chave = sala; agente genérico = nome da etapa).

    Com `before`, só as etapas que vêm antes da etapa atual desse item: ao refazer uma etapa (item que voltou),
    as aprovações de etapas posteriores não entram no prompt.
    """
    rows = StageOutputRepo(session).list(
        StageOutput.item_id == item_id, StageOutput.status == "approved",
        order_by=[StageOutput.approved_at.desc(), StageOutput.id.desc()],
    )
    if before is not None and before.stage_id:
        from . import production as production_svc

        stages = production_svc._stages_for(session, before)[0]
        pos = {st.id: i for i, st in enumerate(stages)}
        pos_name = {st.name: i for i, st in enumerate(stages)}
        atual = pos.get(before.stage_id)
        if atual is not None:
            def anterior(o: StageOutput) -> bool:
                i = pos.get(o.stage_id, pos_name.get(o.stage_name))
                return i is None or i < atual
            rows = [o for o in rows if anterior(o)]
    out: dict[str, dict] = {}
    for o in rows:
        key = o.room if o.room in ROOMS else (o.stage_name or o.room)
        if key not in out:
            out[key] = content_of(o) or {}
    return out


def _lista(v) -> list[dict]:
    return [x for x in v if isinstance(x, dict)] if isinstance(v, list) else []


def summarize(room: str, etapas: dict[str, dict]) -> dict:
    """Cada sala recebe só o que usa das anteriores (o plano de cenas inteiro estoura o prompt)."""
    out = dict(etapas)
    pesq = etapas.get("pesquisa")
    if pesq is not None:
        out["pesquisa"] = {"ideia_escolhida": pesq.get("ideia_escolhida")}
    emb = etapas.get("embalagem")
    if emb is not None and room in ("producao", "revisao", "publicacao"):
        out["embalagem"] = {
            "titulo_escolhido": emb.get("titulo_escolhido"),
            "thumb_escolhida": emb.get("thumb_escolhida"),
            **({"prompt_imagem": emb.get("prompt_imagem")} if room == "producao" else {}),
            "declarar_ia": emb.get("declarar_ia"),
        }
    rot = etapas.get("roteiro")
    if rot is not None and room in ("edicao", "revisao"):  # a narração já vem no plano de cenas
        out["roteiro"] = {k: rot.get(k) for k in ("angulo_autoral", "fato_surpreendente", "fontes", "pontos_a_verificar")}
    ed = etapas.get("edicao")
    if ed is not None and room == "revisao":  # sem as legendas: repetem a narração
        out["edicao"] = {k: ed.get(k) for k in ("narracao_longo", "narracao_short", "trilha", "efeitos_sonoros",
                                                 "pontos_para_revisao")}
        for fmt in ("longo", "short"):
            out["edicao"][f"timeline_{fmt}"] = [
                {k: c.get(k) for k in ("cena", "inicio_s", "fim_s", "texto_na_tela")} for c in _lista(ed.get(f"timeline_{fmt}"))]
    elif ed is not None:  # o pacote de edição é grande; as outras salas só precisam do que a Revisão conferiu
        out["edicao"] = {"pontos_para_revisao": ed.get("pontos_para_revisao")}
    rev = etapas.get("revisao")
    if rev is not None:
        out["revisao"] = {"veredito": rev.get("veredito"), "pontos_pendentes": rev.get("pontos_pendentes")}
    prod = etapas.get("producao")
    if prod is not None and room == "revisao":
        com_narracao = ed is None  # sem pacote de edição, a narração vem do plano
        out["producao"] = {
            **{k: [{c_k: c.get(c_k) for c_k in ("n", "inicio_s", "duracao_s", "tipo_visual", "cena", "texto_na_tela",
                                                 *(("narracao",) if com_narracao else ()))}
                   for c in _lista(prod.get(k))] for k in ("plano_longo", "plano_short")},
            "referencias_oficiais": prod.get("referencias_oficiais"),
            "declarar_ia": prod.get("declarar_ia"),
        }
    if prod is not None and room == "edicao":
        out["producao"] = {
            "estilo_visual_resumo": prod.get("estilo_visual_resumo"),
            "biblioteca_assets": [{"id": a.get("id"), "tipo": a.get("tipo"), "descricao": a.get("descricao")}
                                  for a in _lista(prod.get("biblioteca_assets"))],
            **{k: [{c_k: c_v for c_k, c_v in c.items() if c_k != "prompt_imagem"} for c in _lista(prod.get(k))]
               for k in ("plano_longo", "plano_short")},
            "referencias_oficiais": prod.get("referencias_oficiais"),
            "declarar_ia": prod.get("declarar_ia"),
        }
    if prod is not None and room == "publicacao":
        def cenas(k: str) -> list[dict]:
            return [{"n": c.get("n"), "inicio_s": c.get("inicio_s"), "duracao_s": c.get("duracao_s"),
                     "tipo_visual": c.get("tipo_visual"),
                     "narracao": c["narracao"][:120] if isinstance(c.get("narracao"), str) else ""}
                    for c in _lista(prod.get(k))]
        out["producao"] = {"plano_longo": cenas("plano_longo"), "plano_short": cenas("plano_short"),
                           "referencias_oficiais": prod.get("referencias_oficiais"),
                           "declarar_ia": prod.get("declarar_ia")}
    return out


def _director_names(session: Session, channel) -> list[str]:
    ids = [channel.director_id, *CollaboratorRepo(session).of_channel(channel.id)]
    names = []
    for i in ids:
        d = DirectorRepo(session).get(i) if i else None
        if d and d.name not in names:
            names.append(d.name)
    return names


def build_input(session: Session, item: ProductionItem, room: str, feedback: str = "") -> dict:
    """O JSON que o agente recebe: canal, vídeo, etapas aprovadas, feedback e versão anterior."""
    ch = ChannelRepo(session).get(item.channel_id)
    b = parse_briefing(ch.briefing)
    entrada: dict = {
        "canal": {
            "nome": ch.name,
            "nicho": ch.niche,
            "tema": b.get("tema", ""),
            "idioma": b.get("idioma") or "pt-BR",
            "formatos": b.get("formatos", ""),
            "tom_de_voz": b.get("tom_de_voz", ""),
            "estilo_thumb": b.get("estilo_thumb", ""),
            "estilo_visual": b.get("estilo_visual", ""),
            "diretores": _director_names(session, ch),
        },
        "video": {"pauta": item.description or item.title, "formato": item.format or b.get("formatos", ""),
                  "titulo": item.title},
    }
    etapas = approved_by_room(session, item.id, before=item)
    etapas.pop(room, None)
    entrada["etapas_aprovadas"] = summarize(room, etapas)
    if room == "pesquisa":
        entrada["briefing"] = {
            "nicho": ch.niche,
            "subnicho": b.get("tema") or ch.niche,
            "publico": b.get("publico", ""),
            "exemplos_de_temas": b.get("exemplos_de_temas", ""),
            "abordagem": b.get("abordagem", ""),
            "formato": item.format or b.get("formatos", ""),
            "numero_ideias": b.get("numero_ideias") or 10,
        }
        entrada["tema_sugerido"] = item.description or item.title
        entrada["outliers"] = ideas_svc.outliers_for_agents(session, ch)
    if room in ("pesquisa", "embalagem"):
        insights = ideas_svc.insights_for_agents(session, ch)
        if insights:
            entrada["insights_dos_diretores"] = insights
    if feedback:
        entrada["feedback"] = feedback
    previous = next((o for o in _versions(session, item.id, room) if content_of(o)), None)
    if previous:
        entrada["versao_anterior"] = _load(previous.output_json) or content_of(previous)
    return entrada


def _context(session: Session, item_id: int) -> tuple[ProductionItem, object, Agent, str]:
    """Item ativo + etapa atual + agente ligado a ela + sala."""
    it = ItemRepo(session).get(item_id)
    if not it:
        raise NotFound("Item não encontrado")
    if it.status != "active":
        raise Conflict("Item já concluído: reabra para trabalhar nas etapas")
    stage = StageRepo(session).get(it.stage_id) if it.stage_id else None
    if not stage:
        raise Conflict("O item não está em nenhuma etapa")
    agent = _stage_agent(session, stage)
    if not agent:
        raise Conflict(f'A etapa "{stage.name}" não tem agente. Ligue um agente a ela na tela de Pipelines.')
    return it, stage, agent, room_key(stage, agent)


def manual_prompt(session: Session, item_id: int, feedback: str = "") -> dict:
    it, stage, agent, room = _context(session, item_id)
    entrada = build_input(session, it, room, _feedback(feedback))
    text = (f"{system_prompt(agent, room)}\n\n{MANUAL_INSTRUCTION}\n\n---\n\n# DADOS DE ENTRADA\n\n"
            f"```json\n{json.dumps(entrada, ensure_ascii=False, indent=2, default=str)}\n```")
    return {"text": text, "room": room, "stage": stage.name}


# ---------------------------------------------------------------- versões
def _feedback(text: str | None) -> str:
    text = (text or "").strip()
    if len(text) > FEEDBACK_MAX:
        raise Invalid(f"Feedback muito longo (máx. {FEEDBACK_MAX} caracteres)")
    return text


def _new_version(session: Session, it: ProductionItem, stage, agent: Agent, room: str, me: int | None,
                 **fields) -> StageOutput:
    last = _versions(session, it.id, room)
    return StageOutputRepo(session).create(
        item_id=it.id, stage_id=stage.id, stage_name=stage.name, room=room,
        version=(last[0].version if last else 0) + 1, agent_id=agent.id, director_id=me, **fields)


def _expire_running(session: Session, rows: list[StageOutput]) -> None:
    """Rodada que nunca voltou (servidor reiniciado no meio) vira erro depois de um tempo."""
    limit = utcnow() - RUNNING_TIMEOUT
    changed = False
    for o in rows:
        if o.status == "running" and o.created_at < limit:
            o.status, o.error = "error", "A rodada não terminou (o Studio pode ter sido reiniciado). Gere de novo."
            changed = True
    if changed:
        session.commit()


def start_generation(session: Session, item_id: int, me: int | None, feedback: str = "") -> StageOutput:
    it, stage, agent, room = _context(session, item_id)
    if agent.runner != "llm":
        raise Invalid(f'O agente "{agent.name}" não é de IA (runner llm). Use o modo manual ou troque o agente.')
    rows = _versions(session, it.id, room)
    _expire_running(session, rows)
    if any(o.status == "running" for o in rows):
        raise Conflict("O agente já está trabalhando nesta etapa. Aguarde a versão atual.")
    fb = _feedback(feedback)
    entrada = build_input(session, it, room, fb)
    o = _new_version(session, it, stage, agent, room, me, source="ia", status="running", feedback=fb,
                     input_json=json.dumps(entrada, ensure_ascii=False, default=str))
    session.commit()
    return o


def call_model(agent: Agent, system: str, entrada: dict) -> tuple[dict, str]:
    """Chama o Claude com a ferramenta `entregar` obrigatória. Devolve (objeto, texto bruto)."""
    cfg = agents_svc._cfg(agent)
    resp = agents_svc.claude_call(cfg, {
        "system": system,
        "messages": [{"role": "user", "content": "# DADOS DE ENTRADA\n\n```json\n"
                      + json.dumps(entrada, ensure_ascii=False, indent=2, default=str) + "\n```"}],
        "tools": [ENTREGAR_TOOL],
        "tool_choice": {"type": "tool", "name": "entregar"},
    })
    block = next((b for b in resp.content if getattr(b, "type", "") == "tool_use"), None)
    if resp.stop_reason == "max_tokens":
        raise Invalid("A resposta foi cortada no limite de tokens: aumente max_tokens do agente na tela de IA.")
    if not block or not isinstance(block.input, dict):
        raise Invalid("O agente não usou a ferramenta entregar.")
    return block.input, json.dumps(block.input, ensure_ascii=False)


def run_generation(bind, output_id: int) -> None:
    """Executa a rodada em segundo plano, com sessão própria (a da requisição já fechou)."""
    with Session(bind=bind, autoflush=False, expire_on_commit=False) as session:
        o = StageOutputRepo(session).get(output_id)
        if not o or o.status != "running":
            return
        agent = AgentRepo(session).get(o.agent_id) if o.agent_id else None
        t0 = utcnow()
        try:
            if not agent:
                raise Invalid("O agente desta etapa foi excluído.")
            obj, raw = call_model(agent, system_prompt(agent, o.room), json.loads(o.input_json or "{}"))
            obj = enrich(o.room, obj)
            o.output_json, o.output_raw, o.status = json.dumps(obj, ensure_ascii=False), raw, "draft"
        except DomainError as e:
            o.status, o.error = "error", e.message
        except Exception as e:  # noqa: BLE001 - qualquer falha vira versão com erro, nunca trava a tela
            o.status, o.error = "error", f"{type(e).__name__}: {e}"[:2000]
        if agent:
            agent.last_run_at, agent.last_status = t0, "success" if o.status == "draft" else "error"
        session.commit()
        _notify_ready(session, o)


def _notify_ready(session: Session, o: StageOutput) -> None:
    it = ItemRepo(session).get(o.item_id)
    if not it or not o.director_id:
        return
    ok = o.status == "draft"
    notif.emit(session, "stage_ai_ready",
               f'{"Versão pronta" if ok else "Erro na versão"}: {o.stage_name} v{o.version} · "{it.title}"',
               to=o.director_id, channel_id=it.channel_id,
               body="Revise e aprove para concluir a etapa." if ok else o.error[:200],
               link=f"#/production/{it.channel_id}", ref=f"item:{it.id}:ai:{o.id}")


def parse_pasted(text: str) -> dict:
    """Extrai o objeto JSON de uma resposta colada (com ou sem cercas ```json e texto em volta)."""
    text = (text or "").strip()
    if not text:
        raise Invalid("Cole a resposta do Claude antes de salvar")
    if len(text) > PASTE_MAX:
        raise Invalid("Resposta grande demais para colar")
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        raise Invalid("Não encontrei um objeto JSON na resposta colada")
    raw = text[start:end + 1]
    for candidate in (raw, re.sub(r",\s*([}\]])", r"\1", raw)):  # 2ª tentativa: tira vírgulas sobrando
        try:
            obj = json.loads(candidate)
        except json.JSONDecodeError:
            continue
        if isinstance(obj, dict):
            return obj
    raise Invalid("O JSON colado está inválido. Peça ao Claude para responder só com o bloco ```json.")


# ---------------------------------------------------------------- legendas da sala de Edição
SRT_LINE = 42  # caracteres por linha (confortável no celular)
SRT_BLOCK = 2 * SRT_LINE  # cada legenda tem até 2 linhas


def _srt_time(s: float) -> str:
    ms = max(0, round(s * 1000))
    return f"{ms // 3_600_000:02d}:{ms // 60_000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"


def _num(v) -> float | None:
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _split_even(words: list[str], parts: int) -> list[str]:
    """Divide as palavras em `parts` pedaços de tamanho parecido (sem deixar uma palavra sozinha no fim)."""
    total = len(" ".join(words))
    out, atual = [], []
    for w in words:
        alvo = total * (len(out) + 1) / parts
        feito = len(" ".join(out)) + (1 if out else 0)
        if atual and len(out) < parts - 1 and feito + len(" ".join([*atual, w])) > alvo + 3:
            out.append(" ".join(atual))
            atual = [w]
        else:
            atual.append(w)
    out.append(" ".join(atual))
    return out


def _subtitle_chunks(texto: str) -> list[str]:
    """Quebra a fala em legendas, de preferência no fim de frase, depois em vírgula; só no meio se não couber."""
    frases = [f.strip() for f in re.split(r"(?<=[.!?…])\s+", texto) if f.strip()]
    out: list[str] = []
    for frase in frases:
        if len(frase) <= SRT_BLOCK:
            out.append(frase)
            continue
        atual = ""
        for trecho in (t.strip() for t in re.split(r"(?<=[,;:—])\s+", frase) if t.strip()):
            if len(trecho) > SRT_BLOCK:  # trecho longo sem vírgula: divide em partes iguais
                if atual:
                    out.append(atual)
                    atual = ""
                w = trecho.split()
                out.extend(_split_even(w, -(-len(trecho) // SRT_BLOCK)))
            elif atual and len(atual) + 1 + len(trecho) > SRT_BLOCK:
                out.append(atual)
                atual = trecho
            else:
                atual = f"{atual} {trecho}".strip()
        if atual:
            out.append(atual)
    return out


def _two_lines(texto: str) -> str:
    """Legenda com mais de SRT_LINE caracteres vira 2 linhas equilibradas, quebrando em vírgula se der."""
    if len(texto) <= SRT_LINE:
        return texto
    meio = len(texto) / 2
    virgulas = [m.end() for m in re.finditer(r"[,;:—]\s", texto) if abs(m.end() - meio) < len(texto) / 4]
    if virgulas:
        cut = min(virgulas, key=lambda x: abs(x - meio))
        return f"{texto[:cut].rstrip()}\n{texto[cut:].lstrip()}"
    return "\n".join(_split_even(texto.split(), 2))


def build_srt(narracao: list, timeline: list) -> str:
    """Legendas a partir da narração de cada cena e dos tempos da timeline (sem gastar tokens do modelo).

    Cada cena vira legendas de até 2 linhas de SRT_LINE caracteres, quebradas de preferência no fim da frase
    ou numa vírgula; o tempo da cena é dividido pelo tamanho de cada legenda.
    """
    textos = {str(n.get("cena")): n.get("texto") for n in _lista(narracao) if isinstance(n.get("texto"), str)}
    blocos, i = [], 1
    for c in sorted(_lista(timeline), key=lambda c: _num(c.get("inicio_s")) or 0):
        ini, fim = _num(c.get("inicio_s")), _num(c.get("fim_s"))
        texto = textos.get(str(c.get("cena")), "")
        texto = " ".join(re.sub(r"\[[^\]]*\]", " ", texto).replace("*", "").split())
        if ini is None or fim is None or fim <= ini or not texto:
            continue
        partes = _subtitle_chunks(texto)
        total, t = sum(len(p) for p in partes), ini
        for p in partes:
            dur = (fim - ini) * len(p) / total
            blocos.append(f"{i}\n{_srt_time(t)} --> {_srt_time(t + dur)}\n{_two_lines(p)}\n")
            t += dur
            i += 1
    return "\n".join(blocos)


def enrich(room: str, obj: dict) -> dict:
    """Completa a saída com o que o Studio calcula sozinho (hoje: as legendas da sala de Edição)."""
    if room != "edicao":
        return obj
    obj = dict(obj)
    for fmt in ("longo", "short"):
        srt = build_srt(obj.get(f"narracao_{fmt}"), obj.get(f"timeline_{fmt}"))
        if srt:
            obj[f"legendas_srt_{fmt}"] = srt
    return obj


def save_pasted(session: Session, item_id: int, me: int | None, resposta: str | None = None,
                objeto: dict | None = None, feedback: str = "") -> StageOutput:
    it, stage, agent, room = _context(session, item_id)
    fb = _feedback(feedback)
    if objeto is not None:
        obj, raw, source = objeto, json.dumps(objeto, ensure_ascii=False), "diretor"
    else:
        obj, raw, source = parse_pasted(resposta or ""), resposta or "", "manual"
    obj = enrich(room, obj)
    entrada = build_input(session, it, room, fb)
    o = _new_version(session, it, stage, agent, room, me, source=source, status="draft", feedback=fb,
                     input_json=json.dumps(entrada, ensure_ascii=False, default=str),
                     output_raw=raw, output_json=json.dumps(obj, ensure_ascii=False))
    session.commit()
    return o


def get_output(session: Session, output_id: int) -> StageOutput:
    o = StageOutputRepo(session).get(output_id)
    if not o:
        raise NotFound("Versão não encontrada")
    return o


def edit(session: Session, output_id: int, final: dict) -> StageOutput:
    o = get_output(session, output_id)
    if o.status != "draft":
        raise Conflict("Só dá para editar uma versão em rascunho")
    if not isinstance(final, dict):
        raise Invalid("A saída editada precisa ser um objeto JSON {...}")
    o.final_json = json.dumps(final, ensure_ascii=False)
    session.commit()
    return o


def discard(session: Session, output_id: int) -> StageOutput:
    o = get_output(session, output_id)
    if o.status == "approved":
        raise Conflict("Versão já aprovada")
    o.status = "discarded"
    session.commit()
    return o


def _pick(items: list, idx, label: str):
    if not items:
        raise Invalid(f"A versão não tem {label} para escolher")
    try:
        i = int(idx)
    except (TypeError, ValueError) as e:
        raise Invalid(f"Escolha {label}") from e
    if not 0 <= i < len(items):
        raise Invalid(f"Escolha inválida: {label}")
    return items[i]


def default_choice(room: str, content: dict | None) -> dict:
    """Escolha sugerida pelo próprio agente (recomendadas / recomendacao)."""
    c = content or {}
    if room == "pesquisa":
        rec = c.get("recomendadas")
        return {"ideia": rec[0] if isinstance(rec, list) and rec and isinstance(rec[0], int) else 0}
    if room == "embalagem":
        rec = c.get("recomendacao") if isinstance(c.get("recomendacao"), dict) else {}
        return {"titulo": rec.get("titulo", 0) if isinstance(rec.get("titulo"), int) else 0,
                "thumb": rec.get("thumb", 0) if isinstance(rec.get("thumb"), int) else 0}
    return {}


def approve(session: Session, output_id: int, me: int, choice: dict | None = None, use_title: bool = True,
            keep_others: bool = True) -> StageOutput:
    """Grava a escolha e marca a versão como aprovada. Quem chama conclui a etapa (advance)."""
    o = get_output(session, output_id)
    it = ItemRepo(session).get(o.item_id)
    if o.status != "draft":
        raise Conflict("Só dá para aprovar uma versão em rascunho")
    if not it or it.status != "active":
        raise Conflict("Item já concluído")
    if it.blocked:
        raise Conflict("Item bloqueado: desbloqueie antes de aprovar")
    if o.stage_id != it.stage_id:
        raise Conflict("Esta versão é de outra etapa: o item já mudou de etapa")
    final = content_of(o)
    if final is None:
        raise Invalid("A versão não tem saída para aprovar")
    choice = {**default_choice(o.room, final), **(choice or {})}
    new_title, new_desc = None, None
    if o.room == "pesquisa":
        ideia = _pick(_lista(final.get("ideias")), choice.get("ideia"), "a ideia")
        final["ideia_escolhida"] = ideia
        # A escolhida fica no banco ligada ao item; as outras viram ideias "novas" para depois.
        ideas_svc.save_from_research(session, it, _lista(final.get("ideias")), int(choice["ideia"]), me, keep_others)
        if use_title and isinstance(ideia.get("titulo"), str) and ideia["titulo"].strip():
            new_title = ideia["titulo"].strip()
            desc = (ideia.get("descricao") or "").strip()
            if desc:
                new_desc = desc + (f"\n\nPauta original: {it.description}" if it.description else "")
    elif o.room == "embalagem":
        titulo = _pick(_lista(final.get("titulos")), choice.get("titulo"), "o título")
        final["titulo_escolhido"] = titulo.get("texto")
        final["thumb_escolhida"] = _pick(_lista(final.get("thumbs")), choice.get("thumb"), "a thumb")
        if use_title and isinstance(titulo.get("texto"), str) and titulo["texto"].strip():
            new_title = titulo["texto"].strip()
    if new_title and new_title[:160] != it.title:
        item_talk.record(session, it.id, "renamed", me, from_stage=it.title, to_stage=new_title[:160])
        it.title = new_title[:160]
    if new_desc:
        it.description = new_desc
    o.final_json = json.dumps(final, ensure_ascii=False)
    o.status, o.approved_by, o.approved_at = "approved", me, utcnow()
    session.commit()
    return o


# ---------------------------------------------------------------- leitura para a tela
def output_out(o: StageOutput, names: dict[int, str]) -> dict:
    return {
        "id": o.id, "version": o.version, "source": o.source, "status": o.status, "room": o.room,
        "stage_id": o.stage_id, "stage_name": o.stage_name, "feedback": o.feedback,
        "content": content_of(o), "edited": bool(o.final_json) and o.status != "approved",
        "raw": o.output_raw if not content_of(o) else "", "error": o.error,
        "author": names.get(o.director_id, "") if o.director_id else "",
        "approved_by": names.get(o.approved_by, "") if o.approved_by else "",
        "created_at": o.created_at, "approved_at": o.approved_at,
        "default_choice": default_choice(o.room, content_of(o)) if o.status == "draft" else {},
    }


def has_key(agent: Agent) -> bool:
    env = (agents_svc._cfg(agent).get("api_key_env") or "").strip()
    return bool((env and os.getenv(env)) or os.getenv("ANTHROPIC_API_KEY"))


def work(session: Session, item_id: int) -> dict:
    """Tudo o que o modal 🤖 mostra: etapa, agente, sala e versões do item nesta etapa."""
    it = ItemRepo(session).get(item_id)
    if not it:
        raise NotFound("Item não encontrado")
    stage = StageRepo(session).get(it.stage_id) if it.stage_id else None
    agent = _stage_agent(session, stage)
    names = {d.id: d.name for d in DirectorRepo(session).list()}
    base = {"item": {"id": it.id, "title": it.title, "status": it.status, "stage_id": it.stage_id,
                     "format": it.format or "", "blocked": it.blocked},
            "stage": {"id": stage.id, "name": stage.name, "xp_reward": stage.xp_reward} if stage else None}
    if not agent or it.status != "active":
        return {**base, "agent": None, "room": None, "room_info": None, "versions": [], "has_key": False}
    room = room_key(stage, agent)
    rows = _versions(session, it.id, room)
    _expire_running(session, rows)
    cfg = agents_svc._cfg(agent)
    return {
        **base,
        "agent": {"id": agent.id, "name": agent.name, "runner": agent.runner, "model": cfg.get("model") or "",
                  "status": agent.status},
        "room": room,
        "room_info": ROOMS.get(room) or {"name": stage.name, "approval": "Revisar e aprovar", "choice": None},
        "has_key": agent.runner == "llm" and has_key(agent),
        "versions": [output_out(o, names) for o in rows],
    }


def rooms_catalog() -> list[dict]:
    return [{"key": k, **v} for k, v in ROOMS.items()]


# ---------------------------------------------------------------- pipeline pronto
def ensure_room_agents(session: Session, director_id: int | None) -> dict[str, Agent]:
    """Reaproveita os agentes de sala que já existem; cria (ativos) os que faltam."""
    found: dict[str, Agent] = {}
    for a in AgentRepo(session).list(Agent.runner == "llm", order_by=Agent.id):
        r = agent_room(a)
        if r and r not in found:
            found[r] = a
    for r in ROOMS:
        if r not in found:
            out = agents_svc.create_from_template(session, f"sala_{r}", director_id, {"status": "active"})
            found[r] = AgentRepo(session).get(out["id"])
    return found


def install_animation_pipeline(session: Session, director_id: int | None):
    if session.scalar(select(PipelineRepo.model).where(PipelineRepo.model.name == ANIMATION_PIPELINE)):
        raise Conflict(f'O pipeline "{ANIMATION_PIPELINE}" já existe. Atribua-o ao canal na tela do canal.')
    agents = ensure_room_agents(session, director_id)
    stages = [{"name": n, "sla_days": sla, "xp_reward": xp, "agent_id": agents[r].id if r else None}
              for n, sla, xp, r in ANIMATION_STAGES]
    p = pipelines_svc.create(session, name=ANIMATION_PIPELINE, stages=stages,
                             description="Esteira com IA na ordem do hub: Pesquisa → Roteiro → Embalagem → "
                                         "Plano de animação → Animação/Edição → Revisão → Publicação.")
    session.commit()
    return p


# Salas que chegaram depois da Esteira Animação 2D instalada: (sala, nome da etapa).
NEW_ROOMS = (("edicao", "Animação / Edição"), ("revisao", "Revisão"))


def upgrade_key(room: str) -> str:
    return f"upgrade_sala_{room}"


def link_new_rooms(session: Session) -> list[str]:
    """Uma vez por sala: liga as salas novas às etapas da Esteira Animação 2D já instalada.

    Só preenche uma etapa sem agente e não apaga nada. A marca em app_settings (uma por sala) impede que a etapa
    seja religada depois que um diretor tirar o agente dela de propósito. Devolve as salas ligadas agora.
    """
    from ..models import AppSetting, PipelineStage

    linked: list[str] = []
    p = session.scalar(select(PipelineRepo.model).where(PipelineRepo.model.name == ANIMATION_PIPELINE))
    for room, stage_name in NEW_ROOMS:
        if session.get(AppSetting, upgrade_key(room)):
            continue
        stage = p and session.scalar(select(PipelineStage).where(PipelineStage.pipeline_id == p.id,
                                                                 PipelineStage.name == stage_name))
        if stage is not None and stage.agent_id is None:
            agent = next((a for a in AgentRepo(session).list(Agent.runner == "llm", order_by=Agent.id)
                          if agent_room(a) == room), None)
            if agent is None:
                out = agents_svc.create_from_template(session, f"sala_{room}", None, {"status": "active"})
                agent = AgentRepo(session).get(out["id"])
            stage.agent_id = agent.id
            linked.append(room)
        session.add(AppSetting(key=upgrade_key(room), value="1"))
        session.flush()
    session.commit()
    return linked


# ---------------------------------------------------------------- pacote de produção (o que já foi aprovado)
ROOM_ORDER = tuple(ROOMS)


def _package_content(room: str, content: dict) -> dict:
    """O que interessa para produzir: a escolha aprovada (não as opções descartadas) e as legendas atuais."""
    if room == "pesquisa":
        return {"ideia_escolhida": content.get("ideia_escolhida") or content}
    if room == "embalagem":
        keep = ("titulo_escolhido", "thumb_escolhida", "prompt_imagem", "declarar_ia")
        return {k: content.get(k) for k in keep} if content.get("titulo_escolhido") else content
    if room == "edicao":
        return enrich(room, content)  # refaz as legendas com a quebra atual
    return content


def package_list(session: Session, channel_id: int | None = None) -> list[dict]:
    """Itens com pelo menos uma etapa aprovada, mais recentes primeiro."""
    rows = StageOutputRepo(session).list(StageOutput.status == "approved",
                                          order_by=[StageOutput.approved_at.desc(), StageOutput.id.desc()])
    by_item: dict[int, dict] = {}
    for o in rows:
        d = by_item.setdefault(o.item_id, {"rooms": [], "last": o.approved_at})
        key = o.room if o.room in ROOMS else (o.stage_name or o.room)
        if key not in d["rooms"]:
            d["rooms"].append(key)
    channels = {c.id: c for c in ChannelRepo(session).list()}
    out = []
    for item_id, d in by_item.items():
        it = ItemRepo(session).get(item_id)
        if not it or (channel_id and it.channel_id != channel_id):
            continue
        stage = StageRepo(session).get(it.stage_id) if it.stage_id else None
        ch = channels.get(it.channel_id)
        out.append({"id": it.id, "title": it.title, "channel_id": it.channel_id, "channel": ch.name if ch else "",
                    "status": it.status, "stage": stage.name if stage else "", "last_approved_at": d["last"],
                    "rooms": sorted(d["rooms"], key=lambda r: ROOM_ORDER.index(r) if r in ROOM_ORDER else 99)})
    return out


def package(session: Session, item_id: int) -> dict:
    """As versões aprovadas do item, uma por etapa, na ordem da esteira."""
    it = ItemRepo(session).get(item_id)
    if not it:
        raise NotFound("Item não encontrado")
    names = {d.id: d.name for d in DirectorRepo(session).list()}
    rows = StageOutputRepo(session).list(StageOutput.item_id == item_id, StageOutput.status == "approved",
                                          order_by=[StageOutput.approved_at.desc(), StageOutput.id.desc()])
    seen: dict[str, dict] = {}
    for o in rows:
        key = o.room if o.room in ROOMS else (o.stage_name or o.room)
        if key in seen:
            continue
        seen[key] = {"room": key, "name": ROOMS.get(key, {}).get("name") or o.stage_name or key,
                     "stage_name": o.stage_name, "version": o.version,
                     "approved_by": names.get(o.approved_by, "") if o.approved_by else "",
                     "approved_at": o.approved_at, "content": _package_content(key, content_of(o) or {})}
    sections = sorted(seen.values(), key=lambda x: ROOM_ORDER.index(x["room"]) if x["room"] in ROOM_ORDER else 99)
    from . import production as production_svc

    stage_names = [st.name for st in production_svc._stages_for(session, it)[0]]
    for i, sec in enumerate(sections):  # número da etapa na esteira (não muda quando outra etapa é removida)
        sec["n"] = stage_names.index(sec["stage_name"]) + 1 if sec["stage_name"] in stage_names else i + 1
    ch = ChannelRepo(session).get(it.channel_id)
    stage = StageRepo(session).get(it.stage_id) if it.stage_id else None
    return {"item": {"id": it.id, "title": it.title, "status": it.status, "channel_id": it.channel_id,
                     "channel": ch.name if ch else "", "stage": stage.name if stage else "",
                     "format": it.format or ""},
            "sections": sections}


def remove_approved(session: Session, item_id: int, rooms: list[str] | None = None) -> dict:
    """Tira versões aprovadas do item (uma etapa ou todas) e devolve o item à etapa removida mais cedo.

    A versão não é apagada: vira "removed" (some dos Aprovados e deixa de ir para as salas seguintes).
    Se o item já passou dessa etapa (ou foi publicado), ele volta para ela, para ser refeita.
    """
    from . import production as production_svc

    it = ItemRepo(session).get(item_id)
    if not it:
        raise NotFound("Item não encontrado")
    rows = StageOutputRepo(session).list(StageOutput.item_id == item_id, StageOutput.status == "approved")
    key = lambda o: o.room if o.room in ROOMS else (o.stage_name or o.room)
    rows = [o for o in rows if rooms is None or key(o) in rooms]
    if not rows:
        raise NotFound("Nada aprovado para remover")
    stages, _ = production_svc._stages_for(session, it)
    ids = [st.id for st in stages]
    by_name = {st.name: st.id for st in stages}

    def stage_of(o: StageOutput) -> int | None:
        if o.stage_id in ids:
            return o.stage_id
        if o.stage_name in by_name:
            return by_name[o.stage_name]
        return next((st.id for st in stages if st.agent_id and (a := AgentRepo(session).get(st.agent_id))
                     and agent_room(a) == key(o)), None)

    alvo = min((ids.index(sid) for o in rows if (sid := stage_of(o)) is not None), default=None)
    for o in rows:
        o.status = "removed"
    session.flush()
    atual = len(ids) if it.status == "done" else (ids.index(it.stage_id) if it.stage_id in ids else 0)
    moved = alvo is not None and alvo < atual
    if moved:
        out = production_svc.move(session, item_id, ids[alvo])  # faz o commit
    else:
        session.commit()
        out = production_svc.to_out(session, it)
    names = sorted({ROOMS.get(key(o), {}).get("name") or o.stage_name or key(o) for o in rows})
    return {"removed": len(rows), "rooms": names, "moved": moved,
            "stage": stages[alvo].name if alvo is not None else "", "item": out}
