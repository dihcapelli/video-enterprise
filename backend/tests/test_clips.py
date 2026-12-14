"""Cortes: do vídeo longo para Shorts/Reels/TikToks como itens filhos."""
import json

import pytest
from app.services import clips as svc
from app.services import llm_provider

ROTEIRO = {"angulo_autoral": "A conta que ninguém faz", "fato_surpreendente": "Ele teria de correr a 3x a velocidade do som",
           "roteiro_longo": "Parte 1... Parte 2... Parte 3...", "roteiro_short": ""}
RESPOSTA = {"cortes": [
    {"titulo": "A conta que ninguém fez", "gancho": "Ele quebraria a barreira do som três vezes.",
     "roteiro": "Texto do corte 1", "trecho_origem": "o cálculo", "texto_na_tela": "3x o som",
     "chamada_para_o_longo": "A conta completa está no vídeo do canal."},
    {"titulo": "O detalhe do uniforme", "gancho": "Repare no uniforme.", "roteiro": "Texto do corte 2",
     "trecho_origem": "final", "texto_na_tela": "", "chamada_para_o_longo": ""},
    {"titulo": "", "roteiro": "sem título: descartado"},
]}


def _session(client):
    from app.db import get_session

    return next(client.app.dependency_overrides[get_session]())


def _setup(client, with_script=True):
    from app.models import StageOutput
    from app.models import now as utcnow

    me = client.get("/api/me").json()["director"]["id"]
    ch = client.post("/api/channels", json={"name": "Canal Cortes", "director_id": me}).json()
    pfs = client.get(f"/api/channels/{ch['id']}/platforms").json()
    tk = client.post(f"/api/channels/{ch['id']}/platforms", json={"platform": "tiktok"}).json()
    it = client.post("/api/items", json={"channel_id": ch["id"], "title": "Velocidade Flash", "format": "longo"}).json()
    if with_script:
        db = _session(client)
        db.add(StageOutput(item_id=it["id"], room="roteiro", stage_name="Roteiro", status="approved",
                           final_json=json.dumps(ROTEIRO), approved_at=utcnow()))
        db.commit()
    return me, ch, pfs[0], tk, it


