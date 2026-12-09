"""Orquestrador de agentes trabalhadores: arquiteto (gera a definição) e executor (loop de trabalho).

- Arquiteto: a partir de um objetivo escrito pelo diretor, o modelo devolve um JSON que é
  validado por `WorkerSpec`. JSON inválido ou ferramenta fora do catálogo geram nova tentativa
  com o erro explicado ao modelo.
- Executor: loop "pensar → usar ferramenta → observar" com protocolo JSON (funciona também em
  modelos locais pequenos, sem function calling nativo). Respeita `max_steps`, só despacha
  ferramentas autorizadas para o agente e registra cada passo.

Os agentes trabalhadores são agentes comuns do hub (runner = "worker"), então reaproveitam
CRUD, escopo time/plataforma, agendamento, destino do resultado e histórico.
"""
from __future__ import annotations

import time
from typing import Literal

from pydantic import BaseModel, Field, ValidationError, field_validator
from sqlalchemy.orm import Session

from . import llm_provider as llm
from .errors import Invalid
from .worker_tools import REGISTRY, ToolContext, ToolError

MAX_STEPS_LIMIT = 25


def _lines(value):
    if isinstance(value, str):
        return [ln.strip(" -*•\t").strip() for ln in value.splitlines() if ln.strip(" -*•\t").strip()]
    return value


def _clean_step(s: str) -> str:
    import re

    return re.sub(r"^\s*(passo\s*)?\d+\s*[.)\-:]\s*", "", str(s), flags=re.IGNORECASE).strip()


def parse_tools(v) -> list[str]:
    """Aceita lista, texto separado por vírgula ou objetos {nome|name}."""
    if isinstance(v, str):
        v = [x.strip() for x in v.replace("\n", ",").split(",")]
    out: list[str] = []
    for item in v or []:
        name = (item.get("nome") or item.get("name")) if isinstance(item, dict) else item
        name = str(name or "").strip()
        if name and name not in out:
            out.append(name)
    return out


class WorkerSpec(BaseModel):
    """Definição estruturada de um agente trabalhador (contrato do arquiteto e do editor)."""

    model_config = {"extra": "ignore", "str_strip_whitespace": True}

    nome: str = Field(min_length=2, max_length=80)
    papel: str = Field(min_length=3, max_length=300)
    system_prompt: str = Field(min_length=20, max_length=8000)
    ferramentas: list[str] = Field(default_factory=list, max_length=10)
    passos_execucao: list[str] = Field(min_length=1, max_length=20)
    criterio_conclusao: str = Field(min_length=5, max_length=1000)
    max_steps: int = Field(default=8, ge=1, le=MAX_STEPS_LIMIT)

    @field_validator("ferramentas", mode="before")
    @classmethod
    def _tools_list(cls, v):
        return parse_tools(v)

    @field_validator("ferramentas")
    @classmethod
    def _tools_known(cls, v):
        unknown = [t for t in v if t not in REGISTRY.names()]
        if unknown:
            raise ValueError(f"ferramentas fora do catálogo: {', '.join(unknown)} "
                             f"(permitidas: {', '.join(REGISTRY.names())})")
        return v

    @field_validator("passos_execucao", mode="before")
    @classmethod
    def _steps_list(cls, v):
        v = _lines(v)
        out = []
        for s in v or []:
            if isinstance(s, dict):
                s = s.get("descricao") or s.get("passo") or s.get("acao") or " ".join(map(str, s.values()))
            s = _clean_step(s)
            if s:
                out.append(s[:400])
        return out


# ---------------------------------------------------------------- arquiteto
ARCHITECT_SYSTEM = """Você é o Arquiteto de Agentes de um estúdio de produção de conteúdo.
Transforme a demanda do usuário na definição de UM agente trabalhador.

Responda SOMENTE com um objeto JSON válido, sem texto fora dele, com exatamente estas chaves:
{
  "nome": "nome curto do agente (2 a 6 palavras)",
  "papel": "descrição curta da função (uma frase)",
  "system_prompt": "instruções operacionais detalhadas: objetivo, como trabalhar, formato da resposta final, restrições (não inventar dados, citar a origem, responder em português)",
  "ferramentas": ["somente nomes do catálogo abaixo, apenas as necessárias"],
  "passos_execucao": ["passo 1", "passo 2", "..."],
  "criterio_conclusao": "condição clara e verificável para encerrar",
  "max_steps": 6
}

Catálogo FECHADO de ferramentas (use somente estes nomes; se nenhuma servir, use []):
{catalogo}

Regras: 3 a 8 passos objetivos; max_steps entre 3 e 12; não invente ferramentas."""


