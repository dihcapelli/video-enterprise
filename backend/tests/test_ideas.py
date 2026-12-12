"""Banco de ideias, outliers e insights, e a ligação com a esteira (Pesquisa e Embalagem)."""
import json

from app.services import youtube as yt
from test_auth_permissions import as_, setup_two
from test_performance import FakeYT, video
from test_stage_ai import EMBALAGEM, IDEIAS, _setup


def _entrada(client, item_id):
    r = client.post(f"/api/items/{item_id}/stage-work/prompt", json={}).json()
    return json.loads(r["text"].split("```json\n")[-1].rsplit("\n```", 1)[0])


def test_outlier_from_link_with_youtube(client, monkeypatch):
    ch = client.post("/api/channels", json={"name": "Poderes", "niche": "ciência"}).json()
    # vídeo de referência: 6000 views; uploads do canal dele (longos) com mediana 300 → 20×
    fake = FakeYT(extra=[video("refvideo000", 6000, 40, 700)])
    monkeypatch.setenv("YOUTUBE_API_KEY", "AIzaSyA1234567890abcdefghijklmnop")
    monkeypatch.setattr(yt, "client", lambda **_: fake)
    r = client.post("/api/outliers", json={"url": "https://youtu.be/refvideo000", "channel_id": ch["id"],
                                           "notes": "Thumb: rosto em choque · gatilho: consequência"})
    assert r.status_code == 201, r.text
    o = r.json()
    assert o["origin"] == "youtube" and o["views"] == 6000 and o["kind"] == "longo"
    assert o["base"] == 350.0 and o["multiplier"] == 17.1  # mediana dos 6 longos do canal (sem contar o próprio)
    assert o["niche"] == "ciência" and o["channel_name"] == "Poderes" and o["notes"].startswith("Thumb")
    assert o["year"] is not None and fake.units == 4
    assert client.post("/api/outliers", json={"url": "https://youtu.be/refvideo000", "channel_id": ch["id"]}).status_code == 409
    # Short é comparado só com Shorts do canal de referência
    fake.db["refshort000"] = video("refshort000", 10000, 30, 50)
    s = client.post("/api/outliers", json={"url": "https://www.youtube.com/shorts/refshort000", "niche": "ciência"}).json()
    assert s["kind"] == "short" and s["base"] == 2000.0 and s["multiplier"] == 5.0
    # reler: views novas
    fake.db["refvideo000"]["statistics"]["viewCount"] = "7000"
    assert client.post(f"/api/outliers/{o['id']}/refresh").json()["views"] == 7000
    # filtros e ordem (maior multiplicador primeiro)
    assert [x["youtube_id"] for x in client.get("/api/outliers").json()] == ["refvideo000", "refshort000"]
    assert [x["kind"] for x in client.get("/api/outliers", params={"kind": "short"}).json()] == ["short"]
    assert client.get("/api/outliers", params={"q": "choque"}).json()[0]["id"] == o["id"]


def test_outlier_manual_without_key(client, monkeypatch):
    monkeypatch.delenv("YOUTUBE_API_KEY", raising=False)
    r = client.post("/api/outliers", json={"url": "https://www.tiktok.com/@x/video/1", "title": "Corrida de 1 hora",
                                           "ref_channel": "AnimaStickx", "views": 21000, "median": 1000, "kind": "short"})
    assert r.status_code == 201, r.text
    o = r.json()
    assert o["origin"] == "manual" and o["multiplier"] == 21.0 and o["youtube_id"] == "" and o["niche"] == ""
    assert client.post("/api/outliers", json={"url": "youtube.com/x"}).status_code == 422
    r = client.patch(f"/api/outliers/{o['id']}", json={"multiplier": 18.5, "notes": "gatilho: urgência"})
    assert r.json()["multiplier"] == 18.5
    assert client.post(f"/api/outliers/{o['id']}/refresh").status_code in (422,)  # sem chave / não é do YouTube
    assert client.delete(f"/api/outliers/{o['id']}").status_code == 204
    assert client.get("/api/outliers").json() == []


def test_ideas_bank_and_turn_into_item(client):
    ch = client.post("/api/channels", json={"name": "Hist", "niche": "história"}).json()
    r = client.post("/api/ideas", json={"title": "O dia em que choveu peixe", "notes": "Fenômeno real",
                                        "refs": ["https://youtu.be/abcdefghijk", "https://youtu.be/abcdefghijk"],
                                        "format": "longo+short", "channel_id": ch["id"]})
    assert r.status_code == 201, r.text
    idea = r.json()
    assert idea["refs"] == ["https://youtu.be/abcdefghijk"] and idea["niche"] == "história" and idea["status"] == "nova"
    assert client.post("/api/ideas", json={"title": "x", "refs": ["nada"]}).status_code == 422
    idea = client.post(f"/api/ideas/{idea['id']}/refs", json={"url": "https://pt.wikipedia.org/wiki/Chuva_de_animais"}).json()
    assert len(idea["refs"]) == 2
    assert client.patch(f"/api/ideas/{idea['id']}", json={"status": "boa"}).json()["status"] == "boa"
    assert client.patch(f"/api/ideas/{idea['id']}", json={"status": "virou_item"}).status_code == 422
    assert [i["id"] for i in client.get("/api/ideas", params={"status": "abertas"}).json()] == [idea["id"]]

    out = client.post(f"/api/ideas/{idea['id']}/to-item", json={})
    assert out.status_code == 201, out.text
    out = out.json()
    assert out["idea"]["status"] == "virou_item" and out["idea"]["item_id"] == out["item"]["id"]
    assert out["item"]["title"] == "O dia em que choveu peixe" and out["item"]["format"] == "longo+short"
    assert "Referências:" in out["item"]["description"] and out["item"]["channel_id"] == ch["id"]
    assert client.post(f"/api/ideas/{idea['id']}/to-item", json={}).status_code == 409
    # ideia geral sem canal precisa de um canal para virar item
    geral = client.post("/api/ideas", json={"title": "Geral"}).json()
    assert client.post(f"/api/ideas/{geral['id']}/to-item", json={}).status_code == 422
    assert client.post(f"/api/ideas/{geral['id']}/to-item", json={"channel_id": ch["id"]}).status_code == 201


