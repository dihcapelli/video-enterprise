"""Rotas do motor LLM híbrido (Ollama local / API compatível com OpenAI) e do orquestrador."""
from __future__ import annotations

from fastapi import APIRouter

from .. import schemas as s
from ..services import llm_provider as llm
from ..services import workers
from .deps import DB

router = APIRouter(tags=["ti-ia-orquestrador"])


@router.get("/llm/config")
def llm_config(db: DB):
    """Configuração efetiva (.env + ajustes da tela). A chave da API aparece só como definida/não definida."""
    return llm.public_config(db)


@router.put("/llm/config")
def save_llm_config(body: s.LlmConfigIn, db: DB):
    return llm.save_config(db, body.model_dump(exclude_unset=True))


@router.delete("/llm/config")
def reset_llm_config(db: DB):
    """Descarta os ajustes da tela e volta ao que está no .env / ambiente."""
    return llm.reset_config(db)


@router.get("/llm/status")
def llm_status(db: DB):
    """Ollama online/offline + modelos instalados (/api/tags) e estado do modo API."""
    return llm.status(db)


@router.post("/llm/test")
def llm_test(body: s.LlmTestIn, db: DB):
    return llm.test(db, body.mode, body.model)


@router.get("/workers/tools")
def worker_tools():
    """Catálogo fechado de ferramentas disponíveis para agentes trabalhadores."""
    return workers.tools_catalog()


@router.post("/workers/architect")
def worker_architect(body: s.ArchitectIn, db: DB):
    """Gera (sem salvar) a definição de um agente a partir de uma demanda de trabalho."""
    return workers.architect(db, body.objetivo, body.mode, body.model)
