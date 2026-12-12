"""Avisos no celular (web push): inscrição, preferências, envio com serviço falso."""
import json

import pytest
from test_auth_permissions import as_, setup_two

from app.services import push as push_svc

EP = "https://fcm.googleapis.com/fcm/send/"


@pytest.fixture()
def fake_push(monkeypatch):
    sent: list[tuple[str, dict]] = []
    state = {"gone": set(), "fail": set()}

    def sender(info, data):
        ep = info["endpoint"]
        if ep in state["gone"]:
            raise push_svc.Gone("410")
        if ep in state["fail"]:
            raise RuntimeError("HTTP 500")
        sent.append((ep, json.loads(data)))

    monkeypatch.setattr(push_svc, "sender", sender)
    monkeypatch.setattr(push_svc, "runner", lambda fn: fn())  # sem thread nos testes
    monkeypatch.setenv("VAPID_PUBLIC_KEY", "BPub")
    monkeypatch.setenv("VAPID_PRIVATE_KEY", "priv")
    return sent, state


def sub(client, name, device="Android · Chrome"):
    return client.post("/api/push/subscribe", json={"endpoint": EP + name, "keys": {"p256dh": "k" * 20, "auth": "a" * 10},
                                                     "device": device})


def test_status_without_keys(client, monkeypatch):
    monkeypatch.delenv("VAPID_PUBLIC_KEY", raising=False)
    monkeypatch.delenv("VAPID_PRIVATE_KEY", raising=False)
    st = client.get("/api/push").json()
    assert st["configured"] is False and st["devices"] == []
    t = {x["key"]: x for x in st["types"]}
    assert t["direct_message"]["push"] and t["item_assigned"]["push"] and t["video_highlight"]["push"]
    assert not t["item_updated"]["push"] and not t["snapshot_saved"]["push"] and not t["item_created"]["push"]
    assert client.post("/api/push/test").status_code == 422


def test_subscribe_send_and_cleanup(client, fake_push):
    sent, state = fake_push
    _, tok_a, b_id, tok_b = setup_two(client)
    as_(client, tok_b)
    assert sub(client, "bia-cel").status_code == 201
    assert sub(client, "bia-cel", "Android · Chrome (novo)").status_code == 201  # mesmo aparelho: atualiza
    assert sub(client, "bia-pc", "Windows · Edge").status_code == 201
    assert client.post("/api/push/subscribe", json={"endpoint": "http://x", "keys": {"p256dh": "k", "auth": "a"}}).status_code == 422
    devs = client.get("/api/push").json()["devices"]
    assert [d["device"] for d in devs] == ["Android · Chrome (novo)", "Windows · Edge"]

    # mensagem direta (ligada no celular por padrão) chega nos 2 aparelhos e abre o correio
    as_(client, tok_a)
    client.post("/api/notifications/send", json={"to_id": b_id, "text": "Bora gravar?"})
    assert sorted(ep for ep, _ in sent) == [EP + "bia-cel", EP + "bia-pc"]
    assert sent[0][1]["title"] == "Teste: Bora gravar?" and sent[0][1]["link"] == "#/mail"

    # tipo desligado no celular por padrão (item criado) não vai; quem fez a ação não recebe
    sent.clear()
    ch = client.post("/api/channels", json={"name": "Time A"}).json()
    client.put(f"/api/channels/{ch['id']}/collaborators", json={"director_ids": [b_id]})  # collab_added: padrão off no celular
    assert sent == []
    it = client.post("/api/items", json={"channel_id": ch["id"], "title": "Vídeo 1"}).json()
    assert sent == []
    client.post(f"/api/items/{it['id']}/comments", json={"text": "Olha o roteiro"})
    assert {ep for ep, d in sent} == {EP + "bia-cel", EP + "bia-pc"}
    assert sent[0][1]["link"].startswith("#/")

    # Bia desliga comentário no celular; e desliga mensagem direta no Correio (vale para o celular também)
    sent.clear()
    as_(client, tok_b)
    client.put("/api/push/prefs", json={"prefs": {"item_comment": False, "item_created": True}})
    client.put("/api/notifications/prefs", json={"prefs": {"direct_message": False}})
    t = {x["key"]: x for x in client.get("/api/push").json()["types"]}
    assert not t["item_comment"]["push"] and t["item_created"]["push"] and not t["direct_message"]["mail"]
    as_(client, tok_a)
    client.post(f"/api/items/{it['id']}/comments", json={"text": "De novo"})
    client.post("/api/notifications/send", json={"to_id": b_id, "text": "oi"})
    assert sent == []
    client.post("/api/items", json={"channel_id": ch["id"], "title": "Vídeo 2"})
    assert len(sent) == 2

    # aparelho trocado (410) some sozinho; erro 500 só conta falha
    sent.clear()
    state["gone"].add(EP + "bia-pc")
    state["fail"].add(EP + "bia-cel")
    as_(client, tok_b)
    r = client.post("/api/push/test").json()
    assert r == {"sent": 0, "failed": 1, "removed": 1}
    devs = client.get("/api/push").json()["devices"]
    assert len(devs) == 1 and devs[0]["failures"] == 1 and "500" in devs[0]["last_error"]
    state["fail"].clear()
    assert client.post("/api/push/test").json()["sent"] == 1
    d = client.get("/api/push").json()["devices"][0]
    assert d["failures"] == 0 and d["last_sent_at"]

    # só o dono apaga o aparelho
    as_(client, tok_a)
    assert client.delete(f"/api/push/devices/{d['id']}").status_code == 404
    as_(client, tok_b)
    assert client.delete(f"/api/push/devices/{d['id']}").status_code == 204
    assert client.get("/api/push").json()["devices"] == []
    assert client.post("/api/push/test").status_code == 422


def test_unsubscribe_by_endpoint_and_other_director_takes_device(client, fake_push):
    _, tok_a, _, tok_b = setup_two(client)
    as_(client, tok_b)
    sub(client, "celular-da-casa")
    as_(client, tok_a)  # outro diretor entra no mesmo celular e ativa: o aparelho passa para ele
    sub(client, "celular-da-casa")
    assert len(client.get("/api/push").json()["devices"]) == 1
    as_(client, tok_b)
    assert client.get("/api/push").json()["devices"] == []
    as_(client, tok_a)
    assert client.post("/api/push/unsubscribe", json={"endpoint": EP + "celular-da-casa"}).status_code == 204
    assert client.get("/api/push").json()["devices"] == []


def test_vapid_key_script_makes_valid_keys():
    import base64
    import importlib.util
    from pathlib import Path

    spec = importlib.util.spec_from_file_location("g", Path(__file__).resolve().parents[2] / "tools" / "gerar_chaves_push.py")
    g = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(g)
    pub, priv = g.gerar()
    raw = base64.urlsafe_b64decode(pub + "==")
    assert len(raw) == 65 and raw[0] == 4  # ponto P-256 não comprimido (applicationServerKey)
    assert len(base64.urlsafe_b64decode(priv + "=")) == 32
