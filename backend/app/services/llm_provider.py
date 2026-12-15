"""Motor LLM híbrido do hub de TI & IA: local (Ollama) ou API externa compatível com OpenAI.

Os dois modos falam o mesmo protocolo (POST {base_url}/chat/completions), então uma única
classe de provedor atende a ambos; só mudam URL, modelo e chave.

Configuração em duas camadas:
1. variáveis de ambiente / arquivo .env (padrão da instalação);
2. ajustes salvos pela tela "Motor LLM" (tabela app_settings, chaves `llm_*`), que têm prioridade.

A chave da API externa NUNCA vai para o banco: a configuração guarda só o nome da
variável de ambiente que a contém (padrão LLM_API_KEY).

Usa apenas a biblioteca padrão (urllib), para o modo portátil não precisar de pacotes extras.
"""
from __future__ import annotations

import json
import os
import socket
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from urllib.parse import urlsplit

from sqlalchemy.orm import Session

from ..repositories import SettingRepo
from . import netguard
from .errors import DomainError, Invalid

MODES = ("local", "api")
SUGGESTED_LOCAL_MODELS = {
    "qwen2.5:3b": "leve, bom em JSON e português (notebook)",
    "llama3.2:3b": "leve, rápido (notebook)",
    "qwen2.5:7b": "mais preciso, precisa de ~8 GB de RAM livre",
}

# chave -> (variável de ambiente, padrão, tipo)
FIELDS: dict[str, tuple[str, object, type]] = {
    "mode": ("LLM_MODE", "local", str),
    "local_base_url": ("OLLAMA_BASE_URL", "http://localhost:11434/v1", str),
    "local_model": ("OLLAMA_MODEL", "qwen2.5:3b", str),
    "api_base_url": ("LLM_API_BASE_URL", "", str),
    "api_model": ("LLM_API_MODEL", "", str),
    "api_key_env": ("LLM_API_KEY_ENV", "LLM_API_KEY", str),
    "temperature": ("LLM_TEMPERATURE", 0.2, float),
    "max_tokens": ("LLM_MAX_TOKENS", 1024, int),
    "timeout": ("LLM_TIMEOUT", 120, int),
    "fallback": ("LLM_FALLBACK", False, bool),
    "json_retries": ("LLM_JSON_RETRIES", 2, int),
}
PREFIX = "llm_"
KEY_ENV_PREFIX = "LLM_"


def key_env_allowed(name: str) -> bool:
    """Variáveis que o motor LLM pode ler como chave: LLM_*, a definida no .env (LLM_API_KEY_ENV) ou as de LLM_ENV_ALLOW.

    Sem isso, um diretor poderia apontar a chave para DATABASE_URL ou VAPID_PRIVATE_KEY e mandar o valor
    para uma URL dele em "Testar conexão" (mesma proteção que os webhooks têm com WEBHOOK_)."""
    name = (name or "").strip()
    if not name:
        return False
    extras = {n.strip() for n in os.getenv("LLM_ENV_ALLOW", "").split(",") if n.strip()}
    admin = (os.getenv("LLM_API_KEY_ENV") or "").strip()
    return bool(name.startswith(KEY_ENV_PREFIX) or name in extras or (admin and name == admin))


class LlmError(Invalid):
    """Falha do modelo (resposta inválida, modelo inexistente, chave recusada...)."""


class LlmUnavailable(DomainError):
    """Servidor do modelo inacessível (Ollama desligado, sem internet, timeout)."""

    status = 503


@dataclass
class ChatResult:
    text: str
    mode: str
    model: str
    ms: int
    fallback_used: bool = False


# ---------------------------------------------------------------- configuração
def _cast(kind: type, raw: object):
    if kind is bool:
        return raw if isinstance(raw, bool) else str(raw).strip().lower() in ("1", "true", "sim", "yes", "on")
    if kind is int:
        return int(float(raw))
    if kind is float:
        return float(raw)
    return str(raw).strip()


def env_defaults() -> dict:
    out = {}
    for key, (env, default, kind) in FIELDS.items():
        raw = os.getenv(env)
        try:
            out[key] = _cast(kind, raw) if raw not in (None, "") else default
        except ValueError:
            out[key] = default
    return out


def get_config(session: Session) -> dict:
    """Configuração efetiva: .env/ambiente com os ajustes da tela por cima."""
    cfg = env_defaults()
    stored = {s.key[len(PREFIX):]: s.value for s in SettingRepo(session).list() if s.key.startswith(PREFIX)}
    for key, raw in stored.items():
        if key in FIELDS:
            try:
                cfg[key] = _cast(FIELDS[key][2], raw)
            except ValueError:
                pass
    if cfg["mode"] not in MODES:
        cfg["mode"] = "local"
    return cfg


