"""Quadro de avisos: quem recebe o quê, agrupamento, leitura e preferências."""
from test_auth_permissions import as_, setup_two


def inbox(client, token, **params):
    as_(client, token)
    return client.get("/api/notifications", params=params).json()


def test_team_assignment_and_general_notices(client):
    a_id, tok_a, b_id, tok_b = setup_two(client)
    as_(client, tok_a)
    ch = client.post("/api/channels", json={"name": "Time A"}).json()
    # Bia entra na collab -> aviso "para você"
    client.put(f"/api/channels/{ch['id']}/collaborators", json={"director_ids": [b_id]})
    nb = inbox(client, tok_b)
    assert nb["items"][0]["type"] == "collab_added" and nb["items"][0]["category"] == "voce"
    assert nb["items"][0]["link"] == f"#/channels/{ch['id']}"

    # Bia (collab) cria item e conclui etapa: o responsável (A) é avisado; Bia não recebe o próprio
    as_(client, tok_b)
    it = client.post("/api/items", json={"channel_id": ch["id"], "title": "Vídeo 1"}).json()
    client.post(f"/api/items/{it['id']}/advance")
    na = inbox(client, tok_a)
    types = [n["type"] for n in na["items"]]
    assert "item_created" in types and "item_stage_done" in types
    assert all(n["actor"] == "Bia" for n in na["items"] if n["type"].startswith("item_"))
    assert not any(n["type"].startswith("item_") for n in inbox(client, tok_b)["items"])

    # atribuição: A atribui tarefa à Bia
    as_(client, tok_a)
    client.post("/api/tasks", json={"title": "Roteiro", "channel_id": ch["id"], "director_id": b_id, "due_date": "2026-12-25"})
    nb = inbox(client, tok_b, category="voce")
    t = next(n for n in nb["items"] if n["type"] == "task_assigned")
    assert "25/12/2026" in t["body"]

    # geral: novo diretor avisa todos
    client.post("/api/directors", json={"name": "Caio", "password": "caio1234"})
    assert inbox(client, tok_a, category="geral")["items"][0]["type"] == "director_joined"

    # o escritório (público) não revela quantos avisos cada um tem
    assert "mailboxes" not in client.get("/api/office").json()


def test_direct_messages(client):
    a_id, tok_a, b_id, tok_b = setup_two(client)
    as_(client, tok_a)
    r = client.post("/api/notifications/send", json={"to_id": b_id, "text": "  Oi Bia, vamos revisar o roteiro?  "})
    assert r.status_code == 201 and r.json() == {"delivered": True, "to": "Bia"}
    n = inbox(client, tok_b)["items"][0]
    assert n["type"] == "direct_message" and n["actor"] == "Teste" and n["body"] == "Oi Bia, vamos revisar o roteiro?"
    assert n["title"].startswith("Teste: Oi Bia")
    # regras: não para si mesmo, não vazia, não gigante, diretor existente, exige login
    as_(client, tok_a)
    assert client.post("/api/notifications/send", json={"to_id": a_id, "text": "oi"}).status_code == 422
    assert client.post("/api/notifications/send", json={"to_id": b_id, "text": "   "}).status_code == 422
    assert client.post("/api/notifications/send", json={"to_id": b_id, "text": "x" * 501}).status_code == 422
    assert client.post("/api/notifications/send", json={"to_id": 9999, "text": "oi"}).status_code == 404
    client.headers.pop("Authorization", None)
    assert client.post("/api/notifications/send", json={"to_id": b_id, "text": "oi"}).status_code == 401
    # quem desligou o tipo não recebe, e o remetente é avisado
    as_(client, tok_b)
    client.put("/api/notifications/prefs", json={"prefs": {"direct_message": False}})
    as_(client, tok_a)
    assert client.post("/api/notifications/send", json={"to_id": b_id, "text": "de novo"}).json()["delivered"] is False
    assert len(inbox(client, tok_b)["items"]) == 1


