import json
import threading
from datetime import date
from http.server import BaseHTTPRequestHandler, HTTPServer


def mk_team(client, **kw):
    body = {"name": "Mistérios", "niche": "história",
            "platforms": [{"platform": "youtube", "handle": "@mist"}, {"platform": "tiktok"}], **kw}
    r = client.post("/api/channels", json=body)
    assert r.status_code == 201, r.text
    return r.json()


def test_team_with_platforms_and_overview(client):
    t = mk_team(client)
    assert [p["platform"] for p in t["platforms"]] == ["youtube", "tiktok"]
    yt, tk = t["platforms"]
    assert yt["label"] == "YouTube @mist"
    # adicionar plataforma
    ig = client.post(f"/api/channels/{t['id']}/platforms", json={"platform": "instagram"}).json()
    assert ig["position"] == 2
    # itens e tarefas por plataforma
    client.post("/api/items", json={"channel_id": t["id"], "title": "Vídeo longo", "platform_id": yt["id"]})
    client.post("/api/items", json={"channel_id": t["id"], "title": "Corte", "platform_id": tk["id"]})
    client.post("/api/items", json={"channel_id": t["id"], "title": "Geral"})
    task = client.post("/api/tasks", json={"title": "Bio do TikTok", "platform_id": tk["id"]}).json()
    assert task["channel_id"] == t["id"]  # time inferido pela plataforma
    client.post("/api/snapshots", json={"date": date.today().isoformat(), "platform_id": tk["id"],
                                        "values": {"views": 500}})
    ov = client.get(f"/api/channels/{t['id']}/overview").json()
    blocks = {b["platform"]["platform"]: b for b in ov["platforms"]}
    assert [i["title"] for i in blocks["youtube"]["items"]] == ["Vídeo longo"]
    assert [i["title"] for i in blocks["tiktok"]["items"]] == ["Corte"]
    assert [x["title"] for x in blocks["tiktok"]["tasks_open"]] == ["Bio do TikTok"]
    assert blocks["tiktok"]["latest_snapshot"]["values"] == {"views": 500}
    assert blocks["tiktok"]["latest_snapshot"]["scope_label"] == "Mistérios › TikTok"
    assert [i["title"] for i in ov["general"]["items"]] == ["Geral"]
    assert ov["general"]["items"][0]["stage_name"] == "Ideia / Pauta"
    # filtro por plataforma
    mk_team(client, name="Outro", platforms=[{"platform": "kwai"}])
    assert [c["name"] for c in client.get("/api/channels", params={"platform": "kwai"}).json()] == ["Outro"]
    # plataforma de outro time é recusada
    other = client.get("/api/channels", params={"platform": "kwai"}).json()[0]
    bad = client.post("/api/items", json={"channel_id": t["id"], "title": "x", "platform_id": other["platforms"][0]["id"]})
    assert bad.status_code == 422
    # excluir plataforma: itens voltam para geral
    assert client.delete(f"/api/platforms/{tk['id']}").status_code == 204
    ov = client.get(f"/api/channels/{t['id']}/overview").json()
    assert {i["title"] for i in ov["general"]["items"]} == {"Geral", "Corte"}


def test_agent_crud_templates_and_builtin(client):
    meta = client.get("/api/agents/meta").json()
    assert {t["key"] for t in meta["templates"]} >= {"pauta", "kpi_report", "webhook", "backup"}
    a = client.post("/api/agents/from-template", json={"template": "kpi_report"}).json()
    assert a["runner"] == "builtin" and a["status"] == "draft" and a["config"]["action"] == "kpi_report"
    run = client.post(f"/api/agents/{a['id']}/run", json={}).json()
    assert run["status"] == "success" and "RELATÓRIO DE KPIs" in run["output"]
    # saída vira nota no módulo de dados
    assert any("Relatório de KPIs" in n["content"] for n in client.get("/api/notes", params={"module": "data"}).json())
    # editar, duplicar, pausar, excluir
    a = client.patch(f"/api/agents/{a['id']}", json={"name": "KPIs diários", "status": "active",
                                                      "trigger": "interval", "interval_minutes": 60}).json()
    assert a["next_run_at"] is not None
    dup = client.post(f"/api/agents/{a['id']}/duplicate").json()
    assert dup["name"] == "KPIs diários (cópia)" and dup["status"] == "draft"
    assert len(client.get(f"/api/agents/{a['id']}/runs").json()) == 1
    assert client.delete(f"/api/agents/{dup['id']}").status_code == 204
    assert len(client.get("/api/agents").json()) == 1


def test_manual_and_output_task(client):
    t = mk_team(client)
    a = client.post("/api/agents", json={"name": "Checklist publicação", "runner": "manual",
                                         "output_action": "task", "output_module": "ops",
                                         "channel_id": t["id"], "platform_id": t["platforms"][0]["id"]}).json()
    run = client.post(f"/api/agents/{a['id']}/run", json={"input": "feito"}).json()
    assert run["status"] == "success" and "feito" in run["output"]
    tasks = client.get("/api/tasks", params={"channel_id": t["id"]}).json()
    assert tasks[0]["title"].startswith("[Checklist publicação]") and tasks[0]["platform_id"] == t["platforms"][0]["id"]


