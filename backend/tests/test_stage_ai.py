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

PRODUCAO = {
    "estilo_visual_resumo": "flat",
    "biblioteca_assets": [{"id": "velocista", "tipo": "personagem", "descricao": "genérico", "prompt_imagem": "flat..."}],
    "plano_longo": [{"n": 1, "inicio_s": 0, "duracao_s": 6, "narracao": "Correr a Mach 3 cozinha você.",
                     "tipo_visual": "animacao_2d", "cena": "pista", "prompt_imagem": "flat 2D..."}],
    "plano_short": [], "declarar_ia": False,
}
EDICAO = {
    "resumo_edicao": "ágil",
    "narracao_longo": [{"cena": 1, "texto": "Correr a *Mach 3* [pausa] cozinha você inteirinho, do cabelo ao pé."},
                       {"cena": 2, "texto": "E nem sobra o tênis."}],
    "timeline_longo": [{"cena": 2, "inicio_s": 6, "fim_s": 10}, {"cena": 1, "inicio_s": 0, "fim_s": 6}],
    "narracao_short": [], "timeline_short": [],
    "pontos_para_revisao": ["conferir o frame"],
}

REVISAO = {"veredito": "pronto", "resumo": "ok", "checagem_de_fatos": [], "riscos": [],
           "roteiro_de_conferencia": [{"trecho": "0:00–0:10", "conferir": "número na tela"}],
           "pontos_pendentes": ["fonte da conta"]}


def _setup(client):
    p = client.post("/api/pipelines/animation-2d")
    assert p.status_code == 201, p.text
    p = p.json()
    assert [s["name"] for s in p["stages"]][:4] == ["Pesquisa", "Roteiro", "Embalagem", "Plano de animação"]
    assert len(p["stages"]) == 7 and all(s["agent_id"] for s in p["stages"])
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

    # Plano de animação -> Animação/Edição (sala de Edição) -> Revisão (sala de Revisão)
    work = client.get(f"/api/items/{it['id']}/stage-work").json()
    assert work["stage"]["name"] == "Plano de animação" and work["room"] == "producao"
    prod = client.post(f"/api/items/{it['id']}/stage-work/paste", json={"objeto": PRODUCAO}).json()
    assert client.post(f"/api/stage-outputs/{prod['id']}/approve", json={}).status_code == 200
    work = client.get(f"/api/items/{it['id']}/stage-work").json()
    assert work["stage"]["name"] == "Animação / Edição" and work["room"] == "edicao"
    assert work["agent"]["name"] == "Sala de Edição" and work["room_info"]["approval"] == "Conferir o pacote de edição"
    r = client.post(f"/api/items/{it['id']}/stage-work/prompt", json={}).json()
    assert "Sala de Edição" in r["text"] and "Regras comuns" in r["text"]
    entrada = json.loads(r["text"].split("```json\n")[-1].rsplit("\n```", 1)[0])
    ap = entrada["etapas_aprovadas"]
    assert ap["roteiro"] == {"angulo_autoral": "Física do dia a dia", "fato_surpreendente": None, "fontes": [],
                             "pontos_a_verificar": None}
    assert ap["producao"]["biblioteca_assets"] == [{"id": "velocista", "tipo": "personagem", "descricao": "genérico"}]
    assert "prompt_imagem" not in ap["producao"]["plano_longo"][0]
    assert ap["producao"]["plano_longo"][0]["narracao"] == PRODUCAO["plano_longo"][0]["narracao"]
    ed = client.post(f"/api/items/{it['id']}/stage-work/paste", json={"objeto": EDICAO}).json()
    vs = client.get(f"/api/items/{it['id']}/stage-work").json()["versions"]
    srt = vs[0]["content"]["legendas_srt_longo"]
    assert srt.startswith("1\n00:00:00,000 --> ") and "[pausa]" not in srt and "*" not in srt
    assert "\n00:00:06,000 --> 00:00:10,000\nE nem sobra o tênis.\n" in srt
    assert "legendas_srt_short" not in vs[0]["content"]
    assert client.post(f"/api/stage-outputs/{ed['id']}/approve", json={}).json()["xp_awarded"] == 25
    # Revisão: recebe o pacote de edição sem as legendas, o plano sem a narração repetida e a embalagem
    work = client.get(f"/api/items/{it['id']}/stage-work").json()
    assert work["stage"]["name"] == "Revisão" and work["room"] == "revisao"
    assert work["agent"]["name"] == "Sala de Revisão"
    r = client.post(f"/api/items/{it['id']}/stage-work/prompt", json={}).json()
    assert "Sala de Revisão" in r["text"] and "roteiro_de_conferencia" in r["text"]
    entrada = json.loads(r["text"].split("```json\n")[-1].rsplit("\n```", 1)[0])
    ap = entrada["etapas_aprovadas"]
    assert ap["edicao"]["narracao_longo"] == EDICAO["narracao_longo"] and "legendas_srt_longo" not in ap["edicao"]
    assert ap["edicao"]["timeline_longo"][0] == {"cena": 2, "inicio_s": 6, "fim_s": 10, "texto_na_tela": None}
    assert "narracao" not in ap["producao"]["plano_longo"][0] and ap["producao"]["plano_longo"][0]["cena"] == "pista"
    assert ap["embalagem"]["titulo_escolhido"] == "Você não aguentaria correr assim"
    assert ap["roteiro"]["angulo_autoral"] == "Física do dia a dia"
    rv = client.post(f"/api/items/{it['id']}/stage-work/paste", json={"objeto": REVISAO}).json()
    assert client.post(f"/api/stage-outputs/{rv['id']}/approve", json={}).json()["xp_awarded"] == 10
    # Publicação recebe só o resumo do pacote de edição e da revisão
    r = client.post(f"/api/items/{it['id']}/stage-work/prompt", json={}).json()
    entrada = json.loads(r["text"].split("```json\n")[-1].rsplit("\n```", 1)[0])
    assert entrada["etapas_aprovadas"]["edicao"] == {"pontos_para_revisao": ["conferir o frame"]}
    assert entrada["etapas_aprovadas"]["revisao"] == {"veredito": "pronto", "pontos_pendentes": ["fonte da conta"]}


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