@pytest.fixture
def no_engines(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.setattr(svc, "engines", lambda s: {"claude": False, "llm": False, "llm_label": ""})


def test_setup_reports_script_platforms_and_start_stage(client, no_engines):
    _, _, yt, tk, it = _setup(client)
    st = client.get(f"/api/items/{it['id']}/clips").json()
    assert st["has_script"] is True and st["clips"] == 0
    assert {p["id"] for p in st["platforms"]} >= {yt["id"], tk["id"]}
    assert st["start_stage"]  # etapa seguinte ao Roteiro (ou a primeira, sem roteiro no pipeline)


def test_manual_prompt_and_paste(client, no_engines):
    _, _, _, tk, it = _setup(client)
    r = client.post(f"/api/items/{it['id']}/clips/prompt", json={"quantidade": 2, "duracao_s": 45, "platform_ids": [tk["id"]]})
    text = r.json()["text"]
    assert "Sala de cortes" in text and "Parte 1... Parte 2" in text and '"duracao_s": 45' in text and "TikTok" in text
    pasted = "Aqui está:\n```json\n" + json.dumps(RESPOSTA, ensure_ascii=False) + "\n```"
    cortes = client.post(f"/api/items/{it['id']}/clips/parse", json={"resposta": pasted, "quantidade": 2}).json()["cortes"]
    assert [c["titulo"] for c in cortes] == ["A conta que ninguém fez", "O detalhe do uniforme"]
    assert client.post(f"/api/items/{it['id']}/clips/parse", json={"resposta": '{"outra": 1}'}).status_code == 422


def test_generate_without_engine_asks_for_manual(client, no_engines):
    _, _, _, _, it = _setup(client)
    r = client.post(f"/api/items/{it['id']}/clips/generate", json={"quantidade": 2})
    assert r.status_code == 409 and "manual" in r.json()["detail"]


def test_generate_with_llm_engine(client, monkeypatch):
    _, _, _, _, it = _setup(client)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.setattr(svc, "engines", lambda s: {"claude": False, "llm": True, "llm_label": "x"})
    seen = {}

    def fake_chat(session, messages, **kw):
        seen["system"], seen["user"] = messages[0]["content"], messages[1]["content"]
        return llm_provider.ChatResult(text=json.dumps(RESPOSTA), mode="api", model="m", ms=1)

    monkeypatch.setattr(svc.llm_provider, "chat", fake_chat)
    out = client.post(f"/api/items/{it['id']}/clips/generate", json={"quantidade": 3, "duracao_s": 30}).json()
    assert out["engine"] == "llm" and len(out["cortes"]) == 2  # o sem título é descartado
    assert "APENAS com um único objeto JSON" in seen["system"] and "Velocidade Flash" in seen["user"]


def test_create_children_with_dates_stage_and_link(client, no_engines):
    _, ch, yt, tk, it = _setup(client)
    body = {"cortes": [{**RESPOSTA["cortes"][0], "platform_id": tk["id"], "planned_publish_date": "2026-12-20"},
                       {**RESPOSTA["cortes"][1], "platform_id": yt["id"], "planned_publish_date": "2026-12-22"}]}
    r = client.post(f"/api/items/{it['id']}/clips", json=body)
    assert r.status_code == 201, r.text
    kids = r.json()["created"]
    assert [k["format"] for k in kids] == ["short", "short"]
    assert kids[0]["parent_id"] == it["id"] and kids[0]["parent_title"] == "Velocidade Flash"
    assert kids[0]["planned_publish_date"] == "2026-12-20" and kids[1]["platform_id"] == yt["id"]
    assert "Gancho (3 s): Ele quebraria" in kids[0]["description"] and "✂ Corte de: Velocidade Flash" in kids[0]["description"]
    start = client.get(f"/api/items/{it['id']}/clips").json()["start_stage"]
    board = client.get(f"/api/channels/{ch['id']}/board").json()
    col = next(c for c in board["columns"] if any(i["id"] == kids[0]["id"] for i in c["items"]))
    assert col["stage"]["name"] == start
    parent = next(i for c in board["columns"] for i in c["items"] if i["id"] == it["id"])
    assert parent["clips"] == 2
    # excluir o longo: os cortes ficam, sem a ligação
    assert client.delete(f"/api/items/{it['id']}").status_code == 204
    left = client.get(f"/api/items/{kids[0]['id']}").json()
    assert left["parent_id"] is None and left["parent_title"] == ""


def test_create_validations(client, no_engines):
    _, _, _, _, it = _setup(client)
    other = client.post("/api/channels", json={"name": "Outro"}).json()
    foreign = client.get(f"/api/channels/{other['id']}/platforms").json()[0]["id"]
    bad = client.post(f"/api/items/{it['id']}/clips", json={"cortes": [{"titulo": "x", "platform_id": foreign}]})
    assert bad.status_code == 422
    six = client.post(f"/api/items/{it['id']}/clips", json={"cortes": [{"titulo": f"c{i}"} for i in range(6)]})
    assert six.status_code == 422


def test_only_team_creates_clips(client, no_engines):
    from conftest import PASSWORD, login_as

    _, _, _, _, it = _setup(client)
    outro = client.post("/api/directors", json={"name": "Outro", "password": PASSWORD}).json()["id"]
    login_as(client, outro)
    assert client.post(f"/api/items/{it['id']}/clips", json={"cortes": [{"titulo": "x"}]}).status_code == 403
    assert client.post(f"/api/items/{it['id']}/clips/prompt", json={}).status_code == 403


def test_setup_without_script(client, no_engines):
    _, _, _, _, it = _setup(client, with_script=False)
    assert client.get(f"/api/items/{it['id']}/clips").json()["has_script"] is False
    text = client.post(f"/api/items/{it['id']}/clips/prompt", json={}).json()["text"]
    assert '"tem_roteiro_aprovado": false' in text