def test_webhook_runner_and_errors(client, monkeypatch):
    got = {}

    class H(BaseHTTPRequestHandler):
        def do_POST(self):
            got["body"] = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            got["auth"] = self.headers.get("X-Token")
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b'{"ok": true}')

        def log_message(self, *a):
            pass

    srv = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    import os

    os.environ["WEBHOOK_TEST_TOKEN"] = "segredo"
    t = mk_team(client)
    a = client.post("/api/agents", json={
        "name": "Hook", "runner": "webhook", "channel_id": t["id"],
        "config": {"url": f"http://127.0.0.1:{srv.server_port}/x", "headers": {"X-Token": "${WEBHOOK_TEST_TOKEN}"},
                   "body_template": '{"canal": "{{canal}}", "texto": "{{input}}"}'}}).json()
    # endereço interno é bloqueado por padrão (SSRF); numa instalação local libera com WEBHOOK_ALLOW_PRIVATE=1
    monkeypatch.delenv("WEBHOOK_ALLOW_PRIVATE", raising=False)
    run = client.post(f"/api/agents/{a['id']}/run", json={"input": 'diga "oi"'}).json()
    assert run["status"] == "error" and "WEBHOOK_ALLOW_PRIVATE" in run["error"] and "body" not in got
    monkeypatch.setenv("WEBHOOK_ALLOW_PRIVATE", "1")
    run = client.post(f"/api/agents/{a['id']}/run", json={"input": 'diga "oi"'}).json()
    srv.shutdown()
    assert run["status"] == "success", run
    assert got["body"] == {"canal": "Mistérios", "texto": 'diga "oi"'} and got["auth"] == "segredo"
    # segredo não é salvo no banco
    assert "segredo" not in json.dumps(client.get(f"/api/agents/{a['id']}").json())
    # variável fora da lista (ex.: o segredo do login) não sai pelo webhook
    os.environ["STUDIO_SECRET_TESTE"] = "nao-vaza"
    client.patch(f"/api/agents/{a['id']}", json={"config": {"url": f"http://127.0.0.1:{srv.server_port}/x",
                                                             "headers": {"X-Token": "${STUDIO_SECRET_TESTE}"}}})
    run = client.post(f"/api/agents/{a['id']}/run", json={}).json()
    assert run["status"] == "error" and "WEBHOOK_" in run["error"] and "nao-vaza" not in json.dumps(run)
    # URL inválida vira erro registrado (não exceção HTTP)
    client.patch(f"/api/agents/{a['id']}", json={"config": {"url": "ftp://x"}})
    run = client.post(f"/api/agents/{a['id']}/run", json={}).json()
    assert run["status"] == "error" and "URL" in run["error"]
    assert client.get(f"/api/agents/{a['id']}").json()["last_status"] == "error"


def test_script_runner_is_opt_in(client, monkeypatch):
    a = client.post("/api/agents/from-template", json={"template": "script"}).json()
    run = client.post(f"/api/agents/{a['id']}/run", json={}).json()
    assert run["status"] == "error" and "ALLOW_SCRIPT_AGENTS" in run["error"]
    monkeypatch.setenv("ALLOW_SCRIPT_AGENTS", "1")
    run = client.post(f"/api/agents/{a['id']}/run", json={"input": "teste"}).json()
    assert run["status"] == "success", run
    assert "Olá do script" in run["output"] and "teste" in run["output"]
    client.patch(f"/api/agents/{a['id']}", json={"config": {"script": "../../run.py"}})
    run = client.post(f"/api/agents/{a['id']}/run", json={}).json()
    assert run["status"] == "error" and "não encontrado" in run["error"]


def test_llm_without_credentials_records_error(client, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-invalida")
    monkeypatch.setenv("ANTHROPIC_BASE_URL", "http://127.0.0.1:9")  # nada escuta aqui: falha rápida, sem rede
    a = client.post("/api/agents/from-template", json={"template": "roteiro"}).json()
    assert a["config"]["model"] == "claude-opus-5-5"
    run = client.post(f"/api/agents/{a['id']}/run", json={"input": "tema"}).json()
    assert run["status"] == "error"


def test_scheduler_due(client):
    from app.services import agents as agents_svc

    a = client.post("/api/agents/from-template", json={"template": "alerts"}).json()
    client.patch(f"/api/agents/{a['id']}", json={"status": "active"})
    gen = client.app.dependency_overrides
    session = next(next(iter(gen.values()))())
    from datetime import UTC, datetime, timedelta

    from app.models import Agent

    ag = session.get(Agent, a["id"])
    ag.created_at = datetime.now(UTC).replace(tzinfo=None) - timedelta(hours=2)
    session.commit()
    assert agents_svc.due_agents(session) == [a["id"]]
    agents_svc.execute(session, a["id"], "", None, "interval")
    assert agents_svc.due_agents(session) == []
    session.close()


def test_migration_adds_columns(tmp_path):
    import sqlite3

    from app.db import init_db, make_engine

    db = tmp_path / "old.db"
    con = sqlite3.connect(db)
    con.execute("CREATE TABLE tasks (id INTEGER PRIMARY KEY, title VARCHAR(160))")
    con.commit()
    con.close()
    init_db(make_engine(f"sqlite:///{db}"))
    cols = [r[1] for r in sqlite3.connect(db).execute("PRAGMA table_info(tasks)")]
    assert "platform_id" in cols
