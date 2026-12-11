"""Esteira com IA por etapa: pipeline pronto, modo manual, versões, aprovação com escolha e XP."""
import json

import pytest
from app.services import stage_ai
from test_auth_permissions import as_, setup_two

IDEIAS = {
    "ideias": [
        {"titulo": "Por que você NÃO ia querer supervelocidade", "descricao": "O atrito te cozinha.",
         "pergunta_central": "Dá para correr a Mach 3?"},
        {"titulo": "O Infinito explicado com física", "descricao": "Paradoxo de Zenão na prática."},
    ],
    "recomendadas": [1, 0],
    "recomendacao": "A segunda tem o outlier mais forte.",
}
ROTEIRO = {"angulo_autoral": "Física do dia a dia", "roteiro_longo": "Gancho... [DIRETOR: piada]", "fontes": []}
EMBALAGEM = {
    "titulos": [{"texto": "Velocidade te mata", "formula": "x", "por_que": "y"},
                {"texto": "Você não aguentaria correr assim", "formula": "x", "por_que": "y"}],
    "thumbs": [{"nome": "Faíscas"}, {"nome": "Rosto em choque"}],
    "recomendacao": {"titulo": 1, "thumb": 0, "por_que": "z"},
    "prompt_imagem": "flat 2D vector...",
    "declarar_ia": False,
}


def _setup(client):
    p = client.post("/api/pipelines/animation-2d")
    assert p.status_code == 201, p.text
    p = p.json()
    assert [s["name"] for s in p["stages"]][:4] == ["Pesquisa", "Roteiro", "Embalagem", "Plano de animação"]
    assert all(s["agent_id"] for s in p["stages"][:4]) and p["stages"][4]["agent_id"] is None
    ch = client.post("/api/channels", json={"name": "Poderes", "niche": "ciência",
                                            "briefing": {"idioma": "pt-BR", "tom_de_voz": "leve", "numero_ideias": 6,
                                                         "campo_estranho": "some"}}).json()
    assert ch["briefing"] == {"idioma": "pt-BR", "tom_de_voz": "leve", "numero_ideias": 6}
    assert client.put(f"/api/channels/{ch['id']}/pipeline", json={"pipeline_id": p["id"]}).status_code == 200
    it = client.post("/api/items", json={"channel_id": ch["id"], "title": "Ideia nova", "format": "longo",
                                         "description": "poderes de velocidade"}).json()
    assert it["format"] == "longo" and it["stage_id"] == p["stages"][0]["id"]
    return p, ch, it


def test_pipeline_install_reuses_agents_and_refuses_duplicate(client):
    p, _, _ = _setup(client)
    assert client.post("/api/pipelines/animation-2d").status_code == 409
    agents = client.get("/api/agents").json()
    rooms = sorted(a["config"].get("room") for a in agents if a["config"].get("room"))
    assert rooms == sorted(stage_ai.ROOMS)  # uma de cada, ativas
    assert all(a["status"] == "active" for a in agents if a["config"].get("room"))
    # board expõe o agente da etapa; clonar o pipeline copia o agente
    clone = client.post("/api/pipelines", json={"name": "Cópia", "clone_from": p["id"]}).json()
    assert [s["agent_id"] for s in clone["stages"]] == [s["agent_id"] for s in p["stages"]]
    # desligar o agente de uma etapa (null) e religar
    st = p["stages"][1]
    assert client.patch(f"/api/stages/{st['id']}", json={"agent_id": None}).json()["agent_id"] is None
    assert client.patch(f"/api/stages/{st['id']}", json={"agent_id": 99999}).status_code == 422
    assert client.patch(f"/api/stages/{st['id']}", json={"agent_id": st["agent_id"]}).json()["agent_id"] == st["agent_id"]
    # excluir o agente devolve a etapa ao modo manual
    assert client.delete(f"/api/agents/{st['agent_id']}").status_code == 204
    assert client.get(f"/api/pipelines/{p['id']}").json()["stages"][1]["agent_id"] is None


