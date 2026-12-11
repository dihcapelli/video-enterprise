"""Correções da auditoria de 11/12/2026 (RELATORIO_AUDITORIA_COMPLETA.md). Um teste por problema."""
import socket

import pytest
from app.services import auth, netguard
from app.services.errors import Invalid


def mk_team(client, name="Time Auditoria"):
    return client.post("/api/channels", json={"name": name}).json()


# B-01 / B-02 ---------------------------------------------------------------------------------------
def test_format_null_from_empty_select_is_accepted(client):
    """A caixa "— do canal —" chega como null: item e ideia são criados com o formato do canal."""
    ch = mk_team(client)
    r = client.post("/api/items", json={"channel_id": ch["id"], "title": "Vídeo", "format": None})
    assert r.status_code == 201 and r.json()["format"] == ""
    r = client.post("/api/ideas", json={"title": "Ideia", "format": None})
    assert r.status_code == 201 and r.json()["format"] == ""
    assert client.post("/api/items", json={"channel_id": ch["id"], "title": "x", "format": "vertical"}).status_code == 422


# B-04 ----------------------------------------------------------------------------------------------
def _fake_dns(monkeypatch, ip):
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **k: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, 80))])


@pytest.mark.parametrize("ip", ["127.0.0.1", "10.1.2.3", "192.168.0.10", "172.16.5.5"])
def test_webhook_blocks_internal_addresses(monkeypatch, ip):
    monkeypatch.delenv("WEBHOOK_ALLOW_PRIVATE", raising=False)
    _fake_dns(monkeypatch, ip)
    with pytest.raises(Invalid, match="WEBHOOK_ALLOW_PRIVATE"):
        netguard.check_url("http://n8n.interno/webhook")
    monkeypatch.setenv("WEBHOOK_ALLOW_PRIVATE", "1")
    netguard.check_url("http://n8n.interno/webhook")  # instalação local liberada


def test_webhook_always_blocks_cloud_metadata_and_allows_public(monkeypatch):
    monkeypatch.setenv("WEBHOOK_ALLOW_PRIVATE", "1")
    _fake_dns(monkeypatch, "169.254.169.254")
    with pytest.raises(Invalid, match="nuvem"):
        netguard.check_url("http://metadata/latest")
    _fake_dns(monkeypatch, "93.184.216.34")
    netguard.check_url("https://hooks.exemplo.com/x")
    with pytest.raises(Invalid):
        netguard.check_url("ftp://exemplo.com/x")


def test_webhook_redirect_to_internal_is_blocked(monkeypatch):
    monkeypatch.delenv("WEBHOOK_ALLOW_PRIVATE", raising=False)
    _fake_dns(monkeypatch, "127.0.0.1")
    h = netguard._SafeRedirect()
    with pytest.raises(Invalid):
        h.redirect_request(None, None, 302, "Found", {}, "http://localhost/admin")


# B-05 ----------------------------------------------------------------------------------------------
def test_login_locks_room_for_15_minutes(client, monkeypatch):
    auth._failures.clear()
    d_id = client.get("/api/me").json()["director"]["id"]
    for _ in range(5):
        assert client.post("/api/auth/login", json={"director_id": d_id, "password": "errada"}).status_code == 401
    r = client.post("/api/auth/login", json={"director_id": d_id, "password": "errada"})
    assert r.status_code == 429 and "15 min" in r.json()["detail"]
    # passou 1 minuto: continua trancada (antes liberava)
    real = auth.time.time
    monkeypatch.setattr(auth.time, "time", lambda: real() + 61)
    assert client.post("/api/auth/login", json={"director_id": d_id, "password": "errada"}).status_code == 429
    # passados 15 minutos do último erro: libera
    monkeypatch.setattr(auth.time, "time", lambda: real() + 15 * 60 + 5)
    assert client.post("/api/auth/login", json={"director_id": d_id, "password": "errada"}).status_code == 401
    auth._failures.clear()


# B-06 ----------------------------------------------------------------------------------------------
def test_security_headers(client):
    r = client.get("/api/health")
    assert r.headers["x-content-type-options"] == "nosniff" and r.headers["x-frame-options"] == "DENY"
    assert r.headers["referrer-policy"] == "same-origin"
    assert "script-src 'self'" in r.headers["content-security-policy"] and "frame-ancestors 'none'" in r.headers["content-security-policy"]
    assert "strict-transport-security" not in r.headers
    assert "strict-transport-security" in client.get("/api/health", headers={"x-forwarded-proto": "https"}).headers
    assert "content-security-policy" not in client.get("/api/docs").headers  # Swagger usa scripts de CDN


# B-09 / B-11 / B-12 --------------------------------------------------------------------------------
def test_currency_iso_code(client):
    assert client.patch("/api/settings", json={"currency": "XXXXX"}).status_code == 422
    assert client.patch("/api/settings", json={"currency": "R$"}).status_code == 422
    assert client.patch("/api/settings", json={"currency": "usd"}).json()["currency"] == "USD"
    client.patch("/api/settings", json={"currency": "BRL"})


def test_crm_links_and_email(client):
    ok = client.post("/api/enterprise/companies", json={"name": "Acme", "website": "acme.com.br"})
    assert ok.status_code == 201 and ok.json()["website"] == "acme.com.br"
    assert client.post("/api/enterprise/companies", json={"name": "X", "website": "javascript:alert(1)"}).status_code == 422
    assert client.post("/api/enterprise/companies", json={"name": "X", "website": "data:text/html,oi"}).status_code == 422
    cid = ok.json()["id"]
    assert client.post(f"/api/enterprise/companies/{cid}/contacts", json={"name": "A", "email": "nao-e-email"}).status_code == 422
    assert client.post(f"/api/enterprise/companies/{cid}/contacts", json={"name": "A", "linkedin": "javascript:x"}).status_code == 422
    c = client.post(f"/api/enterprise/companies/{cid}/contacts", json={"name": "A", "email": "a@acme.com", "linkedin": "linkedin.com/in/a"})
    assert c.status_code == 201
    assert client.patch(f"/api/enterprise/contacts/{c.json()['id']}", json={"email": "ruim"}).status_code == 422
    assert client.patch(f"/api/enterprise/companies/{cid}", json={"website": "javascript:x"}).status_code == 422


def test_http_codes(client):
    assert client.get("/api/results/99999").status_code == 404
    r = client.post("/api/radar/searches", json={"kind": "rapido", "category": "historia", "estimate_only": True})
    assert r.status_code == 200 and r.json()["units"] == 366
    assert client.get("/api/radar/searches").json()["items"] == []