def test_permissions(client):
    _a, tok_a, _b, tok_b = setup_two(client)
    ch = client.post("/api/channels", json={"name": "Do A"}).json()
    idea = client.post("/api/ideas", json={"title": "Do canal", "channel_id": ch["id"]}).json()
    geral = client.post("/api/insights", json={"text": "Geral vale para todos"}).json()
    as_(client, tok_b)
    assert len(client.get("/api/ideas").json()) == 1  # todos veem
    assert client.patch(f"/api/ideas/{idea['id']}", json={"title": "x"}).status_code == 403
    assert client.post("/api/ideas", json={"title": "y", "channel_id": ch["id"]}).status_code == 403
    assert client.post(f"/api/ideas/{idea['id']}/to-item", json={}).status_code == 403
    assert client.patch(f"/api/insights/{geral['id']}", json={"category": "thumb"}).status_code == 200  # geral: qualquer um
    as_(client, tok_a)


def test_research_and_packaging_receive_outliers_and_insights(client, monkeypatch):
    monkeypatch.delenv("YOUTUBE_API_KEY", raising=False)
    _p, ch, it = _setup(client)  # canal "Poderes", nicho "ciência", item na Pesquisa
    other = client.post("/api/channels", json={"name": "Outro", "niche": "culinária"}).json()
    client.post("/api/outliers", json={"url": "https://x.com/1", "title": "Do canal", "multiplier": 3, "channel_id": ch["id"]})
    client.post("/api/outliers", json={"url": "https://x.com/2", "title": "Do nicho", "multiplier": 9, "niche": "ciência"})
    client.post("/api/outliers", json={"url": "https://x.com/3", "title": "Geral", "multiplier": 1})
    client.post("/api/outliers", json={"url": "https://x.com/4", "title": "Outro nicho", "multiplier": 50, "niche": "culinária"})
    client.post("/api/outliers", json={"url": "https://x.com/5", "title": "Outro canal", "multiplier": 50, "channel_id": other["id"]})
    client.post("/api/insights", json={"text": "Thumb com rosto em choque", "category": "thumb", "channel_id": ch["id"]})
    client.post("/api/insights", json={"text": "Não usar", "use_in_agents": False})
    client.post("/api/insights", json={"text": "De culinária", "niche": "culinária"})

    e = _entrada(client, it["id"])
    assert [o["titulo"] for o in e["outliers"]] == ["Do nicho", "Do canal", "Geral"]
    assert e["insights_dos_diretores"] == [{"categoria": "thumb", "texto": "Thumb com rosto em choque"}]

    # aprovar a Pesquisa guarda a escolhida (virou item) e as outras (novas) no banco, sem duplicar
    v = client.post(f"/api/items/{it['id']}/stage-work/paste", json={"objeto": IDEIAS}).json()
    client.post(f"/api/stage-outputs/{v['id']}/approve", json={})
    bank = {i["title"]: i for i in client.get("/api/ideas", params={"channel_id": ch["id"]}).json()}
    assert bank["O Infinito explicado com física"]["status"] == "virou_item"
    assert bank["O Infinito explicado com física"]["item_id"] == it["id"]
    novo = bank["Por que você NÃO ia querer supervelocidade"]
    assert novo["status"] == "nova" and novo["origin"] == "pesquisa" and novo["details"]["pergunta_central"]

    # Roteiro não recebe outliers nem insights; Embalagem recebe os insights
    e = _entrada(client, it["id"])
    assert "outliers" not in e and "insights_dos_diretores" not in e
    rot = client.post(f"/api/items/{it['id']}/stage-work/paste", json={"objeto": {"roteiro_longo": "x"}}).json()
    client.post(f"/api/stage-outputs/{rot['id']}/approve", json={})
    assert _entrada(client, it["id"])["insights_dos_diretores"][0]["categoria"] == "thumb"
    assert EMBALAGEM  # (a Embalagem é o próximo passo da esteira)


def test_research_without_keeping_others(client):
    _p, _ch, it = _setup(client)
    v = client.post(f"/api/items/{it['id']}/stage-work/paste", json={"objeto": IDEIAS}).json()
    client.post(f"/api/stage-outputs/{v['id']}/approve", json={"keep_others": False})
    assert [i["status"] for i in client.get("/api/ideas").json()] == ["virou_item"]


def test_migration_creates_idea_tables(tmp_path):
    import sqlite3

    from app.db import init_db, make_engine

    db = tmp_path / "old.db"
    sqlite3.connect(db).close()
    init_db(make_engine(f"sqlite:///{db}"))
    tables = [r[0] for r in sqlite3.connect(db).execute("SELECT name FROM sqlite_master WHERE type='table'")]
    assert {"outliers", "ideas", "insights"} <= set(tables)
