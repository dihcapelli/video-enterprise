"""Enterprise (CRM comercial): empresas, contatos, organograma e permissões."""
from conftest import PASSWORD, login_as


def second_director(client, name="Bia"):
    """Cria um segundo diretor sem trocar de sessão. Retorna (id, token)."""
    d = client.post("/api/directors", json={"name": name, "password": PASSWORD}).json()
    token = client.post("/api/auth/login", json={"director_id": d["id"], "password": PASSWORD}).json()["token"]
    return d["id"], token


def switch(client, token):
    client.headers["Authorization"] = f"Bearer {token}"


def mk_company(client, name="Acme Consultoria", **kw):
    r = client.post("/api/enterprise/companies", json={"name": name, **kw})
    assert r.status_code == 201, r.text
    return r.json()


def mk_contact(client, company_id, name, **kw):
    r = client.post(f"/api/enterprise/companies/{company_id}/contacts", json={"name": name, **kw})
    assert r.status_code == 201, r.text
    return r.json()


def test_crm_requires_login(client):
    client.headers.pop("Authorization")
    for path in ("/api/enterprise/companies", "/api/enterprise/summary"):
        assert client.get(path).status_code == 401, path
    assert client.post("/api/enterprise/companies", json={"name": "X"}).status_code == 401


def test_company_crud_defaults_and_filters(client):
    me = client.get("/api/me").json()["director"]["id"]
    c = mk_company(client, segment="Indústria", size="medium", city="Curitiba", state="pr",
                   priority="A", tags="Alvo, indicação ,alvo")
    assert c["status"] == "target" and c["director_id"] == me and c["can_edit"] is True
    assert c["state"] == "PR" and c["tags"] == ["alvo", "indicação"]
    mk_company(client, "Beta Varejo", segment="Varejo", priority="C", status="client")
    mk_company(client, "Gama Indústria", segment="indústria", priority="B")

    names = lambda **p: [x["name"] for x in client.get("/api/enterprise/companies", params=p).json()]  # noqa: E731
    assert names() == ["Acme Consultoria", "Gama Indústria", "Beta Varejo"]  # prioridade A, B, C
    assert names(status="client") == ["Beta Varejo"]
    assert names(segment="INDÚSTRIA") == ["Acme Consultoria", "Gama Indústria"]
    assert names(tag="Alvo") == ["Acme Consultoria"]
    assert names(q="var") == ["Beta Varejo"]
    assert names(q="%") == []  # curinga não vaza para o LIKE

    r = client.patch(f"/api/enterprise/companies/{c['id']}", json={"status": "prospect", "tags": ["x"]})
    assert r.status_code == 200 and r.json()["status"] == "prospect" and r.json()["tags"] == ["x"]
    assert client.patch(f"/api/enterprise/companies/{c['id']}", json={"name": ""}).status_code == 422
    assert client.patch(f"/api/enterprise/companies/{c['id']}", json={"status": "voando"}).status_code == 422
    assert client.get("/api/enterprise/companies/999").status_code == 404
    assert client.delete(f"/api/enterprise/companies/{c['id']}").status_code == 204
    assert client.get(f"/api/enterprise/companies/{c['id']}").status_code == 404


def test_duplicate_company_same_name_and_city(client):
    mk_company(client, "Acme", city="Recife")
    r = client.post("/api/enterprise/companies", json={"name": " acme ", "city": "recife"})
    assert r.status_code == 409 and "Já existe" in r.json()["detail"]
    other = mk_company(client, "Acme", city="Salvador")  # outra filial: permitido
    r = client.patch(f"/api/enterprise/companies/{other['id']}", json={"city": "Recife"})
    assert r.status_code == 409
    assert client.patch(f"/api/enterprise/companies/{other['id']}", json={"notes": "ok"}).status_code == 200


