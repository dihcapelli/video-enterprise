"""Login por senha, sessão e permissões por responsável/atribuição."""
from datetime import date

from conftest import PASSWORD, login_as


def as_(client, token):
    client.headers["Authorization"] = f"Bearer {token}"


def setup_two(client):
    """A = diretor de teste (logado). B = segundo diretor. Retorna tokens."""
    a_id = client.get("/api/me").json()["director"]["id"]
    tok_a = client.headers["Authorization"][7:]
    b = client.post("/api/directors", json={"name": "Bia", "password": "outra123",
                                            "appearance": {"body": "f", "hair": "bob", "hair_color": "#c0392b"}}).json()
    tok_b = client.post("/api/auth/login", json={"director_id": b["id"], "password": "outra123"}).json()["token"]
    return a_id, tok_a, b["id"], tok_b


def test_public_office_and_login_required(client):
    token = client.headers.pop("Authorization")
    off = client.get("/api/office")
    assert off.status_code == 200
    assert off.json()["rooms"][0]["director"]["name"] == "Teste"
    assert "password_hash" not in str(off.json())
    assert client.get("/api/directors").status_code == 200  # salas visíveis na tela inicial
    for path in ("/api/channels", "/api/tasks", "/api/agents", "/api/llm/config", "/api/alerts"):
        r = client.get(path)
        assert r.status_code == 401 and "login" in r.json()["detail"], path
    assert client.get("/api/me").json() == {"director": None}
    assert client.get("/api/me", headers={"Authorization": "Bearer 1.9999999999.forjado"}).json() == {"director": None}
    assert client.get("/api/me", headers={"Authorization": token}).json()["director"]["name"] == "Teste"


def test_login_errors_throttle_and_password_change(client):
    d_id = client.get("/api/me").json()["director"]["id"]
    assert client.post("/api/directors", json={"name": "X", "password": "12"}).status_code == 422
    for _ in range(5):
        r = client.post("/api/auth/login", json={"director_id": d_id, "password": "errada"})
        assert r.status_code == 401 and r.json()["detail"] == "Senha incorreta"
    r = client.post("/api/auth/login", json={"director_id": d_id, "password": PASSWORD})
    assert r.status_code == 401 and "Muitas tentativas" in r.json()["detail"]
    from app.services import auth

    auth._failures.clear()
    old = client.headers["Authorization"]
    new = client.post("/api/auth/password", json={"current": PASSWORD, "new": "nova-senha"}).json()["token"]
    assert client.get("/api/channels").status_code == 401  # token antigo invalidado
    as_(client, new)
    assert client.get("/api/channels").status_code == 200
    assert old != f"Bearer {new}"
    assert client.post("/api/auth/password", json={"current": "x", "new": "abcd1"}).status_code == 401


def test_legacy_director_sets_password_on_first_access(client):
    from app.repositories import DirectorRepo

    gen = client.app.dependency_overrides
    session = next(next(iter(gen.values()))())
    d = DirectorRepo(session).create(name="Antigo", slot=2)
    session.commit()
    did = d.id
    session.close()
    assert client.get("/api/directors").json()[1]["has_password"] is False
    r = client.post("/api/auth/login", json={"director_id": did, "password": "qualquer"})
    assert r.status_code == 409 and "não tem senha" in r.json()["detail"]
    r = client.post("/api/auth/setup", json={"director_id": did, "password": "minha-senha"})
    assert r.status_code == 200 and r.json()["token"]
    assert client.post("/api/auth/setup", json={"director_id": did, "password": "roubar"}).status_code == 409


def test_profile_only_self_and_appearance(client):
    a_id, _tok_a, b_id, _tok_b = setup_two(client)
    assert client.patch(f"/api/directors/{b_id}", json={"name": "Hack"}).status_code == 403
    assert client.delete(f"/api/directors/{b_id}").status_code == 403
    r = client.patch(f"/api/directors/{a_id}", json={"appearance": {"hair": "afro", "hair_color": "#123456", "lixo": "x"}})
    assert r.status_code == 200 and r.json()["appearance"] == {"hair": "afro", "hair_color": "#123456"}
    assert client.patch(f"/api/directors/{a_id}", json={"appearance": {"hair": "<script>"}}).status_code == 422
    b = next(d for d in client.get("/api/directors").json() if d["id"] == b_id)
    assert b["appearance"]["body"] == "f"