def public_config(session: Session) -> dict:
    cfg = get_config(session)
    stored = {s.key[len(PREFIX):] for s in SettingRepo(session).list() if s.key.startswith(PREFIX)}
    return {
        **cfg,
        "api_key_set": key_env_allowed(cfg["api_key_env"]) and bool(os.getenv(cfg["api_key_env"] or "")),
        "overridden": sorted(stored & FIELDS.keys()),  # campos salvos pela tela (resto vem do .env)
        "env_names": {k: v[0] for k, v in FIELDS.items()},
        "suggested_local_models": SUGGESTED_LOCAL_MODELS,
    }


def save_config(session: Session, changes: dict) -> dict:
    repo = SettingRepo(session)
    for key, value in changes.items():
        if key not in FIELDS or value is None:
            continue
        if key == "mode" and value not in MODES:
            raise Invalid("Modo deve ser 'local' ou 'api'")
        if key.endswith("base_url") and value and not str(value).startswith(("http://", "https://")):
            raise Invalid("A URL base deve começar com http:// ou https://")
        if key == "api_key_env" and value and not key_env_allowed(str(value)):
            raise Invalid(f"Use uma variável que comece com {KEY_ENV_PREFIX} (ex.: LLM_API_KEY) ou inclua o nome em "
                          "LLM_ENV_ALLOW no .env. Outras variáveis do servidor não podem ser usadas como chave.")
        text = str(value).strip().lower() if isinstance(value, bool) else str(value).strip()
        row = repo.get(PREFIX + key)
        if row:
            row.value = text[:200]
        else:
            repo.create(key=PREFIX + key, value=text[:200])
    session.commit()
    return public_config(session)


def reset_config(session: Session) -> dict:
    repo = SettingRepo(session)
    for s in repo.list():
        if s.key.startswith(PREFIX):
            session.delete(s)
    session.commit()
    return public_config(session)


def _host(url: str) -> str:
    return (urlsplit(url or "").hostname or "").lower()


def key_hosts() -> set[str]:
    """Domínios que podem receber a chave da API: o da LLM_API_BASE_URL do .env e os de LLM_ALLOWED_HOSTS.

    A URL base pode ser trocada pela tela Motor LLM; sem esta lista, um diretor (ou uma sessão roubada) poderia
    apontar a URL para um servidor dele e receber a chave no cabeçalho Authorization em "Testar conexão"."""
    hosts = {h.strip().lower() for h in os.getenv("LLM_ALLOWED_HOSTS", "").split(",") if h.strip()}
    env_host = _host(os.getenv("LLM_API_BASE_URL", ""))
    return hosts | ({env_host} if env_host else set())


def key_host_allowed(url: str) -> bool:
    return _host(url) in key_hosts()


def _target(cfg: dict, mode: str, model: str | None = None) -> tuple[str, str, str]:
    """(base_url, modelo, chave) do modo pedido."""
    if mode == "local":
        return cfg["local_base_url"].rstrip("/"), model or cfg["local_model"], ""
    key_env = cfg["api_key_env"] or "LLM_API_KEY"
    if not key_env_allowed(key_env):  # ajuste antigo salvo pela tela com outra variável: não lê
        raise LlmError(f"A variável {key_env} não pode ser usada como chave. Escolha uma que comece com {KEY_ENV_PREFIX} "
                       "em TI & IA → Motor LLM (ou inclua o nome em LLM_ENV_ALLOW no .env).")
    base = cfg["api_base_url"].rstrip("/")
    if base and os.getenv(key_env) and not key_host_allowed(base):
        raise LlmError(f"A chave da API só é enviada para os domínios liberados no servidor, e {_host(base)} não está entre "
                       "eles. Use a URL do provedor configurado (LLM_API_BASE_URL) ou peça para incluir o domínio em "
                       "LLM_ALLOWED_HOSTS no .env / Render.")
    return base, model or cfg["api_model"], os.getenv(key_env, "")


def _configured(cfg: dict, mode: str) -> bool:
    try:
        base, model, _ = _target(cfg, mode)
    except LlmError:
        return False
    return bool(base and model)


# ---------------------------------------------------------------- HTTP
def _ollama_root(base_url: str) -> str:
    base = base_url.rstrip("/")
    return base.removesuffix("/v1")


def _guarded(url: str) -> bool:
    """O Ollama do .env (ou o padrão, localhost:11434) é confiável; qualquer outro endereço passa pelo netguard,
    que recusa rede interna e metadados da nuvem (SSRF), salvo WEBHOOK_ALLOW_PRIVATE=1 numa instalação local."""
    trusted = (os.getenv("OLLAMA_BASE_URL") or str(FIELDS["local_base_url"][1])).rstrip("/")
    a, b = urlsplit(url), urlsplit(trusted)
    same = (a.scheme, a.hostname, a.port) == (b.scheme, b.hostname, b.port)
    return not same


