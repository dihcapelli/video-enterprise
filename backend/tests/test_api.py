from datetime import date, timedelta

from conftest import login_as


def mk_director(client, name="Ana", login=True, **kw):
    """Cria um diretor e (por padrão) passa a usar a sessão dele."""
    r = client.post("/api/directors", json={"name": name, "password": "senha123", **kw})
    assert r.status_code == 201, r.text
    if login:
        login_as(client, r.json()["id"])
    return r.json()


def mk_channel(client, **kw):
    body = {"name": "Canal A", "niche": "história", "tags": "Shorts, docs ,shorts", **kw}
    r = client.post("/api/channels", json=body)
    assert r.status_code == 201, r.text
    return r.json()


def test_hire_many_directors(client):
    # o diretor de teste ocupa a sala 1; não há mais limite de 3
    for i in range(5):
        d = mk_director(client, f"D{i}", login=False)
        assert d["slot"] == i + 2
        assert d["level"]["level"] == 1
    assert len(client.get("/api/directors").json()) == 6
    # a sala informada à mão continua sendo respeitada
    assert client.post("/api/directors", json={"name": "Z", "password": "senha123", "slot": 3}).status_code == 409


def test_hiring_requires_login_after_the_first_director(client):
    token = client.headers.pop("Authorization")
    r = client.post("/api/directors", json={"name": "Intruso", "password": "senha123"})
    assert r.status_code == 401 and "contratar" in r.json()["detail"]
    assert len(client.get("/api/directors").json()) == 1
    client.headers["Authorization"] = token
    assert client.post("/api/directors", json={"name": "Contratada", "password": "senha123"}).status_code == 201


def test_office_always_offers_a_vacant_room_to_hire(client):
    rooms = client.get("/api/office").json()["rooms"]
    assert [r["slot"] for r in rooms] == [1, 2] and rooms[1]["director"] is None
    for i in range(3):
        mk_director(client, f"D{i}", login=False)
    rooms = client.get("/api/office").json()["rooms"]
    assert [r["slot"] for r in rooms] == [1, 2, 3, 4, 5]
    assert rooms[-1]["director"] is None and all(r["director"] for r in rooms[:-1])
    # a sala de quem saiu volta a ficar disponível
    gone = rooms[1]["director"]["id"]
    from conftest import login_as as _login

    _login(client, gone)
    assert client.delete(f"/api/directors/{gone}").status_code == 204
    _login(client, rooms[0]["director"]["id"])
    assert client.get("/api/office").json()["rooms"][-1]["slot"] == 2


def test_channel_tags_and_filters(client):
    d = mk_director(client)
    c = mk_channel(client, director_id=d["id"], priority="high")
    assert c["tags"] == ["shorts", "docs"]
    assert c["uses_custom_pipeline"] is False
    mk_channel(client, name="Canal B", niche="finanças", status="paused", tags=["money"])
    assert len(client.get("/api/channels", params={"tag": "docs"}).json()) == 1
    assert len(client.get("/api/channels", params={"niche": "finanças"}).json()) == 1
    # quem cria o time vira o responsável quando nenhum é informado
    assert len(client.get("/api/channels", params={"director_id": d["id"]}).json()) == 2
    facets = client.get("/api/channels/facets").json()
    assert facets["niches"] == ["finanças", "história"]


def test_item_advance_awards_xp_once_and_completes(client):
    d = mk_director(client)
    c = mk_channel(client, director_id=d["id"])
    item = client.post("/api/items", json={"channel_id": c["id"], "title": "Vídeo 1"}).json()
    board = client.get(f"/api/channels/{c['id']}/board").json()
    stages = [col["stage"] for col in board["columns"]]
    assert item["stage_id"] == stages[0]["id"]
    assert item["director_id"] == d["id"]  # herdado do canal

    r = client.post(f"/api/items/{item['id']}/advance").json()
    assert r["xp_awarded"] == stages[0]["xp_reward"]
    # volta e avança de novo: sem XP duplicado
    client.post(f"/api/items/{item['id']}/back")
    r = client.post(f"/api/items/{item['id']}/advance").json()
    assert r["xp_awarded"] == 0

    total = stages[0]["xp_reward"]
    for st in stages[1:]:
        r = client.post(f"/api/items/{item['id']}/advance").json()
        total += st["xp_reward"]
    assert r["item"]["status"] == "done"
    assert r["director"]["level"]["xp"] == total
    assert r["director"]["level"]["level"] >= 1


def test_blocked_item_cannot_advance_and_alerts(client):
    c = mk_channel(client)
    item = client.post("/api/items", json={
        "channel_id": c["id"], "title": "X", "due_date": (date.today() - timedelta(days=2)).isoformat(),
    }).json()
    assert any(a["type"] == "overdue" for a in item["alerts"])
    client.post(f"/api/items/{item['id']}/block", json={"reason": "sem locução"})
    assert client.post(f"/api/items/{item['id']}/advance").status_code == 409
    alerts = client.get("/api/alerts").json()
    types = {a["type"] for a in alerts}
    assert {"blocked", "overdue"} <= types
    ch = client.get(f"/api/channels/{c['id']}").json()
    assert ch["worst_alert"] == "critical"