def test_channel_responsible_and_assignment(client):
    a_id, tok_a, b_id, tok_b = setup_two(client)
    ch = client.post("/api/channels", json={"name": "Time A", "platforms": [{"platform": "youtube"}]}).json()
    assert ch["director_id"] == a_id and ch["can_edit"] is True
    mine = client.post("/api/items", json={"channel_id": ch["id"], "title": "Do A"}).json()
    for_b = client.post("/api/items", json={"channel_id": ch["id"], "title": "Para B", "director_id": b_id}).json()
    task_b = client.post("/api/tasks", json={"title": "Tarefa B", "channel_id": ch["id"], "director_id": b_id}).json()
    assert task_b["created_by"] == a_id

    as_(client, tok_b)
    # visualização liberada
    assert client.get(f"/api/channels/{ch['id']}").json()["can_edit"] is False
    ov = client.get(f"/api/channels/{ch['id']}/overview").json()
    flags = {i["title"]: i["can_edit"] for b in [*ov["platforms"], ov["general"]] for i in b["items"]}
    assert flags == {"Do A": False, "Para B": True}
    # time e itens do A: bloqueado
    assert client.patch(f"/api/channels/{ch['id']}", json={"name": "Meu"}).status_code == 403
    r = client.post("/api/items", json={"channel_id": ch["id"], "title": "Intruso"})
    assert r.status_code == 403 and "Teste" in r.json()["detail"]
    assert client.post(f"/api/items/{mine['id']}/advance").status_code == 403
    assert client.post(f"/api/channels/{ch['id']}/platforms", json={"platform": "tiktok"}).status_code == 403
    # item atribuído ao B: pode trabalhar, não pode reatribuir nem excluir
    assert client.post(f"/api/items/{for_b['id']}/advance").json()["xp_awarded"] > 0
    assert client.patch(f"/api/items/{for_b['id']}", json={"title": "Renomeado"}).status_code == 200
    assert client.patch(f"/api/items/{for_b['id']}", json={"director_id": None}).status_code == 403
    assert client.delete(f"/api/items/{for_b['id']}").status_code == 403
    # tarefa atribuída: conclui, mas não exclui
    assert client.post(f"/api/tasks/{task_b['id']}/complete").json()["xp_awarded"] > 0
    assert client.delete(f"/api/tasks/{task_b['id']}").status_code == 403
    # dinheiro, Foto do Dia e agentes do time do A
    fin = {"date": date.today().isoformat(), "kind": "income", "amount": 10, "channel_id": ch["id"]}
    assert client.post("/api/finance/entries", json=fin).status_code == 403
    assert client.post("/api/snapshots", json={"date": date.today().isoformat(), "channel_id": ch["id"],
                                               "values": {"views": 1}}).status_code == 403
    assert client.post("/api/agents", json={"name": "Bot", "channel_id": ch["id"]}).status_code == 403
    # o que é dele / geral: liberado
    own = client.post("/api/channels", json={"name": "Time B"}).json()
    assert own["director_id"] == b_id
    assert client.post("/api/finance/entries", json={**fin, "channel_id": None}).status_code == 201
    note = client.post("/api/notes", json={"module": "ops", "content": "da Bia"}).json()

    as_(client, tok_a)
    assert client.delete(f"/api/notes/{note['id']}").status_code == 403
    assert client.patch(f"/api/channels/{own['id']}", json={"name": "x"}).status_code == 403
    assert client.delete(f"/api/items/{for_b['id']}").status_code == 204  # o responsável pode


def test_agents_owner_and_duplicate(client):
    a_id, _tok_a, b_id, tok_b = setup_two(client)
    ag = client.post("/api/agents/from-template", json={"template": "kpi_report"}).json()
    assert ag["director_id"] == a_id and ag["can_edit"]
    as_(client, tok_b)
    assert client.get(f"/api/agents/{ag['id']}").json()["can_edit"] is False
    assert client.post(f"/api/agents/{ag['id']}/run", json={}).status_code == 403
    assert client.patch(f"/api/agents/{ag['id']}", json={"name": "x"}).status_code == 403
    copy = client.post(f"/api/agents/{ag['id']}/duplicate").json()
    assert copy["director_id"] == b_id and copy["can_edit"]
    assert client.post(f"/api/agents/{copy['id']}/run", json={}).json()["status"] == "success"
    login_as(client, a_id)