def _http(method: str, url: str, body: dict | None = None, headers: dict | None = None,
          timeout: float = 30) -> dict:
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method,
                                 headers={"Content-Type": "application/json", "Accept": "application/json",
                                          # Sem isso o urllib manda "Python-urllib/3.x", que o Cloudflare de alguns
                                          # provedores (ex.: Groq) recusa com 403 antes mesmo de olhar a chave.
                                          "User-Agent": "Studio16/1.0",
                                          **(headers or {})})
    opener = netguard.safe_urlopen if _guarded(url) else urllib.request.urlopen
    with opener(req, timeout=timeout) as resp:
        raw = resp.read().decode("utf-8", "replace")
    return json.loads(raw) if raw.strip() else {}


def _http_error_text(e: urllib.error.HTTPError) -> str:
    try:
        raw = e.read().decode("utf-8", "replace")
    except Exception:  # noqa: BLE001
        return ""
    try:
        data = json.loads(raw)
        err = data.get("error", data)
        return (err.get("message") if isinstance(err, dict) else str(err)) or raw[:300]
    except (json.JSONDecodeError, AttributeError):
        return raw[:300]


def _unavailable_message(mode: str, base: str) -> str:
    if mode == "local":
        return (f"O Ollama não respondeu em {base}. Abra o aplicativo Ollama (ou rode `ollama serve`) "
                "neste computador e tente de novo.")
    return f"A API externa não respondeu em {base}. Verifique a URL e a conexão com a internet."


# ---------------------------------------------------------------- status / modelos
def ollama_status(session: Session, base_url: str | None = None) -> dict:
    cfg = get_config(session)
    base = (base_url or cfg["local_base_url"]).rstrip("/")
    t0 = time.monotonic()
    try:
        data = _http("GET", _ollama_root(base) + "/api/tags", timeout=4)
    except Invalid as e:  # endereço recusado pelo netguard
        return {"online": False, "base_url": base, "models": [], "active_model": cfg["local_model"],
                "active_installed": False, "error": str(e), "detail": str(e)}
    except (urllib.error.URLError, TimeoutError, ConnectionError, OSError, json.JSONDecodeError) as e:
        reason = getattr(e, "reason", e)
        return {"online": False, "base_url": base, "models": [], "active_model": cfg["local_model"],
                "active_installed": False, "error": _unavailable_message("local", base), "detail": str(reason)}
    models = [{
        "name": m.get("name") or m.get("model"),
        "size_gb": round((m.get("size") or 0) / 1e9, 1),
        "parameters": (m.get("details") or {}).get("parameter_size", ""),
        "family": (m.get("details") or {}).get("family", ""),
    } for m in data.get("models", [])]
    names = {m["name"] for m in models}
    active = cfg["local_model"]
    installed = active in names or f"{active}:latest" in names
    return {"online": True, "base_url": base, "models": models, "active_model": active,
            "active_installed": installed, "ms": int((time.monotonic() - t0) * 1000),
            "error": "" if installed or not active else f"O modelo '{active}' não está instalado. Rode: ollama pull {active}"}


def status(session: Session) -> dict:
    cfg = get_config(session)
    return {
        "mode": cfg["mode"],
        "fallback": cfg["fallback"],
        "local": ollama_status(session),
        "api": {"configured": _configured(cfg, "api"), "base_url": cfg["api_base_url"], "model": cfg["api_model"],
                "key_env": cfg["api_key_env"], "key_set": bool(os.getenv(cfg["api_key_env"] or "")),
                "host_allowed": not cfg["api_base_url"] or key_host_allowed(cfg["api_base_url"])},
    }