def test_manual_prompt_paste_versions_and_approval_with_choice(client):
    p, _ch, it = _setup(client)
    work = client.get(f"/api/items/{it['id']}/stage-work").json()
    assert work["room"] == "pesquisa" and work["agent"]["name"] == "Sala de Pesquisa"
    assert work["versions"] == [] and work["can_edit"] and work["room_info"]["choice"] == "ideia"

    r = client.post(f"/api/items/{it['id']}/stage-work/prompt", json={}).json()
    assert "Sala de Pesquisa" in r["text"] and "Regras comuns" in r["text"] and "Modo manual" in r["text"]
    entrada = json.loads(r["text"].split("```json\n")[-1].rsplit("\n```", 1)[0])
    assert entrada["briefing"]["numero_ideias"] == 6 and entrada["tema_sugerido"] == "poderes de velocidade"
    assert entrada["canal"]["diretores"] == ["Teste"] and entrada["video"]["formato"] == "longo"
    assert "sócio" not in r["text"].lower()

    # colar: com texto e cercas em volta, e vírgula sobrando
    colado = "Claro! Aqui está:\n```json\n" + json.dumps(IDEIAS, ensure_ascii=False)[:-1] + ",}\n```\nAbraços"
    v1 = client.post(f"/api/items/{it['id']}/stage-work/paste", json={"resposta": colado})
    assert v1.status_code == 201, v1.text
    bad = client.post(f"/api/items/{it['id']}/stage-work/paste", json={"resposta": "sem json aqui"})
    assert bad.status_code == 422
    # refazer com feedback: versão 2 recebe a anterior e o feedback no prompt
    r = client.post(f"/api/items/{it['id']}/stage-work/prompt", json={"feedback": "mais história"}).json()
    entrada = json.loads(r["text"].split("```json\n")[-1].rsplit("\n```", 1)[0])
    assert entrada["feedback"] == "mais história" and entrada["versao_anterior"]["recomendadas"] == [1, 0]
    v2 = client.post(f"/api/items/{it['id']}/stage-work/paste",
                     json={"objeto": IDEIAS, "feedback": "mais história"}).json()
    assert v2["version"] == 2
    vs = client.get(f"/api/items/{it['id']}/stage-work").json()["versions"]
    assert [(v["version"], v["source"]) for v in vs] == [(2, "diretor"), (1, "manual")]
    assert vs[0]["default_choice"] == {"ideia": 1}

    # editar e descartar
    edited = {**IDEIAS, "recomendacao": "editado"}
    assert client.patch(f"/api/stage-outputs/{vs[1]['id']}", json={"content": edited}).status_code == 200
    assert client.post(f"/api/stage-outputs/{vs[1]['id']}/discard").json()["status"] == "discarded"
    assert client.patch(f"/api/stage-outputs/{vs[1]['id']}", json={"content": edited}).status_code == 409

    # aprovar: escolha inválida, depois a recomendada (padrão) -> título do card, XP e avanço
    assert client.post(f"/api/stage-outputs/{v2['id']}/approve", json={"choice": {"ideia": 9}}).status_code == 422
    r = client.post(f"/api/stage-outputs/{v2['id']}/approve", json={})
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["xp_awarded"] == 5 and out["item"]["stage_id"] == p["stages"][1]["id"]
    assert out["item"]["title"] == "O Infinito explicado com física"
    assert out["item"]["description"].startswith("Paradoxo de Zenão") and "Pauta original: poderes" in out["item"]["description"]
    hist = client.get(f"/api/items/{it['id']}/thread").json()["history"]
    assert [h["action"] for h in hist][:2] == ["advanced", "renamed"]
    assert hist[1]["from_stage"] == "Ideia nova"
    assert client.post(f"/api/stage-outputs/{v2['id']}/approve", json={}).status_code == 409

    # Roteiro: recebe só a ideia escolhida da Pesquisa
    r = client.post(f"/api/items/{it['id']}/stage-work/prompt", json={}).json()
    assert "Sala de Roteiro" in r["text"] and "[DIRETOR: …]" in r["text"]
    entrada = json.loads(r["text"].split("```json\n")[-1].rsplit("\n```", 1)[0])
    assert entrada["etapas_aprovadas"] == {"pesquisa": {"ideia_escolhida": IDEIAS["ideias"][1]}}
    assert "briefing" not in entrada and "versao_anterior" not in entrada
    rot = client.post(f"/api/items/{it['id']}/stage-work/paste", json={"objeto": ROTEIRO}).json()
    out = client.post(f"/api/stage-outputs/{rot['id']}/approve", json={}).json()
    assert out["xp_awarded"] == 15

    # Embalagem: escolha de título e thumb; sem usar como título do card
    emb = client.post(f"/api/items/{it['id']}/stage-work/paste", json={"objeto": EMBALAGEM}).json()
    out = client.post(f"/api/stage-outputs/{emb['id']}/approve",
                      json={"choice": {"thumb": 1}, "use_title": False}).json()
    assert out["item"]["title"] == "O Infinito explicado com física"
    r = client.post(f"/api/items/{it['id']}/stage-work/prompt", json={}).json()
    entrada = json.loads(r["text"].split("```json\n")[-1].rsplit("\n```", 1)[0])
    assert entrada["etapas_aprovadas"]["embalagem"] == {
        "titulo_escolhido": "Você não aguentaria correr assim", "thumb_escolhida": {"nome": "Rosto em choque"},
        "prompt_imagem": "flat 2D vector...", "declarar_ia": False}
    assert entrada["etapas_aprovadas"]["roteiro"]["angulo_autoral"] == "Física do dia a dia"

    # retrabalho + reaprovar não duplica XP
    client.post(f"/api/items/{it['id']}/back")
    emb2 = client.post(f"/api/items/{it['id']}/stage-work/paste", json={"objeto": EMBALAGEM}).json()
    assert emb2["version"] == 2
    assert client.post(f"/api/stage-outputs/{emb2['id']}/approve", json={}).json()["xp_awarded"] == 0

    # Animação/Edição não tem agente
    work = client.get(f"/api/items/{it['id']}/stage-work").json()
    assert work["stage"]["name"] == "Plano de animação" and work["room"] == "producao"
    client.post(f"/api/items/{it['id']}/advance")
    work = client.get(f"/api/items/{it['id']}/stage-work").json()
    assert work["agent"] is None and work["versions"] == []
    assert client.post(f"/api/items/{it['id']}/stage-work/prompt", json={}).status_code == 409


