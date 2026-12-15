"""Motor LLM híbrido, arquiteto e executor de agentes trabalhadores (com um Ollama falso)."""
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from app.services import worker_tools
from app.services.worker_tools import ToolContext, ToolError


class FakeLLM:
    """Servidor compatível com Ollama/OpenAI que devolve respostas roteirizadas."""

    def __init__(self):
        self.replies: list[str] = []
        self.requests: list[dict] = []
        self.headers: list[dict] = []
        fake = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _send(self, code, data):
                body = json.dumps(data).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                if self.path == "/api/tags":
                    self._send(200, {"models": [
                        {"name": "qwen2.5:3b", "size": 1_900_000_000, "details": {"parameter_size": "3.1B", "family": "qwen2"}},
                        {"name": "llama3.2:3b", "size": 2_000_000_000, "details": {"parameter_size": "3.2B"}}]})
                else:
                    self._send(404, {"error": "not found"})

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                fake.requests.append(body)
                fake.headers.append(dict(self.headers))
                if body["model"] == "inexistente":
                    return self._send(404, {"error": f"model \"{body['model']}\" not found, try pulling it first"})
                text = fake.replies.pop(0) if fake.replies else '{"acao": "finalizar", "resposta_final": "ok"}'
                self._send(200, {"model": body["model"], "choices": [{"message": {"role": "assistant", "content": text}}]})

        self.srv = HTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.srv.server_port}/v1"


@pytest.fixture(autouse=True)
def _local_network(monkeypatch):
    # O Ollama falso roda em 127.0.0.1 numa porta aleatória: libera a rede local como numa instalação local
    # e libera o domínio para receber a chave no teste do modo API.
    monkeypatch.setenv("WEBHOOK_ALLOW_PRIVATE", "1")
    monkeypatch.setenv("LLM_ALLOWED_HOSTS", "127.0.0.1")


@pytest.fixture()
def fake(client):
    f = FakeLLM()
    r = client.put("/api/llm/config", json={"mode": "local", "local_base_url": f.url, "local_model": "qwen2.5:3b",
                                            "json_retries": 2})
    assert r.status_code == 200, r.text
    yield f
    f.srv.shutdown()


OFFLINE = "http://127.0.0.1:9/v1"


def test_config_layers_and_secret(client, monkeypatch):
    monkeypatch.setenv("OLLAMA_MODEL", "llama3.2:3b")
    monkeypatch.setenv("LLM_API_KEY", "sk-segredo")
    cfg = client.get("/api/llm/config").json()
    assert cfg["mode"] == "local" and cfg["local_model"] == "llama3.2:3b"  # vem do ambiente/.env
    assert cfg["api_key_set"] is True and "sk-segredo" not in json.dumps(cfg)
    cfg = client.put("/api/llm/config", json={"local_model": "qwen2.5:7b", "temperature": 0.5, "fallback": True}).json()
    assert cfg["local_model"] == "qwen2.5:7b" and cfg["fallback"] is True and "local_model" in cfg["overridden"]
    assert client.put("/api/llm/config", json={"api_base_url": "ftp://x"}).status_code == 422
    assert client.put("/api/llm/config", json={"api_key_env": "minha chave"}).status_code == 422
    cfg = client.delete("/api/llm/config").json()
    assert cfg["local_model"] == "llama3.2:3b" and cfg["overridden"] == []


def test_status_online_and_offline(client, fake):
    st = client.get("/api/llm/status").json()
    assert st["local"]["online"] is True and st["local"]["active_installed"] is True
    assert [m["name"] for m in st["local"]["models"]] == ["qwen2.5:3b", "llama3.2:3b"]
    assert st["api"]["configured"] is False
    client.put("/api/llm/config", json={"local_model": "qwen2.5:7b"})
    assert "ollama pull qwen2.5:7b" in client.get("/api/llm/status").json()["local"]["error"]
    client.put("/api/llm/config", json={"local_base_url": OFFLINE})
    st = client.get("/api/llm/status").json()
    assert st["local"]["online"] is False and "Ollama" in st["local"]["error"]


def test_chat_test_and_errors(client, fake):
    fake.replies = ["conexão OK"]
    r = client.post("/api/llm/test", json={}).json()
    assert r["ok"] and r["text"] == "conexão OK" and r["mode"] == "local"
    r = client.post("/api/llm/test", json={"model": "inexistente"})
    assert r.status_code == 422 and "ollama pull inexistente" in r.json()["detail"]
    r = client.post("/api/llm/test", json={"mode": "api"})
    assert r.status_code == 422 and "URL base" in r.json()["detail"]
    client.put("/api/llm/config", json={"local_base_url": OFFLINE})
    r = client.post("/api/llm/test", json={})
    assert r.status_code == 503 and "Ollama não respondeu" in r.json()["detail"]


