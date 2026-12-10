"""Collab: o responsável convida outros diretores para editar o time junto."""
from test_auth_permissions import as_, setup_two


def _third(client):
    c = client.post("/api/directors", json={"name": "Caio", "password": "caio1234"}).json()
    tok = client.post("/api/auth/login", json={"director_id": c["id"], "password": "caio1234"}).json()["token"]
    return c["id"], tok


def test_collab_edits_together_but_only_owner_manages(client):
    a_id, tok_a, b_id, tok_b = setup_two(client)
    c_id, tok_c = _third(client)
    ch = client.post("/api/channels", json={"name": "Time A"}, headers=as_(client, tok_a)).json()
    item = client.post("/api/items", json={"channel_id": ch["id"], "title": "V1"}, headers=as_(client, tok_a)).json()

    # sem collab, B só vê
    assert client.patch(f"/api/items/{item['id']}", json={"title": "x"}, headers=as_(client, tok_b)).status_code == 403
    # só o responsável escolhe os collabs
    assert client.put(f"/api/channels/{ch['id']}/collaborators", json={"director_ids": [b_id]},
                      headers=as_(client, tok_b)).status_code == 403
    r = client.put(f"/api/channels/{ch['id']}/collaborators", json={"director_ids": [b_id, a_id, b_id]},
                   headers=as_(client, tok_a)).json()
    assert r["collaborators"] == [b_id]  # o responsável e repetidos ficam de fora
    assert r["can_manage"] is True

    # B (collab) edita time, itens, tarefas e plataformas como o responsável
    hb = as_(client, tok_b)
    got = client.get(f"/api/channels/{ch['id']}", headers=hb).json()
    assert got["can_edit"] and got["is_collab"] and not got["can_manage"]
    assert client.patch(f"/api/items/{item['id']}", json={"title": "V1 editado"}, headers=hb).status_code == 200
    assert client.patch(f"/api/channels/{ch['id']}", json={"niche": "games"}, headers=hb).status_code == 200
    t = client.post("/api/tasks", json={"title": "Roteiro", "channel_id": ch["id"]}, headers=hb)
    assert t.status_code == 201
    assert client.post(f"/api/channels/{ch['id']}/platforms", json={"platform": "tiktok"}, headers=hb).status_code == 201
    board = client.get(f"/api/channels/{ch['id']}/board", headers=hb).json()
    assert all(i["can_edit"] for col in board["columns"] for i in col["items"])

    # mas não exclui o time, não passa a responsabilidade nem mexe na lista de collabs
    assert client.delete(f"/api/channels/{ch['id']}", headers=hb).status_code == 403
    assert client.patch(f"/api/channels/{ch['id']}", json={"director_id": b_id}, headers=hb).status_code == 403
    assert client.delete(f"/api/channels/{ch['id']}/collaborators/{c_id}", headers=hb).status_code == 403
    # C continua só vendo
    assert client.patch(f"/api/items/{item['id']}", json={"title": "y"}, headers=as_(client, tok_c)).status_code == 403

    # aparece na sala de B e no escritório
    hb = as_(client, tok_b)
    room = client.get(f"/api/directors/{b_id}/room", headers=hb).json()
    assert [c["id"] for c in room["my_channels"]] == [ch["id"]]
    pod = next(t for t in client.get("/api/office").json()["teams"] if t["id"] == ch["id"])
    assert pod["collaborators"] == ["Bia"]

    # B sai da collab sozinho
    r = client.delete(f"/api/channels/{ch['id']}/collaborators/{b_id}", headers=hb).json()
    assert r["collaborators"] == [] and r["can_edit"] is False
    assert client.patch(f"/api/items/{item['id']}", json={"title": "z"}, headers=hb).status_code == 403


def test_collab_on_create_and_transfer(client):
    a_id, tok_a, b_id, tok_b = setup_two(client)
    ha = as_(client, tok_a)
    ch = client.post("/api/channels", json={"name": "Time Collab", "collaborators": [b_id]}, headers=ha).json()
    assert ch["collaborators"] == [b_id]
    assert client.post("/api/channels", json={"name": "Bad", "collaborators": [999]}, headers=ha).status_code == 422
    # passar a responsabilidade para o collab: ele sai da lista (já edita tudo)
    r = client.patch(f"/api/channels/{ch['id']}", json={"director_id": b_id}, headers=ha).json()
    assert r["director_id"] == b_id and r["collaborators"] == []
    assert r["can_edit"] is False  # A deixou de ser responsável e não é collab
    # o novo responsável também pode convidar
    ch2 = client.post("/api/channels", json={"name": "T2", "collaborators": [a_id]}, headers=as_(client, tok_b)).json()
    assert ch2["collaborators"] == [a_id]


def test_empty_optional_text_from_forms_is_accepted(client):
    """Formulário com briefing/descrição vazios manda null: deve virar texto vazio, não erro 422."""
    ch = client.post("/api/channels", json={"name": "T", "notes": None}).json()
    it = client.post("/api/items", json={"channel_id": ch["id"], "title": "V", "description": None, "due_date": "2026-12-25"})
    assert it.status_code == 201 and it.json()["description"] == ""
    t = client.post("/api/tasks", json={"title": "x", "description": None})
    assert t.status_code == 201