def architect(session: Session, objetivo: str, mode: str | None = None, model: str | None = None) -> dict:
    """Gera uma definição de agente validada. Repete com o erro explicado quando o JSON vem inválido."""
    objetivo = (objetivo or "").strip()
    if len(objetivo) < 5:
        raise Invalid("Descreva o trabalho desejado (pelo menos algumas palavras).")
    cfg = llm.get_config(session)
    catalog = "\n".join(f"- {t['name']}: {t['description']}" for t in REGISTRY.catalog())
    messages = [
        {"role": "system", "content": ARCHITECT_SYSTEM.replace("{catalogo}", catalog)},
        {"role": "user", "content": f"Demanda de trabalho:\n{objetivo}"},
    ]
    attempts = max(1, cfg["json_retries"] + 1)
    errors: list[str] = []
    warnings: list[str] = []
    res = None
    for attempt in range(1, attempts + 1):
        res = llm.chat(session, messages, mode=mode, model=model, json_mode=True,
                       max_tokens=max(cfg["max_tokens"], 1500), cfg=cfg)
        try:
            data = llm.extract_json(res.text)
            if attempt == attempts:  # última tentativa: descarta ferramentas inventadas em vez de falhar
                raw = parse_tools(data.get("ferramentas", []))
                dropped = [t for t in raw if t not in REGISTRY.names()]
                if dropped:
                    warnings.append(f"Ferramentas fora do catálogo removidas: {', '.join(dropped)}")
                data["ferramentas"] = [t for t in raw if t in REGISTRY.names()]
            spec = WorkerSpec.model_validate(data)
        except (ValueError, ValidationError) as e:
            problem = _explain(e)
            errors.append(f"tentativa {attempt}: {problem}")
            messages += [{"role": "assistant", "content": res.text[:4000]},
                         {"role": "user", "content": f"Sua resposta é inválida: {problem}. "
                                                     "Responda SOMENTE com o objeto JSON corrigido, com todas as chaves."}]
            continue
        return {"spec": spec.model_dump(), "attempts": attempt, "errors": errors, "warnings": warnings,
                "provider": {"mode": res.mode, "model": res.model, "ms": res.ms, "fallback_used": res.fallback_used}}
    raise llm.LlmError(f"O modelo não gerou um JSON válido após {attempts} tentativa(s). "
                       f"Último problema: {errors[-1].split(': ', 1)[-1]}. Tente reformular a demanda ou usar um modelo maior.")


def _explain(e: Exception) -> str:
    if isinstance(e, ValidationError):
        return "; ".join(f"{'.'.join(map(str, er['loc'])) or 'json'}: {er['msg']}" for er in e.errors()[:6])
    return f"JSON inválido ({e})"


# ---------------------------------------------------------------- executor
class WorkerAction(BaseModel):
    """Resposta do modelo em cada passo do loop."""

    model_config = {"extra": "ignore"}

    pensamento: str = ""
    acao: Literal["usar_ferramenta", "finalizar"]
    ferramenta: str = ""
    argumentos: dict = Field(default_factory=dict)
    resposta_final: str = ""

    @field_validator("acao", mode="before")
    @classmethod
    def _norm(cls, v):
        s = str(v or "").strip().lower()
        if s in ("finalizar", "final", "finish", "responder", "resposta_final", "concluir", "fim", "done"):
            return "finalizar"
        if s in ("usar_ferramenta", "ferramenta", "tool", "usar", "chamar_ferramenta", "action"):
            return "usar_ferramenta"
        return s


PROTOCOL = """# Como trabalhar
Você trabalha em passos. Em CADA resposta envie SOMENTE um objeto JSON:
{"pensamento": "o que vai fazer e por quê (curto)", "acao": "usar_ferramenta", "ferramenta": "<nome>", "argumentos": {...}}
ou, quando o critério de conclusão for atendido:
{"pensamento": "...", "acao": "finalizar", "resposta_final": "resposta completa para o usuário, em português"}
Depois de cada ferramenta você recebe a observação com o resultado. Não invente resultados de ferramentas.
Limite: {max_steps} passos."""


def _normalize_action(data: dict, allowed: list[str]) -> dict:
    """Aceita variações comuns de modelos pequenos (ex.: acao = nome da ferramenta)."""
    acao = str(data.get("acao") or data.get("action") or "").strip()
    if acao in REGISTRY.names():
        data["ferramenta"], data["acao"] = acao, "usar_ferramenta"
    if not acao and data.get("resposta_final"):
        data["acao"] = "finalizar"
    if not acao and data.get("ferramenta"):
        data["acao"] = "usar_ferramenta"
    if isinstance(data.get("argumentos"), str):
        data["argumentos"] = {"texto": data["argumentos"]}
    if data.get("argumentos") is None:
        data["argumentos"] = {}
    return data