def test_fallback_to_api(client, fake, monkeypatch):
    monkeypatch.setenv("LLM_MEU_TOKEN", "tok-123")
    client.put("/api/llm/config", json={"local_base_url": OFFLINE, "api_base_url": fake.url, "api_model": "gpt-x",
                                        "api_key_env": "LLM_MEU_TOKEN", "fallback": True})
    fake.replies = ["conexão OK"]
    r = client.post("/api/llm/test", json={}).json()
    assert r["fallback_used"] is True and r["mode"] == "api" and r["model"] == "gpt-x"
    assert fake.headers[-1]["Authorization"] == "Bearer tok-123"


def test_architect_retries_invalid_json(client, fake):
    good = {"nome": "Revisor de Contratos", "papel": "Revisa documentos e extrai divergências",
            "system_prompt": "Compare os documentos da entrada e liste divergências com a linha de origem. Não invente.",
            "ferramentas": ["analisar_texto", "comparar_textos"],
            "passos_execucao": ["1. Ler os documentos", "2. Comparar", "3. Relatar"],
            "criterio_conclusao": "Todas as divergências listadas", "max_steps": 5}
    fake.replies = ["Claro! Aqui está o agente: nome = revisor",  # sem JSON
                    json.dumps({**good, "ferramentas": ["rm_rf"]}),  # ferramenta fora do catálogo
                    "```json\n" + json.dumps(good) + "\n```"]
    r = client.post("/api/workers/architect", json={"objetivo": "revisar documentos e extrair divergências"})
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["attempts"] == 3 and len(out["errors"]) == 2 and "rm_rf" in out["errors"][1]
    assert out["spec"]["passos_execucao"] == ["Ler os documentos", "Comparar", "Relatar"]
    assert out["provider"]["mode"] == "local"
    assert fake.requests[0]["response_format"] == {"type": "json_object"}
    assert "comparar_textos" in fake.requests[0]["messages"][0]["content"]  # catálogo no prompt


def test_architect_gives_up_with_friendly_error(client, fake):
    fake.replies = ["nada", "nada", "nada"]
    r = client.post("/api/workers/architect", json={"objetivo": "fazer algo útil"})
    assert r.status_code == 422 and "JSON válido após 3" in r.json()["detail"]


def mk_worker(client, **cfg):
    body = {"name": "Revisor", "runner": "worker", "status": "active", "config": {
        "papel": "Revisor de documentos",
        "system_prompt": "Você compara documentos e aponta divergências sem inventar dados.",
        "ferramentas": ["comparar_textos", "gerar_relatorio"],
        "passos_execucao": ["Comparar", "Relatar"], "criterio_conclusao": "Divergências relatadas", "max_steps": 4,
        **cfg}}
    r = client.post("/api/agents", json=body)
    assert r.status_code == 201, r.text
    return r.json()


def test_worker_save_validation(client):
    r = client.post("/api/agents", json={"name": "X", "runner": "worker", "config": {"ferramentas": ["shell"]}})
    assert r.status_code == 422 and "catálogo" in r.json()["detail"]
    r = client.post("/api/agents", json={"name": "X", "runner": "worker", "config": {"max_steps": 99}})
    assert r.status_code == 422
    a = client.post("/api/agents", json={"name": "X", "runner": "worker",
                                         "config": {"ferramentas": "calcular, analisar_texto", "passos_execucao": "a\nb"}}).json()
    assert a["config"]["ferramentas"] == ["calcular", "analisar_texto"] and a["config"]["passos_execucao"] == ["a", "b"]
    assert "worker" in [t["key"] for t in client.get("/api/agents/meta").json()["templates"]]


def test_worker_loop_with_tools_and_log(client, fake):
    a = mk_worker(client)
    fake.replies = [
        json.dumps({"pensamento": "comparar", "acao": "usar_ferramenta", "ferramenta": "comparar_textos", "argumentos": {}}),
        "resposta sem json",  # retry automático dentro do passo
        json.dumps({"pensamento": "calcular", "acao": "calcular", "argumentos": {"expressao": "1+1"}}),  # não autorizada
        json.dumps({"pensamento": "pronto", "acao": "finalizar", "resposta_final": "Valor divergente: 100 vs 120"}),
    ]
    entrada = "valor: 100\nprazo: 10 dias\n---\nvalor: 120\nprazo: 10 dias"
    run = client.post(f"/api/agents/{a['id']}/run", json={"input": entrada}).json()
    assert run["status"] == "success", run
    assert run["output"] == "Valor divergente: 100 vs 120"
    steps = run["steps"]
    assert [s["tipo"] for s in steps] == ["ferramenta", "ferramenta", "final"]
    assert '"campo": "valor"' in steps[0]["resultado"] and steps[0]["tentativas"] == 1
    assert steps[1]["ferramenta"] == "calcular" and "não está autorizada" in steps[1]["erro"]
    assert steps[1]["tentativas"] == 2
    # a observação da ferramenta volta para o modelo
    assert "Observação (comparar_textos)" in fake.requests[1]["messages"][-1]["content"]
    assert client.get(f"/api/agents/{a['id']}/runs").json()[0]["steps"] == steps