def test_task_complete_xp_and_reopen_reverses(client):
    d = mk_director(client)
    client.patch("/api/settings", json={"task_xp_default": 40})
    t = client.post("/api/tasks", json={"title": "Fechar mês", "module": "finance"}).json()
    assert t["effective_xp"] == 40
    r = client.post(f"/api/tasks/{t['id']}/complete").json()
    assert r["xp_awarded"] == 40 and r["director"]["level"]["xp"] == 40
    assert client.post(f"/api/tasks/{t['id']}/complete").status_code == 409
    client.post(f"/api/tasks/{t['id']}/reopen")
    assert next(x for x in client.get("/api/directors").json() if x["id"] == d["id"])["level"]["xp"] == 0
    t2 = client.post("/api/tasks", json={"title": "Big", "xp": 150}).json()
    r = client.post(f"/api/tasks/{t2['id']}/complete").json()
    assert r["level_up"] is True and r["director"]["level"]["level"] == 2


def test_custom_pipeline_per_channel(client):
    c = mk_channel(client)
    item = client.post("/api/items", json={"channel_id": c["id"], "title": "V"}).json()
    client.post(f"/api/items/{item['id']}/advance")  # etapa 2
    p = client.post(f"/api/channels/{c['id']}/pipeline/customize").json()
    assert p["is_default"] is False and p["channel_ids"] == [c["id"]]
    ch = client.get(f"/api/channels/{c['id']}").json()
    assert ch["uses_custom_pipeline"] and ch["effective_pipeline_id"] == p["id"]
    # item remapeado para a etapa equivalente do novo pipeline
    it = client.get("/api/items", params={"channel_id": c["id"]}).json()[0]
    assert it["stage_id"] == p["stages"][1]["id"]

    # adiciona etapa específica e remove outra
    p = client.post(f"/api/pipelines/{p['id']}/stages", json={"name": "Legendas", "position": 4}).json()
    assert [s["name"] for s in p["stages"]][4] == "Legendas"
    victim = p["stages"][1]["id"]
    assert client.delete(f"/api/stages/{victim}").status_code == 204
    it = client.get("/api/items", params={"channel_id": c["id"]}).json()[0]
    assert it["stage_id"] == p["stages"][0]["id"]

    # reordena
    ids = [s["id"] for s in client.get(f"/api/pipelines/{p['id']}").json()["stages"]]
    p = client.put(f"/api/pipelines/{p['id']}/stages/order", json={"stage_ids": ids[::-1]}).json()
    assert [s["id"] for s in p["stages"]] == ids[::-1]

    # padrão continua intacto
    default = [x for x in client.get("/api/pipelines").json() if x["is_default"]][0]
    assert len(default["stages"]) == 7

    # volta para o padrão e exclui o específico
    client.put(f"/api/channels/{c['id']}/pipeline", json={"pipeline_id": None})
    assert client.delete(f"/api/pipelines/{p['id']}").status_code == 204
    assert client.delete(f"/api/pipelines/{default['id']}").status_code == 409


def test_snapshot_foto_do_dia(client):
    c = mk_channel(client)
    d1 = (date.today() - timedelta(days=10)).isoformat()
    d2 = date.today().isoformat()
    r = client.post("/api/snapshots", json={"date": d1, "channel_id": c["id"],
                                            "values": {"views": 1000, "subscribers": 50}})
    assert r.status_code == 201, r.text
    r = client.post("/api/snapshots", json={"date": d2, "channel_id": c["id"],
                                            "values": {"views": 1600, "subscribers": 80, "retention": 41.5}})
    snap = r.json()
    assert snap["deltas"] == {"views": 600, "subscribers": 30}
    # mesma data+escopo substitui
    r = client.post("/api/snapshots", json={"date": d2, "channel_id": c["id"], "values": {"views": 1700}})
    assert r.json()["id"] == snap["id"] and r.json()["values"] == {"views": 1700}
    # global separado
    client.post("/api/snapshots", json={"date": d2, "values": {"revenue": 99.9}})
    assert len(client.get("/api/snapshots").json()) == 3
    assert len(client.get("/api/snapshots", params={"scope": "global"}).json()) == 1
    series = client.get("/api/snapshots/series", params={"channel_id": c["id"]}).json()
    assert [p["views"] for p in series["points"]] == [1000, 1700]
    # métrica configurável nova
    m = client.post("/api/metrics", json={"key": "ctr", "label": "CTR", "unit": "%", "kind": "percent"})
    assert m.status_code == 201
    r = client.post("/api/snapshots", json={"date": d1, "values": {"ctr": 5.2}})
    assert r.status_code == 201
    bad = client.post("/api/snapshots", json={"date": d1, "values": {"nope": 1}})
    assert bad.status_code == 422


def test_room_and_finance(client):
    d = mk_director(client)
    mk_channel(client, director_id=d["id"])
    client.post("/api/finance/entries", json={"date": date.today().isoformat(), "kind": "income",
                                              "category": "adsense", "amount": 500})
    client.post("/api/finance/entries", json={"date": date.today().isoformat(), "kind": "expense",
                                              "category": "edição", "amount": 120.5})
    s = client.get("/api/finance/summary").json()
    assert s["balance"] == 379.5
    room = client.get(f"/api/directors/{d['id']}/room").json()
    assert {m["key"] for m in room["modules"]} >= {"finance", "marketing", "data", "ops", "production", "ideas"}
    assert any(a["type"] == "no_production" for a in room["alerts"])
    ov = client.get("/api/kpis/overview").json()
    assert ov["production"]["channels_active"] == 1
