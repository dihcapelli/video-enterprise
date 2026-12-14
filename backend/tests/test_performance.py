"""Desempenho no YouTube: contas, cliente (sem rede), coleta, Foto do Dia, avisos e Resultados."""
import io
import json
import urllib.error
from datetime import date, datetime, timedelta

import pytest
from app.models import now as utcnow
from app.services import performance as perf
from app.services import youtube as yt
from conftest import advance


def iso(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def video(vid, views, days_ago, seconds, channel="UCmeu0000000000000000000", now=None):
    now = now or utcnow()
    m, s = divmod(seconds, 60)
    return {"id": vid, "snippet": {"publishedAt": iso(now - timedelta(days=days_ago)), "channelId": channel},
            "statistics": {"viewCount": str(views), "likeCount": "10", "commentCount": "2"},
            "contentDetails": {"duration": f"PT{m}M{s}S"}}


class FakeYT:
    """Responde como a API: canal UCmeu (@meucanal) com uploads = 6 longos e 3 Shorts maduros."""

    def __init__(self, extra=None, subs=1200):
        self.units, self.calls = 0, []
        base = [video(f"long{i:07d}", v, 30 + i, 600) for i, v in enumerate([100, 200, 300, 400, 500, 600])]
        base += [video(f"shrt{i:07d}", v, 20 + i, 45) for i, v in enumerate([1000, 2000, 3000])]
        self.db = {v["id"]: v for v in base + (extra or [])}
        self.subs = subs

    def videos(self, ids):
        self.units += 1
        self.calls.append(("videos", tuple(ids)))
        return [self.db[i] for i in ids if i in self.db]

    def channels(self, ids=None, handle=None):
        self.units += 1
        self.calls.append(("channels", handle or tuple(ids or ())))
        if handle not in (None, "@meucanal") or (ids and "UCmeu0000000000000000000" not in ids):
            return []
        return [{"id": "UCmeu0000000000000000000", "snippet": {"title": "Meu Canal"},
                 "statistics": {"subscriberCount": str(self.subs), "viewCount": "98765"},
                 "contentDetails": {"relatedPlaylists": {"uploads": "UUmeu"}}}]

    def uploads(self, playlist, limit=50):
        self.units += 1
        return [k for k in self.db if k.startswith(("long", "shrt"))][:limit]


# ---------------------------------------------------------------- contas
def test_pure_math():
    assert perf.median([3, 1, 2]) == 2 and perf.median([1, 2, 3, 4]) == 2.5 and perf.median([]) is None
    assert perf.breakout(None) is None and perf.breakout(0.5) == 0 and perf.breakout(20) == 100 and 0 < perf.breakout(5) < 100
    assert [perf.band(x) for x in (None, 1.5, 2, 5, 10)] == ["sem_dados", "normal", "acima", "destaque", "viral"]
    now = utcnow()
    vids = [{"id": f"l{i}", "views": v, "published_at": now - timedelta(days=10), "duration_s": 600} for i, v in enumerate([100, 200, 300])]
    vids += [{"id": "novo", "views": 1000, "published_at": now - timedelta(days=2), "duration_s": 600},
             {"id": "s1", "views": 5, "published_at": now - timedelta(days=10), "duration_s": 30}]
    rs = perf.ratios(vids, now)
    assert rs["novo"] == {"ratio": 5.0, "breakout": perf.breakout(5.0), "parcial": True, "base": 200.0, "comparados": 3}
    assert rs["l0"]["ratio"] is None and rs["l0"]["comparados"] == 2  # só 2 outros longos maduros
    assert rs["s1"]["ratio"] is None and rs["s1"]["comparados"] == 0  # Short não se compara com longo
    assert perf.channel_medians(vids, now) == {"longo": 200.0, "short": 5.0}
    assert "5,0× a mediana do canal · destaque (parcial" in perf.comparison(rs["novo"])["text"]
    assert perf.comparison({"ratio": None, "comparados": 2})["band"] == "sem_dados"

    pub = datetime(2026, 12, 1, 15, 0)  # noqa: DTZ001 - o banco guarda UTC sem fuso (12h de Brasília)
    photos = [(date(2026, 12, 2), 50), (date(2026, 12, 9), 700), (date(2026, 12, 20), 900)]
    assert perf.views_at_age(photos, pub, 1) == 50
    assert perf.views_at_age(photos, pub, 7) == 700  # janela de 08/12 a 10/12
    assert perf.views_at_age([(date(2026, 12, 11), 800)], pub, 7) is None  # foto tarde demais: comparação injusta
    assert perf.views_at_age(photos, pub, 30) is None  # 31/12 ainda não chegou
    assert perf.today_br(datetime(2026, 12, 11, 2, 0)) == date(2026, 12, 10)  # noqa: DTZ001 - 23h em Brasília


def test_video_id_handle_and_key_hiding():
    for url in ("https://www.youtube.com/watch?v=dQw4w9WgXcQ&t=10", "https://youtu.be/dQw4w9WgXcQ",
                "https://youtube.com/shorts/dQw4w9WgXcQ?feature=share", "m.youtube.com/watch?v=dQw4w9WgXcQ",
                "https://www.youtube.com/live/dQw4w9WgXcQ", "dQw4w9WgXcQ"):
        assert yt.video_id(url) == "dQw4w9WgXcQ", url
    assert yt.video_id("https://tiktok.com/@x/video/123") is None and yt.video_id("") is None
    assert yt.handle_of("https://www.youtube.com/@meucanal/videos") == "@meucanal"
    assert yt.handle_of("meucanal") == "@meucanal" and yt.handle_of("@meu.canal") == "@meu.canal"
    assert yt.channel_id_of("https://youtube.com/channel/UCmeu0000000000000000000") == "UCmeu0000000000000000000"
    assert yt.duration_s("PT1H2M3S") == 3723 and yt.duration_s("PT45S") == 45 and yt.duration_s(None) is None
    secret = "AIzaSyA1234567890abcdefghijklmnop"
    assert secret not in yt.hide_key(f"GET https://x/videos?id=1&key={secret} falhou {secret}")


def test_client_errors_never_show_the_key(monkeypatch):
    key = "AIzaSyA1234567890abcdefghijklmnop"

    def fail(body, code=403):
        def _open(req, timeout=0):
            raise urllib.error.HTTPError(req.full_url, code, "x", {}, io.BytesIO(json.dumps(body).encode()))
        return _open

    c = yt.YouTubeClient(key)
    monkeypatch.setattr(yt.urllib.request, "urlopen", fail({"error": {"errors": [{"reason": "quotaExceeded"}]}}))
    with pytest.raises(yt.Invalid, match="Cota diária"):
        c.videos(["dQw4w9WgXcQ"])
    monkeypatch.setattr(yt.urllib.request, "urlopen", fail({"error": {"message": f"bad key={key}"}}, 500))
    with pytest.raises(yt.Invalid) as e:
        c.channels(handle="@x")
    assert key not in e.value.message and "500" in e.value.message
    assert c.units == 2
    monkeypatch.delenv("YOUTUBE_API_KEY", raising=False)
    with pytest.raises(yt.Invalid, match="YOUTUBE_API_KEY"):
        yt.client()


# ---------------------------------------------------------------- coleta e Resultados
def _team(client):
    ch = client.post("/api/channels", json={"name": "Meu Canal", "platforms": [{"platform": "youtube", "handle": "@meucanal"}]}).json()
    pf = ch["platforms"][0]
    a = client.post("/api/items", json={"channel_id": ch["id"], "title": "Vídeo bomba", "format": "longo+short"}).json()
    b = client.post("/api/items", json={"channel_id": ch["id"], "title": "Vídeo normal"}).json()
    return ch, pf, a, b


def test_collect_results_snapshot_and_highlight(client, monkeypatch):
    calls = []
    monkeypatch.setattr(perf, "collect_in_background", lambda bind, cid: calls.append(cid))
    ch, pf, a, b = _team(client)
    # link salvo -> primeira leitura em segundo plano
    r = client.patch(f"/api/items/{a['id']}", json={"published_url": "https://youtu.be/bomba000000",
                                                    "published_url_short": "https://youtube.com/shorts/bombashort0"})
    assert r.status_code == 200 and r.json()["published_url_short"].endswith("bombashort0") and calls == [ch["id"]]
    assert client.patch(f"/api/items/{a['id']}", json={"published_url_short": "youtube.com/x"}).status_code == 422
    client.patch(f"/api/items/{b['id']}", json={"published_url": "https://www.youtube.com/watch?v=normal00000"})
    # Foto do Dia manual do dia (receita) não pode ser apagada pela automática
    day = perf.today_br().isoformat()
    client.post("/api/snapshots", json={"date": day, "channel_id": ch["id"], "platform_id": pf["id"], "values": {"revenue": 50}})

    fake = FakeYT(extra=[video("bomba000000", 1500, 10, 600), video("bombashort0", 4000, 3, 40),
                         video("normal00000", 300, 8, 600)])
    monkeypatch.setattr(yt, "client", lambda **_: fake)
    out = client.post(f"/api/results/{ch['id']}/collect")
    assert out.status_code == 200, out.text
    out = out.json()
    assert out["photos"] == 3 and out["channels"] == 1 and out["errors"] == [] and out["units"] == fake.units
    res = out["results"]
    assert res["youtube"]["title"] == "Meu Canal" and res["youtube"]["subscribers"] == 1200
    # longos maduros do canal: 100..600 + normal(300) + bomba(1500) → mediana 350; para a bomba, a dos OUTROS = 300
    assert res["medians"] == {"longo": 350.0, "short": 2000.0}
    rows = {(x["title"], x["kind"]): x for x in res["rows"]}
    bomba = rows[("Vídeo bomba", "longo")]
    assert bomba["ratio"] == 5.0 and bomba["comparison"]["band"] == "destaque" and bomba["views"] == 1500
    assert bomba["url"] == "https://www.youtube.com/watch?v=bomba000000"
    short = rows[("Vídeo bomba", "short")]
    assert short["ratio"] == 2.0 and "parcial" in short["comparison"]["text"]
    assert rows[("Vídeo normal", "longo")]["comparison"]["band"] == "normal"
    assert [g["days"] for g in bomba["ages"]] == [1, 7, 30]

    # Foto do Dia: inscritos e views do canal, receita manual mantida
    snap = next(s for s in client.get("/api/snapshots", params={"channel_id": ch["id"]}).json() if s["platform_id"] == pf["id"])
    assert snap["values"] == {"revenue": 50, "subscribers": 1200, "views": 98765}

    # aviso de destaque para o time, uma vez só (mesma razão na próxima coleta não repete)
    notes = [n for n in client.get("/api/notifications").json()["items"] if n["type"] == "video_highlight"]
    assert len(notes) == 1 and "5,0×" in notes[0]["title"] and notes[0]["link"] == f"#/results/{ch['id']}"
    client.post(f"/api/results/{ch['id']}/collect")
    notes = [n for n in client.get("/api/notifications").json()["items"] if n["type"] == "video_highlight"]
    assert len(notes) == 1 and notes[0]["count"] == 1

    # selo no quadro (concluídos)
    client.post(f"/api/items/{a['id']}/move", json={"stage_id": client.get(f"/api/channels/{ch['id']}/board").json()["columns"][-1]["stage"]["id"]})
    advance(client, a["id"])
    done = client.get(f"/api/channels/{ch['id']}/board").json()["done"]
    assert done[-1]["performance"] == {"ratio": 5.0, "band": "destaque", "parcial": False}
    assert done[-1]["published_at"] == perf.today_br(utcnow() - timedelta(days=10)).isoformat()  # data lida do YouTube


def test_channel_found_by_videos_and_errors_per_channel(client, monkeypatch):
    ch = client.post("/api/channels", json={"name": "Sem @"}).json()  # plataforma YouTube sem @
    it = client.post("/api/items", json={"channel_id": ch["id"], "title": "X"}).json()
    client.patch(f"/api/items/{it['id']}", json={"published_url": "https://youtu.be/xxxx0000000"})
    fake = FakeYT(extra=[video("xxxx0000000", 10, 9, 600)])
    monkeypatch.setattr(yt, "client", lambda **_: fake)
    res = client.post(f"/api/results/{ch['id']}/collect").json()["results"]
    assert res["youtube"]["channel_id"] == "UCmeu0000000000000000000" and res["rows"][0]["ratio"] == 0.03

    other = client.post("/api/channels", json={"name": "Link quebrado"}).json()
    it2 = client.post("/api/items", json={"channel_id": other["id"], "title": "Y"}).json()
    client.patch(f"/api/items/{it2['id']}", json={"published_url": "https://youtu.be/naoexiste00"})
    res = client.post(f"/api/results/{other['id']}/collect").json()["results"]
    assert res["rows"] == [] and res["pending"] == [{"item_id": it2["id"], "title": "Y"}]
    assert "@ da plataforma" in res["youtube"]["error"]


def test_without_key_and_permissions(client, monkeypatch):
    from test_auth_permissions import as_, setup_two

    monkeypatch.delenv("YOUTUBE_API_KEY", raising=False)
    _a, tok_a, _b, tok_b = setup_two(client)
    ch = client.post("/api/channels", json={"name": "T"}).json()
    r = client.get(f"/api/results/{ch['id']}").json()
    assert r["has_key"] is False and r["rows"] == [] and r["youtube"] is None
    r = client.post(f"/api/results/{ch['id']}/collect")
    assert r.status_code == 422 and "YOUTUBE_API_KEY" in r.json()["detail"]
    as_(client, tok_b)
    assert client.get(f"/api/results/{ch['id']}").status_code == 200  # todos veem
    assert client.post(f"/api/results/{ch['id']}/collect").status_code == 403
    as_(client, tok_a)


def test_daily_run(client, monkeypatch):
    from app.db import get_session

    _ch, _pf, a, _b = _team(client)
    monkeypatch.setattr(perf, "collect_in_background", lambda bind, cid: None)
    client.patch(f"/api/items/{a['id']}", json={"published_url": "https://youtu.be/bomba000000"})
    db = next(client.app.dependency_overrides[get_session]())
    monkeypatch.delenv("YOUTUBE_API_KEY", raising=False)
    assert perf.daily_due(db) is False  # sem chave não roda
    monkeypatch.setenv("YOUTUBE_API_KEY", "AIzaSyA1234567890abcdefghijklmnop")
    assert perf.daily_due(db) is True
    out = perf.run_daily(db, FakeYT(extra=[video("bomba000000", 1750, 10, 600)]))
    assert out["photos"] == 1
    assert perf.last_run(db) == {"day": perf.today_br().isoformat(), "photos": 1, "error": ""}
    assert perf.daily_due(db) is False  # já rodou hoje

    class Broken(FakeYT):
        def videos(self, ids):
            raise yt.Invalid("Cota diária da YouTube Data API esgotada. Tente amanhã.")

    tomorrow = utcnow() + timedelta(days=1)
    assert perf.daily_due(db, tomorrow) is True
    perf.run_daily(db, Broken(), tomorrow)
    assert "Cota" in perf.last_run(db)["error"] and perf.daily_due(db, tomorrow) is False
    db.close()


def test_results_show_approved_packaging(client, monkeypatch):
    from app.db import get_session
    from app.models import StageOutput

    ch, _pf, a, _b = _team(client)
    monkeypatch.setattr(perf, "collect_in_background", lambda bind, cid: None)
    client.patch(f"/api/items/{a['id']}", json={"published_url": "https://youtu.be/bomba000000"})
    db = next(client.app.dependency_overrides[get_session]())
    emb = {"titulos": [{"texto": "Você não aguentaria", "formula": "E se você fosse X"}], "titulo_escolhido": "Você não aguentaria",
           "thumb_escolhida": {"nome": "Rosto em choque", "texto_na_thumb": "DOR"}}
    db.add(StageOutput(item_id=a["id"], room="embalagem", stage_name="Embalagem", status="approved",
                       final_json=json.dumps(emb), approved_at=utcnow()))
    db.commit()
    db.close()
    monkeypatch.setattr(yt, "client", lambda **_: FakeYT(extra=[video("bomba000000", 1750, 10, 600)]))
    row = client.post(f"/api/results/{ch['id']}/collect").json()["results"]["rows"][0]
    assert row["packaging"] == {"title": "Você não aguentaria", "formula": "E se você fosse X", "thumb": 'Rosto em choque · "DOR"'}


def test_migration_adds_short_link(tmp_path):
    import sqlite3

    from app.db import init_db, make_engine

    db = tmp_path / "old.db"
    con = sqlite3.connect(db)
    con.execute("CREATE TABLE production_items (id INTEGER PRIMARY KEY, title VARCHAR(160))")
    con.commit()
    con.close()
    init_db(make_engine(f"sqlite:///{db}"))
    con = sqlite3.connect(db)
    assert "published_url_short" in [r[1] for r in con.execute("PRAGMA table_info(production_items)")]
    tables = [r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")]
    assert "video_metrics" in tables and "channel_performance" in tables


def test_real_client_endpoints_and_costs(monkeypatch):
    """Passa pelo cliente de verdade (sem rede): cada endpoint tem custo, budget e registro de chamada."""
    seen = []

    class Resp(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def fake_open(req, timeout=0):
        seen.append(req.full_url)
        return Resp(json.dumps({"items": [{"contentDetails": {"videoId": "abcdefghijk"}}]}).encode())

    monkeypatch.setattr(yt.urllib.request, "urlopen", fake_open)
    log, spent = [], []
    c = yt.YouTubeClient("AIzaSyA1234567890abcdefghijklmnop", budget=spent.append,
                         on_call=lambda e, u, s, ms: log.append((e, u, s)))
    c.search("história", "BR", "pt")
    c.popular("BR", "27")
    c.videos(["abcdefghijk"])
    c.channels(handle="@x")
    c.uploads("UUx", 10)
    assert spent == [100, 1, 1, 1, 1] and c.units == 104
    assert [e for e, _, _ in log] == ["search", "videos", "videos", "channels", "playlistItems"]
    assert all(s == "ok" for _, _, s in log) and "chart=mostPopular" in seen[1]