def test_worker_step_limit_and_offline(client, fake):
    a = mk_worker(client, max_steps=2)
    loop = json.dumps({"acao": "usar_ferramenta", "ferramenta": "gerar_relatorio", "argumentos": {"titulo": "R"}})
    fake.replies = [loop, loop]
    run = client.post(f"/api/agents/{a['id']}/run", json={"input": "x"}).json()
    assert run["status"] == "error" and "Limite de 2 passos" in run["error"] and len(run["steps"]) == 2
    assert "FINALIZE" in fake.requests[-1]["messages"][-1]["content"] or len(fake.requests) == 2
    client.put("/api/llm/config", json={"local_base_url": OFFLINE})
    run = client.post(f"/api/agents/{a['id']}/run", json={"input": "x"}).json()
    assert run["status"] == "error" and "Ollama não respondeu" in run["error"]


def test_tools_registry():
    names = worker_tools.REGISTRY.names()
    assert {"analisar_texto", "comparar_textos", "calcular", "gerar_relatorio", "consultar_studio"} <= set(names)
    ctx = ToolContext(input="# Contrato\nValor: R$ 1.500,00\nData: 10/12/2026\ncontato@x.com", data={})
    out = json.loads(worker_tools.REGISTRY.run("analisar_texto", {"buscar": ["valor"]}, ctx))
    assert out["campos"]["valor"] == "R$ 1.500,00" and out["datas"] == ["10/12/2026"]
    assert out["busca"]["valor"][0]["linha"] == 2
    calc = json.loads(worker_tools.REGISTRY.run("calcular", {"expressao": "pct(45, 300)", "esperado": 15,
                                                             "valores": [1, 2, 30], "maximo": 10}, ctx))
    assert calc["resultado"] == 15 and calc["validacao"]["confere"] and calc["faixa"]["fora_da_faixa"] == [30]
    for evil in ("__import__('os').system('x')", "().__class__", "9**999999"):
        with pytest.raises(ToolError):
            worker_tools.REGISTRY.run("calcular", {"expressao": evil}, ctx)
    with pytest.raises(ToolError, match="argumentos inválidos"):
        worker_tools.REGISTRY.run("consultar_studio", {"assunto": "senhas"}, ctx)
    rep = worker_tools.REGISTRY.run("gerar_relatorio", {"titulo": "T", "secoes": [{"titulo": "A", "conteudo": ["x", "y"]}]}, ctx)
    assert rep.startswith("# T") and "- x\n- y" in rep


def test_llm_key_cannot_point_to_other_server_secrets(client, fake, monkeypatch):
    """Auditoria B-03: a chave do motor LLM só pode vir de variáveis LLM_* (ou liberadas no .env)."""
    monkeypatch.setenv("DATABASE_URL_FALSO", "postgresql://user:senha-do-banco@host/db")
    r = client.put("/api/llm/config", json={"mode": "api", "api_base_url": fake.url, "api_model": "x", "api_key_env": "DATABASE_URL_FALSO"})
    assert r.status_code == 422 and "LLM_" in r.json()["detail"]
    for name in ("DATABASE_URL", "STUDIO_SECRET", "VAPID_PRIVATE_KEY", "YOUTUBE_API_KEY", "ANTHROPIC_API_KEY"):
        assert client.put("/api/llm/config", json={"api_key_env": name}).status_code == 422, name
    # liberada explicitamente pelo administrador no .env
    monkeypatch.setenv("LLM_ENV_ALLOW", "DATABASE_URL_FALSO")
    assert client.put("/api/llm/config", json={"api_key_env": "DATABASE_URL_FALSO"}).status_code == 200
    monkeypatch.delenv("LLM_ENV_ALLOW")
    # ajuste antigo já salvo com variável proibida: o teste de conexão não envia o valor
    fake.replies = ["ok"]
    r = client.post("/api/llm/test", json={"mode": "api"})
    assert r.status_code == 422 and "não pode ser usada" in r.json()["detail"]
    assert all("senha-do-banco" not in (h.get("Authorization") or "") for h in fake.headers)
    assert client.get("/api/llm/config").json()["api_key_set"] is False