def run_worker(session: Session, spec_cfg: dict, name: str, input_text: str, ctx_data: dict,
               steps: list[dict]) -> str:
    """Executa o agente. `steps` é preenchida ao vivo (o chamador a grava mesmo em caso de erro)."""
    try:
        spec = WorkerSpec.model_validate({**spec_cfg, "nome": name})
    except ValidationError as e:
        raise Invalid(f"Definição do agente incompleta: {_explain(e)}") from e
    cfg = llm.get_config(session)
    mode = spec_cfg.get("modo") or None
    model = spec_cfg.get("modelo") or None
    temperature = spec_cfg.get("temperatura")
    allowed = spec.ferramentas
    tool_ctx = ToolContext(input=input_text or "", data=ctx_data)

    plan = "\n".join(f"{i}. {s}" for i, s in enumerate(spec.passos_execucao, 1))
    tools_txt = REGISTRY.describe(allowed) or "(nenhuma: responda apenas com raciocínio e finalize)"
    system = (f"{spec.system_prompt}\n\n# Papel\n{spec.papel}\n\n# Plano de execução\n{plan}\n\n"
              f"# Critério de conclusão\n{spec.criterio_conclusao}\n\n# Ferramentas autorizadas\n{tools_txt}\n\n"
              + PROTOCOL.replace("{max_steps}", str(spec.max_steps)))
    scope = f"Contexto: {ctx_data.get('data', '')} · escopo {ctx_data.get('canal', 'operação inteira')}"
    if ctx_data.get("plataforma"):
        scope += f" › {ctx_data['plataforma']}"
    messages = [{"role": "system", "content": system},
                {"role": "user", "content": f"{scope}\n\nTarefa / entrada:\n{input_text or '(sem entrada: siga o plano)'}"}]

    for n in range(1, spec.max_steps + 1):
        step: dict = {"n": n, "tipo": "", "pensamento": "", "ferramenta": "", "argumentos": {},
                      "resultado": "", "erro": "", "tentativas": 0, "modelo": "", "modo": "", "ms": 0}
        steps.append(step)
        t0 = time.monotonic()
        action, raw = None, ""
        for attempt in range(1, cfg["json_retries"] + 2):
            step["tentativas"] = attempt
            res = llm.chat(session, messages, mode=mode, model=model, temperature=temperature,
                           json_mode=True, cfg=cfg)
            raw = res.text
            step["modelo"], step["modo"] = res.model, res.mode + (" (fallback)" if res.fallback_used else "")
            try:
                action = WorkerAction.model_validate(_normalize_action(llm.extract_json(raw), allowed))
                break
            except (ValueError, ValidationError) as e:
                problem = _explain(e)
                step["erro"] = f"resposta inválida: {problem}"
                messages += [{"role": "assistant", "content": raw[:3000]},
                             {"role": "user", "content": f"Resposta inválida ({problem}). Envie SOMENTE o objeto JSON do protocolo."}]
        step["ms"] = int((time.monotonic() - t0) * 1000)
        if action is None:
            step["tipo"] = "erro"
            raise llm.LlmError(f"O modelo não seguiu o formato JSON no passo {n} após "
                               f"{step['tentativas']} tentativa(s). Use um modelo maior ou reduza a tarefa.")
        step["erro"] = ""
        step["pensamento"] = action.pensamento[:1500]
        messages.append({"role": "assistant", "content": raw[:3000]})

        if action.acao == "finalizar":
            step["tipo"] = "final"
            final = (action.resposta_final or action.pensamento).strip()
            step["resultado"] = final[:4000]
            if not final:
                raise llm.LlmError("O agente finalizou sem resposta.")
            return final

        step["tipo"] = "ferramenta"
        step["ferramenta"], step["argumentos"] = action.ferramenta, action.argumentos
        if action.ferramenta not in allowed:
            observation = (f"ERRO: a ferramenta '{action.ferramenta}' não está autorizada para este agente. "
                           f"Autorizadas: {', '.join(allowed) or 'nenhuma'}.")
            step["erro"] = observation
        else:
            try:
                observation = REGISTRY.run(action.ferramenta, action.argumentos, tool_ctx)
                step["resultado"] = observation
            except ToolError as e:
                observation = f"ERRO da ferramenta: {e}"
                step["erro"] = str(e)
            except Exception as e:  # noqa: BLE001 - falha inesperada da ferramenta vira observação
                observation = f"ERRO inesperado na ferramenta: {type(e).__name__}: {e}"
                step["erro"] = observation
        step["ms"] = int((time.monotonic() - t0) * 1000)
        remaining = spec.max_steps - n
        tail = ("Este era o penúltimo passo: no próximo, FINALIZE com a melhor resposta possível."
                if remaining == 1 else f"Continue (restam {remaining} passos).")
        messages.append({"role": "user", "content": f"Observação ({action.ferramenta}):\n{observation}\n\n{tail}"})

    raise llm.LlmError(f"Limite de {spec.max_steps} passos atingido sem concluir. "
                       "Aumente o máximo de passos ou simplifique o plano.")


def tools_catalog() -> list[dict]:
    return REGISTRY.catalog()