def test_org_chart_tree_and_rules(client):
    co = mk_company(client)
    cid = co["id"]
    ceo = mk_contact(client, cid, "Carla CEO", job_title="CEO", role_in_deal="decisor", relationship="quente")
    cfo = mk_contact(client, cid, "Davi CFO", reports_to_id=ceo["id"])
    cto = mk_contact(client, cid, "Eva CTO", reports_to_id=ceo["id"])
    analyst = mk_contact(client, cid, "Fábio Analista", reports_to_id=cfo["id"])
    mk_contact(client, cid, "Gil Consultor externo")  # sem chefe: também fica no topo

    tree = client.get(f"/api/enterprise/companies/{cid}/orgchart").json()
    assert [n["name"] for n in tree] == ["Carla CEO", "Gil Consultor externo"]
    assert [n["name"] for n in tree[0]["children"]] == ["Davi CFO", "Eva CTO"]
    assert tree[0]["children"][0]["children"][0]["name"] == "Fábio Analista"
    assert tree[0]["role_in_deal"] == "decisor"

    # ciclo, chefe de si mesmo e chefe de outra empresa são recusados
    r = client.patch(f"/api/enterprise/contacts/{ceo['id']}", json={"reports_to_id": analyst["id"]})
    assert r.status_code == 422 and "ciclo" in r.json()["detail"]
    r = client.patch(f"/api/enterprise/contacts/{cto['id']}", json={"reports_to_id": cto["id"]})
    assert r.status_code == 422
    outra = mk_company(client, "Outra SA")
    estranho = mk_contact(client, outra["id"], "Hugo")
    r = client.patch(f"/api/enterprise/contacts/{cto['id']}", json={"reports_to_id": estranho["id"]})
    assert r.status_code == 422 and "mesma empresa" in r.json()["detail"]
    assert client.post(f"/api/enterprise/companies/{cid}/contacts",
                       json={"name": "Z", "reports_to_id": 9999}).status_code == 422

    # mover o CTO para baixo do CFO funciona; tirar o chefe (null) volta ao topo
    assert client.patch(f"/api/enterprise/contacts/{cto['id']}", json={"reports_to_id": cfo["id"]}).status_code == 200
    assert client.patch(f"/api/enterprise/contacts/{cto['id']}", json={"reports_to_id": None}).status_code == 200
    tree = client.get(f"/api/enterprise/companies/{cid}/orgchart").json()
    assert "Eva CTO" in [n["name"] for n in tree]

    # apagar o CFO deixa o analista no topo; apagar a empresa leva os contatos
    assert client.delete(f"/api/enterprise/contacts/{cfo['id']}").status_code == 204
    tree = client.get(f"/api/enterprise/companies/{cid}/orgchart").json()
    assert "Fábio Analista" in [n["name"] for n in tree]
    assert client.delete(f"/api/enterprise/companies/{cid}").status_code == 204
    assert client.get(f"/api/enterprise/companies/{cid}/contacts").status_code == 404


def test_contact_validation(client):
    cid = mk_company(client)["id"]
    assert client.post(f"/api/enterprise/companies/{cid}/contacts", json={"name": ""}).status_code == 422
    assert client.post(f"/api/enterprise/companies/{cid}/contacts",
                       json={"name": "A", "role_in_deal": "rei"}).status_code == 422
    c = mk_contact(client, cid, "  Ana  ", last_contact_at="2026-12-01", email="ana@acme.com")
    assert c["name"] == "Ana" and c["last_contact_at"] == "2026-12-01" and c["relationship"] == "frio"
    assert client.patch(f"/api/enterprise/contacts/{c['id']}", json={"name": " "}).status_code == 422
    assert client.get(f"/api/enterprise/companies/{cid}").json()["contacts_count"] == 1