def test_build_srt_splits_long_scenes_and_skips_bad_rows():
    texto = "palavra " * 20
    srt = stage_ai.build_srt([{"cena": 1, "texto": texto}, {"cena": 2, "texto": "sem tempo"}],
                             [{"cena": 1, "inicio_s": 0, "fim_s": 10}, {"cena": 2, "inicio_s": "x"}, "lixo"])
    blocos = srt.strip().split("\n\n")
    assert len(blocos) == 2 and blocos[-1].split("\n")[1].endswith("--> 00:00:10,000")
    assert all(len(linha) <= stage_ai.SRT_LINE + 8 for b in blocos for linha in b.split("\n")[2:])
    assert stage_ai.build_srt(None, None) == ""


def test_build_srt_breaks_at_sentence_end_and_commas():
    texto = ("Você está num deserto do tamanho de um planeta. Nenhuma árvore, nenhuma alga, nenhum lago. "
             "Uma pessoa consome cerca de quinhentos e cinquenta litros de oxigênio puro por dia, "
             "e ninguém percebe porque isso acontece o tempo inteiro.")
    srt = stage_ai.build_srt([{"cena": 1, "texto": texto}], [{"cena": 1, "inicio_s": 0, "fim_s": 20}])
    legendas = [" ".join(b.split("\n")[2:]) for b in srt.strip().split("\n\n")]
    assert legendas[:2] == ["Você está num deserto do tamanho de um planeta.", "Nenhuma árvore, nenhuma alga, nenhum lago."]
    assert legendas[2].endswith("por dia,") and legendas[3].startswith("e ninguém")
    assert all(len(linha) <= stage_ai.SRT_LINE + 8 for b in srt.strip().split("\n\n") for linha in b.split("\n")[2:])


def _db(client):
    from app.db import get_session
    return next(client.app.dependency_overrides[get_session]())


def test_link_new_rooms_upgrades_installed_pipeline_once(client):
    from app.models import AppSetting

    p = client.post("/api/pipelines/animation-2d").json()
    ed, rv = p["stages"][4], p["stages"][5]
    # simula um banco de antes das salas novas: etapas sem agente, salas inexistentes e sem as marcas de upgrade
    for st in (ed, rv):
        assert client.delete(f"/api/agents/{st['agent_id']}").status_code == 204
    s = _db(client)
    for room in ("edicao", "revisao"):
        assert s.get(AppSetting, stage_ai.upgrade_key(room)) is not None  # o bootstrap de um banco novo já marca
        s.delete(s.get(AppSetting, stage_ai.upgrade_key(room)))
    s.commit()
    assert stage_ai.link_new_rooms(s) == ["edicao", "revisao"]
    s.close()
    stages = client.get(f"/api/pipelines/{p['id']}").json()["stages"]
    agents = {a["id"]: a for a in client.get("/api/agents").json()}
    assert agents[stages[4]["agent_id"]]["config"]["room"] == "edicao"
    assert agents[stages[5]["agent_id"]]["config"]["room"] == "revisao" and agents[stages[5]["agent_id"]]["status"] == "active"
    # o diretor tira o agente: não é religado no próximo start
    client.patch(f"/api/stages/{rv['id']}", json={"agent_id": None})
    s = _db(client)
    assert stage_ai.link_new_rooms(s) == []
    s.close()
    assert client.get(f"/api/pipelines/{p['id']}").json()["stages"][5]["agent_id"] is None