def test_generation_with_api_runs_in_background_and_notifies(client, monkeypatch):
    _p, _ch, it = _setup(client)
    seen = {}

    def fake(agent, system, entrada):
        seen["system"], seen["entrada"] = system, entrada
        return IDEIAS, json.dumps(IDEIAS)

    monkeypatch.setattr(stage_ai, "call_model", fake)
    r = client.post(f"/api/items/{it['id']}/stage-work/generate", json={"feedback": "foco em anime"})
    assert r.status_code == 202, r.text
    assert "Sala de Pesquisa" in seen["system"] and seen["entrada"]["feedback"] == "foco em anime"
    v = client.get(f"/api/items/{it['id']}/stage-work").json()["versions"][0]
    assert v["status"] == "draft" and v["source"] == "ia" and v["content"]["recomendadas"] == [1, 0]
    # o aviso vai para quem pediu: o próprio diretor (não é ator do aviso, quem termina é o agente)
    n = client.get("/api/notifications").json()["items"][0]
    assert n["type"] == "stage_ai_ready" and "Pesquisa v1" in n["title"]

    def boom(agent, system, entrada):
        from app.services.errors import Invalid
        raise Invalid("Nenhuma credencial encontrada.")

    monkeypatch.setattr(stage_ai, "call_model", boom)
    client.post(f"/api/items/{it['id']}/stage-work/generate", json={})
    v = client.get(f"/api/items/{it['id']}/stage-work").json()["versions"][0]
    assert v["version"] == 2 and v["status"] == "error" and "credencial" in v["error"]
    assert client.post(f"/api/stage-outputs/{v['id']}/approve", json={}).status_code == 409