def test_only_the_responsible_director_edits(client):
    a_token = client.headers["Authorization"][7:]
    b_id, b_token = second_director(client)
    co = mk_company(client)  # responsável: diretor A
    contact = mk_contact(client, co["id"], "Carla")

    switch(client, b_token)
    seen = client.get("/api/enterprise/companies").json()[0]
    assert seen["can_edit"] is False  # qualquer diretor vê tudo
    assert client.get(f"/api/enterprise/companies/{co['id']}/contacts").json()[0]["can_edit"] is False
    for method, url, body in (
        ("patch", f"/api/enterprise/companies/{co['id']}", {"notes": "invasão"}),
        ("delete", f"/api/enterprise/companies/{co['id']}", None),
        ("post", f"/api/enterprise/companies/{co['id']}/contacts", {"name": "X"}),
        ("patch", f"/api/enterprise/contacts/{contact['id']}", {"name": "Y"}),
        ("delete", f"/api/enterprise/contacts/{contact['id']}", None),
    ):
        r = getattr(client, method)(url, **({"json": body} if body is not None else {}))
        assert r.status_code == 403, (method, url, r.text)
        assert "responsável" in r.json()["detail"]

    # B cria a própria empresa e A só a enxerga
    b_co = mk_company(client, "Empresa da Bia")
    assert b_co["director_id"] == b_id
    switch(client, a_token)
    assert client.patch(f"/api/enterprise/companies/{b_co['id']}", json={"notes": "x"}).status_code == 403

    # A pode passar a empresa para B (só o responsável reatribui), mas não para um diretor que não existe
    assert client.patch(f"/api/enterprise/companies/{co['id']}", json={"director_id": 9999}).status_code == 422
    r = client.patch(f"/api/enterprise/companies/{co['id']}", json={"director_id": b_id})
    assert r.status_code == 200 and r.json()["director_id"] == b_id and r.json()["can_edit"] is False
    assert client.patch(f"/api/enterprise/companies/{co['id']}", json={"notes": "depois"}).status_code == 403


def test_company_without_owner_can_be_claimed(client):
    co = mk_company(client)
    # sem responsável (ex.: o diretor anterior saiu): qualquer diretor edita e assume
    from app.models import CrmCompany

    session = next(next(iter(client.app.dependency_overrides.values()))())
    session.get(CrmCompany, co["id"]).director_id = None
    session.commit()
    me = client.get("/api/me").json()["director"]["id"]
    r = client.patch(f"/api/enterprise/companies/{co['id']}", json={"notes": "assumi"})
    assert r.status_code == 200 and r.json()["director_id"] == me


def test_summary(client):
    empty = client.get("/api/enterprise/summary").json()
    assert empty["companies"] == 0 and empty["by_status"]["target"] == 0 and empty["without_contacts"] == []
    a = mk_company(client, "Alfa", segment="Saúde", priority="A")
    mk_company(client, "Beta", segment="Saúde", status="client")
    mk_company(client, "Gama", segment="Varejo")
    mk_contact(client, a["id"], "Ana")
    s = client.get("/api/enterprise/summary").json()
    assert s["companies"] == 3 and s["contacts"] == 1
    assert s["by_status"] == {"target": 2, "prospect": 0, "client": 1, "inactive": 0}
    assert s["by_priority"] == {"A": 1, "B": 2, "C": 0}
    assert s["top_segments"][0] == {"segment": "Saúde", "count": 2}
    # só quem está em prospecção e não tem contato: Gama (Alfa tem a Ana, Beta já é cliente)
    assert [c["name"] for c in s["without_contacts"]] == ["Gama"] and s["without_contacts_total"] == 1
    assert s["recent"][0]["name"] == "Gama"


def test_directors_leaving_keeps_companies(client):
    """Se o diretor responsável é excluído, a empresa continua e fica sem responsável."""
    b_id, b_token = second_director(client)
    a_token = client.headers["Authorization"][7:]
    switch(client, b_token)
    co = mk_company(client, "Da Bia")
    assert client.delete(f"/api/directors/{b_id}").status_code == 204
    switch(client, a_token)
    got = client.get(f"/api/enterprise/companies/{co['id']}").json()
    assert got["director_id"] is None and got["can_edit"] is True
    login_as(client, client.get("/api/me").json()["director"]["id"])