def test_grouping_read_and_prefs(client):
    a_id, tok_a, b_id, tok_b = setup_two(client)
    as_(client, tok_a)
    ch = client.post("/api/channels", json={"name": "Time A", "collaborators": [b_id]}).json()
    assert inbox(client, tok_b)["items"][0]["type"] == "collab_added"  # convidado já na criação
    as_(client, tok_b)
    it = client.post("/api/items", json={"channel_id": ch["id"], "title": "V"}).json()
    for i in range(3):
        client.patch(f"/api/items/{it['id']}", json={"title": f"V{i}"})
    na = inbox(client, tok_a)
    upd = [n for n in na["items"] if n["type"] == "item_updated"]
    assert len(upd) == 1 and upd[0]["count"] == 3  # agrupado, não 3 avisos

    # marcar lido / não lido / todos
    s = client.post("/api/notifications/read", json={"ids": [upd[0]["id"]]}).json()
    assert s["unread"] == na["unread"] - 1
    s = client.post("/api/notifications/read", json={}).json()
    assert s["unread"] == 0
    client.post("/api/notifications/read", json={"ids": [upd[0]["id"]], "unread": True})
    assert client.get("/api/notifications/summary").json()["unread"] == 1
    assert client.delete("/api/notifications/read").json()["unread"] == 1  # limpa só os lidos

    # preferências: A desliga "item_updated"
    tp = client.get("/api/notifications/types").json()
    assert any(t["key"] == "item_updated" and t["enabled"] and t["trigger"] for t in tp["types"])
    client.put("/api/notifications/prefs", json={"prefs": {"item_updated": False, "inexistente": True}})
    before = client.get("/api/notifications/summary").json()["unread"]
    as_(client, tok_b)
    client.patch(f"/api/items/{it['id']}", json={"priority": "high"})
    as_(client, tok_a)
    assert client.get("/api/notifications/summary").json()["unread"] == before
    # isolamento: ninguém lê o correio de outro (a rota sempre usa o logado)
    assert client.get("/api/notifications").status_code == 200
    client.headers.pop("Authorization")
    assert client.get("/api/notifications").status_code == 401


def _titles(client):
    return [n["title"] + " | " + (n.get("body") or "") for n in client.get("/api/notifications").json()["items"]]


def test_task_edit_notifies_creator_and_assignee_not_team(client):
    """Diogo (o diretor "Teste" da fixture) cria e atribui a Daisuke; os dois seguem editando e cada um é avisado da edição do outro.
    O resto do time não recebe."""
    from conftest import PASSWORD, login_as

    diogo = client.get("/api/me").json()["director"]["id"]
    dai = client.post("/api/directors", json={"name": "Daisuke", "password": PASSWORD}).json()["id"]
    outro = client.post("/api/directors", json={"name": "Outro", "password": PASSWORD}).json()["id"]
    ch = client.post("/api/channels", json={"name": "Time do Diogo", "director_id": diogo}).json()
    client.post(f"/api/channels/{ch['id']}/collaborators", json={"director_id": outro})
    t = client.post("/api/tasks", json={"title": "Configuração LLM", "description": "Execução local",
                                        "director_id": dai, "channel_id": ch["id"]}).json()

    login_as(client, dai)
    assert client.patch(f"/api/tasks/{t['id']}", json={"description": "Execução local\nAPI"}).status_code == 200

    login_as(client, diogo)
    assert any('Daisuke editou a tarefa "Configuração LLM"' in x and "descrição" in x for x in _titles(client))
    # depois da edição do responsável, o dono continua editando
    assert client.patch(f"/api/tasks/{t['id']}", json={"priority": "high"}).status_code == 200

    login_as(client, dai)
    assert any('Teste editou a tarefa "Configuração LLM"' in x and "prioridade" in x for x in _titles(client))
    # o responsável não reatribui
    assert client.patch(f"/api/tasks/{t['id']}", json={"director_id": diogo}).status_code == 403

    login_as(client, outro)
    assert not any("editou a tarefa" in x for x in _titles(client))


def test_task_edit_notice_can_be_turned_off(client):
    from conftest import PASSWORD, login_as

    diogo = client.get("/api/me").json()["director"]["id"]
    dai = client.post("/api/directors", json={"name": "Daisuke", "password": PASSWORD}).json()["id"]
    t = client.post("/api/tasks", json={"title": "T", "director_id": dai}).json()
    r = client.put("/api/notifications/prefs", json={"prefs": {"task_updated": False}})
    assert r.status_code in (200, 204), r.text
    login_as(client, dai)
    client.patch(f"/api/tasks/{t['id']}", json={"description": "x"})
    login_as(client, diogo)
    assert not any("editou a tarefa" in x for x in _titles(client))
