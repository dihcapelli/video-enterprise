"""Comentários nos itens, linha do tempo das etapas e link publicado."""
from datetime import date

from conftest import advance
from test_auth_permissions import as_, setup_two


def test_comments_notify_team_and_only_author_deletes(client):
    a_id, tok_a, b_id, tok_b = setup_two(client)
    ch = client.post("/api/channels", json={"name": "Time A"}).json()
    it = client.post("/api/items", json={"channel_id": ch["id"], "title": "Vídeo 1"}).json()
    assert it["comments"] == 0

    # Bia não é do time, mas todos veem tudo: pode comentar, e o responsável é avisado
    as_(client, tok_b)
    r = client.post(f"/api/items/{it['id']}/comments", json={"text": "  Gostei do gancho  "})
    assert r.status_code == 201, r.text
    c = r.json()
    assert c["text"] == "Gostei do gancho" and c["author"] == "Bia" and c["can_delete"]
    assert client.post(f"/api/items/{it['id']}/comments", json={"text": "   "}).status_code == 422
    assert client.post(f"/api/items/{it['id']}/comments", json={"text": "x" * 1001}).status_code == 422

    as_(client, tok_a)
    n = client.get("/api/notifications").json()["items"][0]
    assert n["type"] == "item_comment" and n["actor"] == "Bia" and "Gostei do gancho" in n["body"]
    assert n["link"] == f"#/production/{ch['id']}"
    th = client.get(f"/api/items/{it['id']}/thread").json()
    assert [x["text"] for x in th["comments"]] == ["Gostei do gancho"] and not th["comments"][0]["can_delete"]
    board = client.get(f"/api/channels/{ch['id']}/board").json()
    assert board["columns"][0]["items"][0]["comments"] == 1

    # só quem escreveu apaga
    assert client.delete(f"/api/item-comments/{c['id']}").status_code == 403
    as_(client, tok_b)
    assert client.delete(f"/api/item-comments/{c['id']}").status_code == 204
    assert client.get(f"/api/items/{it['id']}/thread").json()["comments"] == []

    # quem comenta não recebe o próprio aviso
    assert not any(x["type"] == "item_comment" for x in client.get("/api/notifications").json()["items"])


def test_history_and_published_link(client):
    ch = client.post("/api/channels", json={"name": "Time H"}).json()
    it = client.post("/api/items", json={"channel_id": ch["id"], "title": "Vídeo 2"}).json()
    stages = [c["stage"] for c in client.get(f"/api/channels/{ch['id']}/board").json()["columns"]]

    client.post(f"/api/items/{it['id']}/advance")
    client.post(f"/api/items/{it['id']}/back")
    client.post(f"/api/items/{it['id']}/move", json={"stage_id": stages[-1]["id"]})
    out = advance(client, it["id"]).json()["item"]
    assert out["status"] == "done" and out["published_at"] == date.today().isoformat()

    hist = client.get(f"/api/items/{it['id']}/thread").json()["history"]
    assert [h["action"] for h in hist] == ["finished", "checklist", "moved", "back", "advanced", "created"]
    assert hist[4]["from_stage"] == stages[0]["name"] and hist[4]["to_stage"] == stages[1]["name"]
    assert hist[3]["from_stage"] == stages[1]["name"] and hist[3]["to_stage"] == stages[0]["name"]

    # link publicado: só endereço completo; vazio limpa
    r = client.patch(f"/api/items/{it['id']}", json={"published_url": "youtube.com/watch?v=x"})
    assert r.status_code == 422 and "https://" in r.json()["detail"]
    r = client.patch(f"/api/items/{it['id']}", json={"published_url": "https://youtu.be/abc", "published_at": "2026-12-01"})
    assert r.json()["published_url"] == "https://youtu.be/abc" and r.json()["published_at"] == "2026-12-01"
    assert client.patch(f"/api/items/{it['id']}", json={"published_url": None}).json()["published_url"] == ""

    # reabrir registra na linha do tempo e mantém a data em que foi ao ar
    out = client.post(f"/api/items/{it['id']}/back").json()
    assert out["status"] == "active" and out["published_at"] == "2026-12-01"
    assert client.get(f"/api/items/{it['id']}/thread").json()["history"][0]["action"] == "reopened"

    # excluir o item apaga a conversa junto
    client.post(f"/api/items/{it['id']}/comments", json={"text": "ok"})
    client.delete(f"/api/items/{it['id']}")
    assert client.get(f"/api/items/{it['id']}/thread").status_code == 404