def test_package_lists_approved_sections_in_order(client):
    _p, ch, it = _setup(client)
    assert client.get("/api/package").json() == []
    v = client.post(f"/api/items/{it['id']}/stage-work/paste", json={"objeto": IDEIAS}).json()
    client.post(f"/api/stage-outputs/{v['id']}/approve", json={"use_title": False, "keep_others": False})
    rot = client.post(f"/api/items/{it['id']}/stage-work/paste", json={"objeto": ROTEIRO}).json()
    client.post(f"/api/stage-outputs/{rot['id']}/approve", json={})
    emb = client.post(f"/api/items/{it['id']}/stage-work/paste", json={"objeto": EMBALAGEM}).json()
    client.post(f"/api/stage-outputs/{emb['id']}/approve", json={"use_title": False})
    prod = client.post(f"/api/items/{it['id']}/stage-work/paste", json={"objeto": PRODUCAO}).json()
    client.post(f"/api/stage-outputs/{prod['id']}/approve", json={})
    ed = client.post(f"/api/items/{it['id']}/stage-work/paste", json={"objeto": EDICAO}).json()
    client.post(f"/api/stage-outputs/{ed['id']}/approve", json={})

    lst = client.get("/api/package").json()
    assert [x["id"] for x in lst] == [it["id"]] and lst[0]["channel"] == "Poderes"
    assert lst[0]["rooms"] == ["pesquisa", "roteiro", "embalagem", "producao", "edicao"]
    assert lst[0]["stage"] == "Revisão" and lst[0]["status"] == "active"
    assert client.get(f"/api/package?channel_id={ch['id'] + 99}").json() == []

    pk = client.get(f"/api/items/{it['id']}/package").json()
    assert [s["room"] for s in pk["sections"]] == ["pesquisa", "roteiro", "embalagem", "producao", "edicao"]
    assert pk["sections"][0]["content"] == {"ideia_escolhida": IDEIAS["ideias"][1]}
    assert pk["sections"][2]["content"]["titulo_escolhido"] == "Você não aguentaria correr assim"
    assert "titulos" not in pk["sections"][2]["content"]
    assert pk["sections"][3]["content"]["biblioteca_assets"][0]["prompt_imagem"] == "flat..."
    assert pk["sections"][4]["content"]["legendas_srt_longo"].startswith("1\n00:00:00,000")
    assert pk["sections"][4]["approved_by"] == "Teste" and pk["item"]["channel"] == "Poderes"
    assert client.get("/api/items/999999/package").status_code == 404


def _full_run(client, until="revisao"):
    """Aprova as salas na ordem até `until` (inclusive) e devolve o item."""
    _p, ch, it = _setup(client)
    steps = [("pesquisa", IDEIAS, {"use_title": False, "keep_others": False}), ("roteiro", ROTEIRO, {}),
             ("embalagem", EMBALAGEM, {"use_title": False}), ("producao", PRODUCAO, {}), ("edicao", EDICAO, {}),
             ("revisao", REVISAO, {})]
    for room, obj, kw in steps:
        v = client.post(f"/api/items/{it['id']}/stage-work/paste", json={"objeto": obj}).json()
        assert client.post(f"/api/stage-outputs/{v['id']}/approve", json=kw).status_code == 200
        if room == until:
            break
    return ch, it


def _rooms(client, item_id):
    return [s["room"] for s in client.get(f"/api/items/{item_id}/package").json()["sections"]]


def _stage(client, item_id):
    return client.get(f"/api/items/{item_id}/stage-work").json()["stage"]["name"]


@pytest.mark.parametrize("room,stage", [("roteiro", "Roteiro"), ("embalagem", "Embalagem"),
                                        ("producao", "Plano de animação"), ("edicao", "Animação / Edição")])
