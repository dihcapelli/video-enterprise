"""Radar de Nichos (fase 1): notas, idioma, fila de etapas, teto de cota, retomada e outliers automáticos."""
from datetime import timedelta

import pytest
from app.models import now as utcnow
from app.services import radar
from app.services import youtube as yt
from test_auth_permissions import as_, setup_two

NOW = utcnow()
PT = "UCpt00000000000000000000"
EN = "UCen00000000000000000000"
GM = "UCgm00000000000000000000"


def vid(vid_id, views, days, seconds=600, channel=PT, title="A história que ninguém conta sobre o mundo", category="27"):
    m, s = divmod(seconds, 60)
    return {"id": vid_id, "snippet": {"publishedAt": (NOW - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ"),
                                      "channelId": channel, "title": title, "description": "", "categoryId": category,
                                      "thumbnails": {"high": {"url": f"https://i.ytimg.com/{vid_id}.jpg"}}},
            "statistics": {"viewCount": str(views), "likeCount": "5", "commentCount": "1"},
            "contentDetails": {"duration": f"PT{m}M{s}S"}}


class FakeRadarYT:
    """YouTube falso: canal PT de História (12 longos, um com 20× a mediana, e um Short de games que estourou),
    canal EN (fora do idioma) e canal GM de games em português (fora do tema)."""

    def __init__(self):
        self.units, self.calls, self.budget, self.on_call = 0, [], None, None
        views = [100, 110, 120, 130, 140, 150, 160, 170, 180, 190, 200, 3000]
        self.db = {f"pt{i:09d}": vid(f"pt{i:09d}", v, 10 + i * 5) for i, v in enumerate(views)}
        self.db["pt000000012"] = vid("pt000000012", 9000, 15, seconds=40, category="20",
                                     title="O jogo que você precisa jogar agora")
        self.db |= {f"en{i:09d}": vid(f"en{i:09d}", 500, 20 + i, channel=EN, title="The history of the world explained for you")
                    for i in range(10)}
        self.db |= {f"gm{i:09d}": vid(f"gm{i:09d}", 100 if i else 9000, 20 + i, channel=GM, category="20",
                                      title="o jogo que você precisa jogar agora no mundo") for i in range(10)}

    def _spend(self, endpoint, cost):
        if self.budget:
            self.budget(cost)
        self.units += cost
        self.calls.append(endpoint)
        if self.on_call:
            self.on_call(endpoint, cost, "ok", 1)

    def videos(self, ids):
        self._spend("videos", 1)
        return [self.db[i] for i in ids if i in self.db]

    def popular(self, region, category=None):
        self._spend("videos", 1)
        return [self.db["pt000000011"], self.db["en000000001"]]

    def search(self, q, region=None, language=None, category=None, page_token=None):
        self._spend("search", 100)
        items = [{"id": {"videoId": "pt000000000"}, "snippet": {"channelId": PT, "title": "A história que ninguém conta", "description": "você sabia"}},
                 {"id": {"videoId": "en000000000"}, "snippet": {"channelId": EN, "title": "The untold history of the world", "description": "what you"}},
                 {"id": {"videoId": "gm000000000"}, "snippet": {"channelId": GM, "title": "A história do jogo que você precisa jogar", "description": "isso é muito bom"}}]
        return {"items": items, "nextPageToken": "p2" if not page_token else None}

    def channels(self, ids=None, handle=None):
        self._spend("channels", 1)
        chans = {PT: {"id": PT, "snippet": {"title": "Canal PT", "customUrl": "@canalpt", "country": "BR",
                                            "publishedAt": (NOW - timedelta(days=300)).strftime("%Y-%m-%dT%H:%M:%SZ")},
                      "statistics": {"subscriberCount": "5000", "viewCount": "900000", "videoCount": "12"},
                      "contentDetails": {"relatedPlaylists": {"uploads": "UUpt"}}},
                 GM: {"id": GM, "snippet": {"title": "Canal de games", "country": "BR"},
                      "statistics": {"subscriberCount": "100", "viewCount": "10000", "videoCount": "10"},
                      "contentDetails": {"relatedPlaylists": {"uploads": "UUgm"}}},
                 EN: {"id": EN, "snippet": {"title": "EN channel", "defaultLanguage": "en"},
                      "statistics": {"subscriberCount": "1", "viewCount": "10", "videoCount": "10"},
                      "contentDetails": {"relatedPlaylists": {"uploads": "UUen"}}}}
        if handle:
            return [chans[PT]] if handle == "@canalpt" else []
        return [chans[i] for i in ids or [] if i in chans]

    def uploads(self, playlist, limit=50):
        self._spend("playlistItems", 1)
        return [k for k in self.db if k.startswith(playlist[2:])][:limit]


@pytest.fixture()
def fake(monkeypatch):
    f = FakeRadarYT()
    monkeypatch.setenv("YOUTUBE_API_KEY", "AIzaSyA1234567890abcdefghijklmnop")
    monkeypatch.setattr(yt, "client", lambda **_: f)
    monkeypatch.delenv("RADAR_DAILY_QUOTA", raising=False)
    return f


# ---------------------------------------------------------------- contas
def test_scores_match_hub_rules():
    vids = [{"id": f"v{i}", "views": v, "published_at": NOW - timedelta(days=10 + i * 3), "duration_s": 600}
            for i, v in enumerate([1000, 900, 800, 100, 100, 100, 100, 100, 100, 100])]
    res = radar.analyze_channel(vids, NOW - timedelta(days=200), 1_000_000, [], NOW)
    n = res["notes"]
    assert res["ratios"]["v0"]["ratio"] == 10.0 and res["ratios"]["v0"]["comparados"] == 9
    assert n["desempenho"]["valor"] == 69 and "3º melhor" in n["desempenho"]["como"]  # 3º melhor = 8×
    assert n["recorrencia"]["valor"] == 60  # 3 vídeos ≥ 2× → 3/5
    assert n["maturidade"]["valor"] == 80  # 200 dias
    assert n["crescimento"]["valor"] is not None and "tração" in n["crescimento"]["como"]
    assert res["score"] is not None and res["incomplete"] is False
    # poucos vídeos: sem desempenho/recorrência, peso redistribuído
    few = radar.analyze_channel(vids[:4], None, None, [], NOW)
    assert few["notes"]["desempenho"]["valor"] is None and few["score"] is None and few["band"] == "Sem nota"
    assert radar.final_score({"maturidade": {"valor": 80}})["score_how"].endswith("Recorrência de sucesso.")
    # inscritos: duas leituras
    snaps = [(NOW.date() - timedelta(days=30), 1000), (NOW.date(), 1100)]
    assert "inscritos variaram 10% ao mês" in radar.analyze_channel(vids, None, None, snaps, NOW)["notes"]["crescimento"]["como"]


def test_language_detection():
    assert radar.detect_language("A história que ninguém conta sobre o mundo") == "pt"
    assert radar.detect_language("The untold history of the world and why it matters") == "en"
    assert radar.detect_language("historia") is None and radar.detect_language("歴史を解説する") == "ja"


# ---------------------------------------------------------------- pesquisa
def test_quick_search_finds_channels_and_creates_outliers(client, fake):
    ch = client.post("/api/channels", json={"name": "Hist", "niche": "história"}).json()
    est = client.post("/api/radar/searches", json={"kind": "rapido", "category": "historia", "estimate_only": True}).json()
    assert est["units"] == 366 and est["quota"]["cap"] == 10000
    r = client.post("/api/radar/searches", json={"kind": "rapido", "category": "historia", "channel_id": ch["id"],
                                                 "min_ratio": 5, "ai_check": False})
    assert r.status_code == 201, r.text
    s = client.get("/api/radar/searches").json()
    sr = s["items"][0]
    assert sr["status"] == "concluida", sr
    assert sr["language"] == "pt" and sr["channels_analyzed"] == 1 and sr["outliers_added"] == 1
    assert sr["units_spent"] == fake.units and s["quota"]["radar_today"] == fake.units
    assert fake.calls.count("search") == 3  # os 3 termos de História em português

    # canal EN ficou de fora (idioma) e o de games (tema); o PT tem notas
    chans = client.get("/api/radar/channels").json()
    assert [c["title"] for c in chans["items"]] == ["Canal PT"]
    det = client.get(f"/api/radar/channels/{chans['items'][0]['id']}").json()
    assert det["scores"]["desempenho"]["valor"] is not None and len(det["videos"]) == 13
    by = {v["youtube_id"]: v for v in det["videos"]}
    assert by["pt000000011"]["ratio"] >= 5 and by["pt000000011"]["is_outlier"]
    assert by["pt000000012"]["ratio"] >= 5 and not by["pt000000012"]["is_outlier"]  # Short de games: fora do tema

    # o vídeo virou outlier do canal do Studio, com origem "radar", e vai para a Sala de Pesquisa
    outs = client.get("/api/outliers").json()
    assert len(outs) == 1
    o = outs[0]
    assert o["origin"] == "radar" and o["channel_id"] == ch["id"] and o["niche"] == "história"
    assert o["ref_channel"] == "Canal PT" and o["multiplier"] >= 5 and o["url"].endswith("pt000000011")
    assert "Radar (Brasil · Português · História)" in o["notes"]

    # segunda pesquisa: canal lido há menos de 24 h não é relido, e o outlier não duplica
    before = fake.calls.count("playlistItems")
    client.post("/api/radar/searches", json={"kind": "rapido", "category": "historia", "channel_id": ch["id"], "ai_check": False})
    assert fake.calls.count("playlistItems") == before
    assert len(client.get("/api/outliers").json()) == 1
    assert client.get("/api/radar/searches").json()["items"][0]["outliers_added"] == 0

    # canal lido antes do filtro de tema (vídeos sem categoria) é relido, não reaproveitado
    from app.db import get_session
    from app.models import RadarChannel

    db = next(client.app.dependency_overrides[get_session]())
    rc = db.query(RadarChannel).filter_by(youtube_id=PT).one()
    rc.metrics = "{}"
    db.commit()
    db.close()
    before = fake.calls.count("playlistItems")
    client.post("/api/radar/searches", json={"kind": "rapido", "category": "historia", "channel_id": ch["id"], "ai_check": False})
    assert fake.calls.count("playlistItems") == before + 1


def test_quota_cap_pauses_and_resumes_without_repeating(client, fake, monkeypatch):
    from app.db import get_session

    monkeypatch.setenv("RADAR_DAILY_QUOTA", "150")  # cabe a 1ª busca (100), a 2ª não
    client.post("/api/radar/searches", json={"kind": "rapido", "category": "historia", "ai_check": False})
    s = client.get("/api/radar/searches").json()["items"][0]
    assert s["status"] == "pausada" and "Teto de cota" in s["error"] and fake.calls.count("search") == 1
    # pending() só retoma quando sobra cota
    db = next(client.app.dependency_overrides[get_session]())
    assert radar.pending(db) == []
    monkeypatch.setenv("RADAR_DAILY_QUOTA", "5000")
    assert radar.pending(db) == [s["id"]]
    radar.run_search(db.get_bind(), s["id"])
    db.close()
    s = client.get("/api/radar/searches").json()["items"][0]
    assert s["status"] == "concluida" and fake.calls.count("search") == 3  # não repetiu a 1ª busca
    # retomada manual só para pausada/erro
    assert client.post(f"/api/radar/searches/{s['id']}/resume").status_code == 409


def test_custom_search_links_and_handles(client, fake):
    r = client.post("/api/radar/searches", json={"kind": "personalizado", "links": ["https://www.youtube.com/@canalpt"],
                                                 "min_ratio": 10, "ai_check": False})
    assert r.status_code == 201, r.text
    s = client.get("/api/radar/searches").json()["items"][0]
    assert s["status"] == "concluida" and s["channels_analyzed"] == 1 and fake.calls.count("search") == 0
    assert s["outliers_added"] == 2  # sem categoria (Personalizado): longo de ~19× e Short de ~60× (corte 10×)
    client.post("/api/radar/searches", json={"kind": "personalizado", "links": ["https://www.youtube.com/@canalpt"],
                                             "min_ratio": 10, "min_ratio_short": 100, "ai_check": False})
    assert client.get("/api/radar/searches").json()["items"][0]["outliers_added"] == 0  # o Short não passa de 100×; o longo já existe
    assert client.post("/api/radar/searches", json={"kind": "personalizado"}).status_code == 422
    assert client.post("/api/radar/searches", json={"kind": "rapido"}).status_code == 422  # sem categoria
    assert client.post("/api/radar/searches", json={"kind": "atualizar"}).status_code == 422  # nada salvo


def test_channel_actions_and_saved_update(client, fake):
    client.post("/api/radar/searches", json={"kind": "rapido", "category": "historia", "min_ratio": 50, "ai_check": False})
    assert client.get("/api/outliers").json() == []  # corte alto: nenhum outlier automático
    c = client.get("/api/radar/channels").json()["items"][0]
    assert client.patch(f"/api/radar/channels/{c['id']}", json={"favorite": True, "notes": "Ver de perto"}).json()["favorite"]
    assert client.get("/api/radar/channels", params={"saved": "favoritos"}).json()["total"] == 1
    det = client.get(f"/api/radar/channels/{c['id']}").json()
    v = next(x for x in det["videos"] if x["youtube_id"] == "pt000000003")
    o = client.post(f"/api/radar/videos/{v['id']}/outlier", json={}).json()
    assert o["origin"] == "radar" and o["youtube_id"] == "pt000000003" and o["channel_id"] is None
    idea = client.post(f"/api/radar/videos/{v['id']}/idea", json={}).json()
    assert idea["title"].startswith("Inspirado em:") and idea["refs"] == [v["url"]]
    # atualizar salvos relê o favorito, mesmo lido há pouco
    before = fake.calls.count("playlistItems")
    client.post("/api/radar/searches", json={"kind": "atualizar"})
    assert client.get("/api/radar/searches").json()["items"][0]["status"] == "concluida"
    assert fake.calls.count("playlistItems") == before + 1
    assert client.post(f"/api/radar/channels/{c['id']}/refresh").status_code == 200


def test_cancel_and_permissions(client, fake):
    _a, tok_a, _b, tok_b = setup_two(client)
    ch = client.post("/api/channels", json={"name": "Do A"}).json()
    as_(client, tok_b)
    r = client.post("/api/radar/searches", json={"kind": "rapido", "category": "historia", "channel_id": ch["id"], "ai_check": False})
    assert r.status_code == 403  # outliers só vão para um canal que a pessoa edita
    as_(client, tok_a)
    from app.db import get_session

    db = next(client.app.dependency_overrides[get_session]())
    out = radar.create_search(db, {"kind": "rapido", "category": "historia"}, None)
    assert client.post(f"/api/radar/searches/{out['id']}/cancel").json()["status"] == "cancelada"
    radar.run_search(db.get_bind(), out["id"])  # cancelada não roda
    db.close()
    assert fake.calls == []


def test_meta_and_no_key(client, monkeypatch):
    monkeypatch.delenv("YOUTUBE_API_KEY", raising=False)
    m = client.get("/api/radar/meta").json()
    assert m["has_key"] is False and m["countries"]["BR"] == "Brasil" and "historia" in m["categories"]
    r = client.post("/api/radar/searches", json={"kind": "rapido", "category": "historia"})
    assert r.status_code == 422 and "YOUTUBE_API_KEY" in r.json()["detail"]


def test_migration_creates_radar_tables(tmp_path):
    import sqlite3

    from app.db import init_db, make_engine

    db = tmp_path / "old.db"
    sqlite3.connect(db).close()
    init_db(make_engine(f"sqlite:///{db}"))
    tables = {r[0] for r in sqlite3.connect(db).execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert {"radar_searches", "radar_channels", "radar_videos", "radar_channel_snapshots", "radar_calls"} <= tables



def test_ai_theme_check_automatic_and_manual(client, fake, monkeypatch):
    seen = {}

    def classify(s, videos):
        seen["videos"], seen["theme"] = videos, radar.theme_of(s)
        return {"no_tema": [], "fora": [{"id": v["id"], "motivo": "teste"} for v in videos]}

    # automática (com credencial): a IA tirou todos → nenhum outlier
    monkeypatch.setattr(radar, "ai_classify", classify)
    client.post("/api/radar/searches", json={"kind": "rapido", "category": "historia"})
    s = client.get("/api/radar/searches").json()["items"][0]
    assert s["status"] == "concluida" and s["outliers_added"] == 0 and "IA tirou 1 fora do tema" in s["progress"]
    assert seen["theme"] == "História" and seen["videos"][0]["id"] == "pt000000011" and seen["videos"][0]["canal"] == "Canal PT"

    # sem credencial: a pesquisa espera; o prompt vai para o claude.ai e a resposta colada cria os outliers
    def no_key(s, videos):
        raise radar.Invalid("Nenhuma credencial encontrada. Defina a variável ANTHROPIC_API_KEY ou rode `ant auth login`")

    monkeypatch.setattr(radar, "ai_classify", no_key)
    client.post("/api/radar/searches", json={"kind": "personalizado", "terms": ["história antiga"], "min_ratio": 5})
    s = client.get("/api/radar/searches").json()["items"][0]
    assert s["status"] == "aguarda_ia" and s["step"] == "tema" and "copie o prompt" in s["progress"]
    p = client.post(f"/api/radar/searches/{s['id']}/ai-prompt").json()
    assert p["count"] == 3 and "gm000000000" in p["text"] and "história antiga" in p["text"] and "pt000000011" in p["text"] and "Modo manual" in p["text"]
    r = client.post(f"/api/radar/searches/{s['id']}/ai-answer",
                    json={"resposta": 'Claro:\n```json\n{"no_tema": ["pt000000011"], "fora": [{"id": "pt000000012", "motivo": "games"}]}\n```'})
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "concluida" and r.json()["outliers_added"] == 1
    assert [o["youtube_id"] for o in client.get("/api/outliers").json()] == ["pt000000011"]
    assert client.post(f"/api/radar/searches/{s['id']}/ai-answer", json={"skip": True}).status_code == 409

    # pular a checagem cria todos os candidatos
    client.post("/api/radar/searches", json={"kind": "personalizado", "terms": ["história"], "min_ratio": 5, "channel_id": None,
                                             "niche": "outro"})
    s = client.get("/api/radar/searches").json()["items"][0]
    assert s["status"] == "aguarda_ia"
    assert client.post(f"/api/radar/searches/{s['id']}/ai-answer", json={"skip": True}).json()["status"] == "concluida"


def test_max_three_outliers_per_channel():
    from types import SimpleNamespace

    vids = [SimpleNamespace(channel_id=1, kind="longo", ratio=10 - i, category="27") for i in range(5)]
    vids += [SimpleNamespace(channel_id=2, kind="longo", ratio=6, category="27")]
    out, per = [], {}
    for v in vids:  # mesma regra de outlier_candidates
        if per.get(v.channel_id, 0) >= radar.MAX_PER_CHANNEL:
            continue
        per[v.channel_id] = per.get(v.channel_id, 0) + 1
        out.append(v)
    assert radar.MAX_PER_CHANNEL == 3 and [v.channel_id for v in out] == [1, 1, 1, 2]


def test_quota_section_counts(client, fake):
    client.post("/api/radar/searches", json={"kind": "rapido", "category": "historia", "ai_check": False})
    q = client.get("/api/radar/meta").json()["quota"]
    assert q["searches_today"] == 3 and q["total_today"] == q["by_source"]["radar"] == fake.units
    assert q["google_daily"] == 10000 and q["resets_at"]
