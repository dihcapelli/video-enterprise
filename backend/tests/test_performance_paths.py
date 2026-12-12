"""Otimizações de performance: o resultado tem de ser o mesmo de antes, só com menos idas ao banco."""
import json
from datetime import datetime, timezone

from sqlalchemy import event
from sqlalchemy.orm import Session

from app.models import RadarChannel
from app.services import request_cache
from app.services import settings as settings_svc


def test_request_cache_is_cleared_by_any_write(client):
    from app.db import get_session

    gen = client.app.dependency_overrides[get_session]()
    db: Session = next(gen)
    calls = {"n": 0}

    def load():
        calls["n"] += 1
        return calls["n"]

    assert request_cache.cached(db, "k", load) == 1
    assert request_cache.cached(db, "k", load) == 1  # mesma sessão: não relê
    settings_svc.update(db, {"stall_days": 9})  # commit apaga o cache
    assert request_cache.cached(db, "k", load) == 2
    assert settings_svc.get_all(db)["stall_days"] == 9
    cfg = settings_svc.get_all(db)
    cfg["stall_days"] = 99  # quem chama pode mexer na cópia sem estragar o cache
    assert settings_svc.get_all(db)["stall_days"] == 9
    gen.close()


def test_permission_change_is_seen_in_the_same_session(client):
    """Trocar os collabs e checar a permissão no mesmo pedido: o cache não pode servir o mapa velho."""
    from test_auth_permissions import as_, setup_two

    _, tok_a, b_id, tok_b = setup_two(client)
    as_(client, tok_a)
    ch = client.post("/api/channels", json={"name": "Time"}).json()
    as_(client, tok_b)
    assert client.post("/api/items", json={"channel_id": ch["id"], "title": "x"}).status_code == 403
    as_(client, tok_a)
    client.put(f"/api/channels/{ch['id']}/collaborators", json={"director_ids": [b_id]})
    as_(client, tok_b)
    assert client.post("/api/items", json={"channel_id": ch["id"], "title": "x"}).status_code == 201


def _count(client, url):
    from app.db import get_session

    gen = client.app.dependency_overrides[get_session]()
    bind = next(gen).get_bind()
    gen.close()
    n = {"q": 0}

    def inc(*_a):
        n["q"] += 1

    event.listen(bind, "before_cursor_execute", inc)
    try:
        r = client.get(url)
    finally:
        event.remove(bind, "before_cursor_execute", inc)
    return r, n["q"]


def test_lists_do_not_grow_queries_with_data(client):
    """N+1: a lista de itens e a de times fazem o mesmo número de consultas com 2 ou com 12 times."""
    from test_auth_permissions import as_, setup_two

    _, tok_a, _, _ = setup_two(client)
    as_(client, tok_a)

    def add(n):
        for i in range(n):
            ch = client.post("/api/channels", json={"name": f"T{i}{n}"}).json()
            for k in range(3):
                client.post("/api/items", json={"channel_id": ch["id"], "title": f"v{k}"})

    add(2)
    _, items_few = _count(client, "/api/items")
    _, chans_few = _count(client, "/api/channels")
    add(10)
    r, items_many = _count(client, "/api/items")
    assert len(r.json()) == 36
    _, chans_many = _count(client, "/api/channels")
    assert items_many == items_few and chans_many == chans_few, (items_few, items_many, chans_few, chans_many)


def test_radar_channel_list_pages_in_the_database(client):
    from app.db import get_session

    gen = client.app.dependency_overrides[get_session]()
    db = next(gen)
    for i in range(45):
        db.add(RadarChannel(youtube_id=f"UC{i:022d}", title=f"Canal {i:02d}", language="pt", score=i,
                            analyzed_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
                            metrics=json.dumps({"formato": "longo" if i % 3 else "short"})))
    db.commit()
    gen.close()
    p1 = client.get("/api/radar/channels").json()
    p2 = client.get("/api/radar/channels", params={"page": 2}).json()
    assert p1["total"] == 45 and p1["pages"] == 2 and len(p1["items"]) == 30 and len(p2["items"]) == 15
    assert [c["score"] for c in p1["items"]][:3] == [44, 43, 42]  # ordem por nota mantida
    assert {c["id"] for c in p1["items"]}.isdisjoint({c["id"] for c in p2["items"]})
    shorts = client.get("/api/radar/channels", params={"format": "short"}).json()
    assert shorts["total"] == 15 and all(c["score"] % 3 == 0 for c in shorts["items"])
    assert client.get("/api/radar/channels", params={"q": "Canal 4"}).json()["total"] == 5  # "Canal 40".."Canal 44"