def test_remove_stage_keeps_earlier_ones_and_moves_item_back(client, room, stage):
    _ch, it = _full_run(client)  # item na Publicação, 6 etapas aprovadas
    antes = _rooms(client, it["id"])
    r = client.post(f"/api/items/{it['id']}/package/remove", json={"room": room}).json()
    assert r["moved"] is True and r["stage"] == stage and r["removed"] == 1
    depois = _rooms(client, it["id"])
    assert depois == [x for x in antes if x != room]  # anteriores (e posteriores) continuam aprovadas
    assert depois[: antes.index(room)] == antes[: antes.index(room)]
    assert _stage(client, it["id"]) == stage
    # a sala da etapa recebe as anteriores aprovadas e a versão removida aparece como REMOVIDA no histórico
    work = client.get(f"/api/items/{it['id']}/stage-work").json()
    assert work["versions"][0]["status"] == "removed"
    p = client.post(f"/api/items/{it['id']}/stage-work/prompt", json={}).json()
    entrada = json.loads(p["text"].split("```json\n")[-1].rsplit("\n```", 1)[0])
    assert set(antes[: antes.index(room)]) <= set(entrada["etapas_aprovadas"]) and room not in entrada["etapas_aprovadas"]


def test_remove_stage_ahead_of_item_does_not_move_and_clear_all(client):
    _ch, it = _full_run(client, until="roteiro")  # item na Embalagem
    _ch2, it2 = _ch, it
    # remover uma etapa que o item ainda não passou não o move (ex.: Embalagem sem aprovação = nada a remover)
    assert client.post(f"/api/items/{it['id']}/package/remove", json={"room": "embalagem"}).status_code == 404
    r = client.post(f"/api/items/{it['id']}/package/remove", json={"room": "pesquisa"}).json()
    assert r["moved"] and r["stage"] == "Pesquisa" and _rooms(client, it2["id"]) == ["roteiro"]
    # agora o item está na Pesquisa: remover o Roteiro (depois dele) não o move
    r = client.post(f"/api/items/{it['id']}/package/remove", json={"room": "roteiro"}).json()
    assert r["moved"] is False and _stage(client, it["id"]) == "Pesquisa" and _rooms(client, it["id"]) == []


def test_clear_all_and_published_item_reopens(client):
    from app.models import StageOutput

    _ch, it = _full_run(client)
    s = _db(client)
    assert s.query(StageOutput).filter_by(item_id=it["id"], status="approved").count() == 6
    s.close()
    r = client.post(f"/api/items/{it['id']}/package/remove", json={}).json()
    assert r["removed"] == 6 and r["moved"] and r["stage"] == "Pesquisa"
    assert _rooms(client, it["id"]) == [] and all(x["id"] != it["id"] for x in client.get("/api/package").json())
    s = _db(client)
    assert s.query(StageOutput).filter_by(item_id=it["id"], status="removed").count() == 6  # nada apagado do banco
    s.close()


def test_remove_from_published_item_reopens_it(client):
    _ch, it = _full_run(client, until="producao")
    s = _db(client)
    from app.models import ProductionItem
    row = s.get(ProductionItem, it["id"])
    row.status = "done"
    s.commit()
    s.close()
    r = client.post(f"/api/items/{it['id']}/package/remove", json={"room": "embalagem"}).json()
    assert r["moved"] and r["stage"] == "Embalagem" and r["item"]["status"] == "active"
    assert _rooms(client, it["id"]) == ["pesquisa", "roteiro", "producao"]
    secs = client.get(f"/api/items/{it['id']}/package").json()["sections"]
    assert [x["n"] for x in secs] == [1, 2, 4]  # o número segue a etapa da esteira


def test_only_team_owner_removes_approved(client):
    _ch, it = _full_run(client, until="roteiro")
    b = client.post("/api/directors", json={"name": "Bia", "password": "outra123"}).json()
    tok_a = client.headers["Authorization"]
    client.patch(f"/api/items/{it['id']}", json={"director_id": b["id"]})  # B é o responsável, não o dono
    client.headers["Authorization"] = "Bearer " + client.post(
        "/api/auth/login", json={"director_id": b["id"], "password": "outra123"}).json()["token"]
    assert client.get(f"/api/items/{it['id']}/package").json()["can_manage"] is False
    assert client.post(f"/api/items/{it['id']}/package/remove", json={"room": "roteiro"}).status_code == 403
    client.headers["Authorization"] = tok_a
    assert client.get(f"/api/items/{it['id']}/package").json()["can_manage"] is True