# ---------------------------------------------------------------- chamada
def _call(cfg: dict, mode: str, messages: list[dict], model: str | None, temperature: float | None,
          max_tokens: int | None, json_mode: bool) -> ChatResult:
    base, model_name, key = _target(cfg, mode, model)
    if not base:
        raise LlmError("URL base do modo API não configurada (LLM_API_BASE_URL ou tela Motor LLM)."
                       if mode == "api" else "URL do Ollama não configurada.")
    if not model_name:
        raise LlmError(f"Nenhum modelo definido para o modo {'API' if mode == 'api' else 'local'}.")
    if mode == "api" and not key:
        raise LlmError(f"Chave da API externa ausente: defina a variável {cfg['api_key_env']} no .env.")
    body: dict = {
        "model": model_name, "messages": messages, "stream": False,
        "temperature": cfg["temperature"] if temperature is None else temperature,
        "max_tokens": max_tokens or cfg["max_tokens"],
    }
    if json_mode:
        body["response_format"] = {"type": "json_object"}
    headers = {"Authorization": f"Bearer {key}"} if key else {}
    t0 = time.monotonic()
    for attempt in range(2):
        try:
            data = _http("POST", base + "/chat/completions", body, headers, timeout=cfg["timeout"])
            break
        except urllib.error.HTTPError as e:
            text = _http_error_text(e)
            if attempt == 0 and json_mode and e.code == 400 and "response_format" in text:
                body.pop("response_format", None)  # provedor sem modo JSON: o prompt já pede JSON
                continue
            if e.code in (401, 403):
                detail = f" Resposta do provedor: {text[:160]}" if text else ""
                raise LlmError(f"Chave recusada pela API ({e.code}). Confira a variável {cfg['api_key_env']}.{detail}") from e
            if e.code == 404 and mode == "local":
                raise LlmError(f"Modelo '{model_name}' não encontrado no Ollama. Rode: ollama pull {model_name}") from e
            if e.code == 404:
                raise LlmError(f"Modelo ou endpoint não encontrado ({model_name}): {text}") from e
            if e.code == 429:
                raise LlmError("Limite de uso da API atingido; tente mais tarde.") from e
            if e.code >= 500:
                raise LlmUnavailable(f"O servidor do modelo falhou ({e.code}): {text}") from e
            raise LlmError(f"Erro {e.code} do modelo: {text}") from e
        except (urllib.error.URLError, ConnectionError, OSError) as e:
            if isinstance(e, (TimeoutError, socket.timeout)) or "timed out" in str(e):
                raise LlmUnavailable(f"O modelo demorou mais de {cfg['timeout']}s para responder. "
                                     "Use um modelo menor ou aumente o tempo limite.") from e
            raise LlmUnavailable(_unavailable_message(mode, base)) from e
        except json.JSONDecodeError as e:
            raise LlmError("O servidor do modelo devolveu uma resposta que não é JSON.") from e
    try:
        text = data["choices"][0]["message"].get("content") or ""
    except (KeyError, IndexError, TypeError, AttributeError) as e:
        raise LlmError("Resposta do modelo fora do padrão OpenAI (sem choices[0].message).") from e
    if not text.strip():
        raise LlmError("O modelo devolveu uma resposta vazia. Se for um modelo que raciocina antes de responder "
                       "(ex.: gpt-oss), aumente \"Máx. tokens\" no Motor LLM.")
    return ChatResult(text=text, mode=mode, model=data.get("model") or model_name,
                      ms=int((time.monotonic() - t0) * 1000))


def chat(session: Session, messages: list[dict], *, mode: str | None = None, model: str | None = None,
         temperature: float | None = None, max_tokens: int | None = None, json_mode: bool = False,
         cfg: dict | None = None) -> ChatResult:
    """Chama o modelo no modo pedido (ou no padrão). Com fallback ligado, se o servidor estiver
    inacessível, tenta o outro modo (o modelo escolhido só vale para o modo principal)."""
    cfg = cfg or get_config(session)
    primary = mode if mode in MODES else cfg["mode"]
    try:
        return _call(cfg, primary, messages, model, temperature, max_tokens, json_mode)
    except LlmUnavailable as first:
        other = "api" if primary == "local" else "local"
        if not cfg["fallback"] or not _configured(cfg, other):
            raise
        try:
            res = _call(cfg, other, messages, None, temperature, max_tokens, json_mode)
        except DomainError as second:
            raise LlmUnavailable(f"{first.message} Fallback ({other}) também falhou: {second.message}") from second
        res.fallback_used = True
        return res


def test(session: Session, mode: str | None = None, model: str | None = None) -> dict:
    res = chat(session, [{"role": "system", "content": "Responda em português, em uma linha."},
                         {"role": "user", "content": "Diga apenas: conexão OK"}],
               mode=mode, model=model, max_tokens=400)  # folga para modelos que raciocinam antes (ex.: gpt-oss)
    return {"ok": True, "text": res.text.strip()[:200], "mode": res.mode, "model": res.model, "ms": res.ms,
            "fallback_used": res.fallback_used}


# ---------------------------------------------------------------- JSON
def extract_json(text: str) -> dict:
    """Extrai o primeiro objeto JSON da resposta (tolera ```json, texto antes/depois)."""
    s = (text or "").strip()
    if s.startswith("```"):
        s = s.split("\n", 1)[1] if "\n" in s else s[3:]
        s = s.rsplit("```", 1)[0]
    start = s.find("{")
    if start < 0:
        raise ValueError("a resposta não contém um objeto JSON")
    obj, _ = json.JSONDecoder().raw_decode(s[start:])
    if not isinstance(obj, dict):
        raise ValueError("o JSON precisa ser um objeto {...}")  # noqa: TRY004 - tratado junto com JSON inválido
    return obj
