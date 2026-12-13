"""Chaves de integração (n8n, Make...): escopos, revogação, limite e avisos 'via integração'."""
import pytest
from app.services import integrations as svc
from conftest import PASSWORD, login_as


def _key(client, scopes, name="n8n"):
    r = client.post("/api/integrations", json={"name": name, "scopes": scopes})
    assert r.status_code == 201, r.text
    return r.json()


def _as_key(client, token):
    return {"Authorization": f"Bearer {token}"}


def test_create_lists_without_token_and_hash_only_in_db(client):
    k = _key(client, ["tasks:create"])
    assert k["token"].startswith("stk_") and k["prefix"] == k["token"][:12]
    listed = client.get("/api/integrations").json()
    assert listed["keys"][0]["name"] == "n8n" and "token" not in listed["keys"][0]
    assert {s["key"] for s in listed["scopes"]} == set(svc.SCOPES)
    # o token em si não fica no banco: só o hash
    from app.db import get_session

    gen = client.app.dependency_overrides[get_session]()
    db = next(gen)
    from app.models import IntegrationKey

    row = db.query(IntegrationKey).one()
    assert row.token_hash != k["token"] and k["token"] not in (row.token_hash + row.prefix + row.scopes)


def test_validation(client):
    assert client.post("/api/integrations", json={"name": "x", "scopes": ["apagar:tudo"]}).status_code == 422
    assert client.post("/api/integrations", json={"name": "x", "scopes": []}).status_code == 422
    assert client.post("/api/integrations", json={"name": "", "scopes": ["notify"]}).status_code == 422


def test_scopes_limit_routes(client):
    k = _key(client, ["tasks:create", "channels:read"])
    h = _as_key(client, k["token"])
    me = client.get("/api/integrations/me", headers=h)
    assert me.status_code == 200 and me.json()["key"] == "n8n" and me.json()["director"] == "Teste"
    assert client.get("/api/channels", headers=h).status_code == 200
    t = client.post("/api/tasks", json={"title": "Vinda do n8n"}, headers=h)
    assert t.status_code == 201, t.text
    # fora dos escopos: 403
    assert client.post("/api/ideas", json={"title": "Ideia"}, headers=h).status_code == 403
    assert client.get("/api/tasks", headers=h).status_code == 403
    assert client.delete(f"/api/tasks/{t.json()['id']}", headers=h).status_code == 403
    # uma chave nunca cria nem revoga chaves
    assert client.post("/api/integrations", json={"name": "outra", "scopes": ["notify"]}, headers=h).status_code == 403
    assert client.post(f"/api/integrations/{k['id']}/revoke", headers=h).status_code == 403
    # uso registrado
    row = client.get("/api/integrations").json()["keys"][0]
    assert row["uses"] >= 3 and row["last_used_at"]


def test_wrong_and_revoked_token(client):
    k = _key(client, ["notify"])
    assert client.get("/api/integrations/me", headers=_as_key(client, "stk_errado")).status_code == 401
    assert client.post(f"/api/integrations/{k['id']}/revoke").json()["revoked"] is True
    assert client.get("/api/integrations/me", headers=_as_key(client, k["token"])).status_code == 401


def test_only_owner_revokes(client):
    k = _key(client, ["notify"])
    other = client.post("/api/directors", json={"name": "Outro", "password": PASSWORD}).json()
    login_as(client, other["id"])
    assert client.post(f"/api/integrations/{k['id']}/revoke").status_code == 404
    assert client.get("/api/integrations").json()["keys"] == []


def test_rate_limit(client, monkeypatch):
    monkeypatch.setattr(svc, "RATE_PER_MIN", 3)
    h = _as_key(client, _key(client, ["notify"])["token"])
    codes = [client.get("/api/integrations/me", headers=h).status_code for _ in range(4)]
    assert codes == [200, 200, 200, 429]


def test_notify_and_via_label_reach_owner(client):
    owner = client.get("/api/me").json()["director"]["id"]
    ch = client.post("/api/channels", json={"name": "Time A", "director_id": owner}).json()
    k = _key(client, ["notify", "ideas:create", "items:create"])
    h = _as_key(client, k["token"])
    r = client.post("/api/integrations/notify", json={"title": "Fluxo rodou", "body": "ok", "link": "#/ideas"}, headers=h)
    assert r.status_code == 201 and r.json()["delivered"] == 1
    assert client.post("/api/integrations/notify", json={"title": "x", "link": "https://mal.com"}, headers=h).status_code == 422
    assert client.post("/api/integrations/notify", json={"title": "x", "channel_id": 99999}, headers=h).status_code == 404
    item = client.post("/api/items", json={"channel_id": ch["id"], "title": "Card do n8n"}, headers=h)
    assert item.status_code == 201, item.text
    assert client.post("/api/ideas", json={"title": "Ideia do n8n"}, headers=h).status_code == 201
    titles = [n["title"] for n in client.get("/api/notifications").json()["items"]]
    assert "Fluxo rodou · via n8n" in titles
    assert any("Card do n8n" in t and t.endswith("· via n8n") for t in titles)


def test_human_session_cannot_use_notify(client):
    assert client.post("/api/integrations/notify", json={"title": "x"}).status_code == 403


@pytest.mark.parametrize("path", ["/api/integrations", "/api/integrations/me"])
def test_requires_login(client, path):
    client.headers.pop("Authorization")
    assert client.get(path).status_code == 401