def test_running_guard_and_stale_run(client):
    from datetime import timedelta

    from app.models import StageOutput

    p, _ch, it = _setup(client)
    db = client.app.dependency_overrides[next(iter(client.app.dependency_overrides))]().__next__()
    agent_id = p["stages"][0]["agent_id"]
    o = StageOutput(item_id=it["id"], stage_id=p["stages"][0]["id"], stage_name="Pesquisa", room="pesquisa",
                    version=1, agent_id=agent_id, status="running")
    db.add(o)
    db.commit()
    r = client.post(f"/api/items/{it['id']}/stage-work/generate", json={})
    assert r.status_code == 409 and "trabalhando" in r.json()["detail"]
    o.created_at = o.created_at - timedelta(hours=1)
    db.commit()
    v = client.get(f"/api/items/{it['id']}/stage-work").json()["versions"][0]
    assert v["status"] == "error" and "reiniciado" in v["error"]
    db.close()


def test_permissions_and_blocked(client):
    _a, tok_a, _b, tok_b = setup_two(client)
    _p, _ch, it = _setup(client)
    v = client.post(f"/api/items/{it['id']}/stage-work/paste", json={"objeto": IDEIAS}).json()
    as_(client, tok_b)  # Bia não é do time: vê, mas não trabalha na etapa
    work = client.get(f"/api/items/{it['id']}/stage-work").json()
    assert work["can_edit"] is False and len(work["versions"]) == 1
    assert client.post(f"/api/items/{it['id']}/stage-work/prompt", json={}).status_code == 403
    assert client.post(f"/api/stage-outputs/{v['id']}/approve", json={}).status_code == 403
    as_(client, tok_a)
    client.post(f"/api/items/{it['id']}/block", json={"reason": "esperando"})
    r = client.post(f"/api/stage-outputs/{v['id']}/approve", json={})
    assert r.status_code == 409 and "bloqueado" in r.json()["detail"]


def test_briefing_validation_and_item_format(client):
    r = client.post("/api/channels", json={"name": "X", "briefing": {"numero_ideias": 99}})
    assert r.status_code == 422
    ch = client.post("/api/channels", json={"name": "Y"}).json()
    assert ch["briefing"] == {}
    r = client.patch(f"/api/channels/{ch['id']}", json={"briefing": {"tema": " Física ", "idioma": ""}})
    assert r.json()["briefing"] == {"tema": "Física"}
    it = client.post("/api/items", json={"channel_id": ch["id"], "title": "A"}).json()
    assert it["format"] == ""
    assert client.patch(f"/api/items/{it['id']}", json={"format": "short"}).json()["format"] == "short"
    assert client.patch(f"/api/items/{it['id']}", json={"format": "vertical"}).status_code == 422
    # sem agente na etapa do pipeline padrão
    assert client.get(f"/api/items/{it['id']}/stage-work").json()["agent"] is None


@pytest.mark.parametrize("texto", ["```json\n{\"a\": 1}\n```", "texto {\"a\": 1} fim", "{\"a\": [1, 2,],}"])
def test_parse_pasted(texto):
    assert stage_ai.parse_pasted(texto)["a"] in (1, [1, 2])


def test_migration_adds_esteira_columns(tmp_path):
    import sqlite3

    from app.db import init_db, make_engine

    db = tmp_path / "old.db"
    con = sqlite3.connect(db)
    con.execute("CREATE TABLE pipeline_stages (id INTEGER PRIMARY KEY, name VARCHAR(60))")
    con.execute("CREATE TABLE channels (id INTEGER PRIMARY KEY, name VARCHAR(80))")
    con.execute("CREATE TABLE production_items (id INTEGER PRIMARY KEY, title VARCHAR(160))")
    con.execute("INSERT INTO channels (name) VALUES ('antigo')")
    con.commit()
    con.close()
    init_db(make_engine(f"sqlite:///{db}"))
    con = sqlite3.connect(db)

    def cols(t):
        return [r[1] for r in con.execute(f"PRAGMA table_info({t})")]

    assert "agent_id" in cols("pipeline_stages") and "briefing" in cols("channels") and "format" in cols("production_items")
    assert con.execute("SELECT briefing FROM channels").fetchone()[0] == "{}"
    assert "stage_outputs" in [r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")]
