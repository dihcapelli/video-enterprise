"""Checklist de risco antes de publicar."""
import json

from app.services import settings as settings_svc
from conftest import PASSWORD, login_as


def _item_at_last_stage(client):
    ch = client.post("/api/channels", json={"name": "Canal Check"}).json()
    it = client.post("/api/items", json={"channel_id": ch["id"], "title": "Vídeo checado"}).json()
    cols = client.get(f"/api/channels/{ch['id']}/board").json()["columns"]
    client.post(f"/api/items/{it['id']}/move", json={"stage_id": cols[-1]["stage"]["id"]})
    return ch, it, cols


def _answers(qs, a="ok"):
    return {"answers": [{"q": q, "a": a} for q in qs]}


def test_publish_blocked_until_confirmed(client):
    _, it, _ = _item_at_last_stage(client)
    st = client.get(f"/api/items/{it['id']}/checklist").json()
    assert st["required"] and st["last_stage"] and len(st["questions"]) == len(settings_svc.CHECKLIST_QUESTIONS)
    r = client.post(f"/api/items/{it['id']}/advance")
    assert r.status_code == 409 and r.json()["code"] == "checklist_required"
    # resposta incompleta ou inválida não passa
    bad = _answers(st["questions"][:-1])
    assert client.post(f"/api/items/{it['id']}/checklist", json=bad).status_code == 422
    mixed = _answers(st["questions"])
    mixed["answers"][2]["a"] = "na"  # "não se aplica" vale
    ok = client.post(f"/api/items/{it['id']}/checklist", json=mixed).json()
    assert ok["confirmed"] and ok["confirmation"]["by_name"] == "Teste" and not ok["required"]
    done = client.post(f"/api/items/{it['id']}/advance")
    assert done.status_code == 200 and done.json()["item"]["status"] == "done"
    hist = client.get(f"/api/items/{it['id']}/thread").json()["history"]
    assert hist[1]["action"] == "checklist" and hist[1]["to_stage"].endswith("1 não se aplica")


def test_not_required_before_last_stage(client):
    ch = client.post("/api/channels", json={"name": "Canal X"}).json()
    it = client.post("/api/items", json={"channel_id": ch["id"], "title": "No início"}).json()
    assert client.get(f"/api/items/{it['id']}/checklist").json()["required"] is False
    assert client.post(f"/api/items/{it['id']}/advance").status_code == 200  # etapa do meio: sem checklist
    qs = client.get(f"/api/items/{it['id']}/checklist").json()["questions"]
    assert client.post(f"/api/items/{it['id']}/checklist", json=_answers(qs)).status_code == 409


def test_confirmation_expires_when_item_goes_back(client):
    _, it, cols = _item_at_last_stage(client)
    qs = client.get(f"/api/items/{it['id']}/checklist").json()["questions"]
    client.post(f"/api/items/{it['id']}/checklist", json=_answers(qs))
    client.post(f"/api/items/{it['id']}/back")
    client.post(f"/api/items/{it['id']}/move", json={"stage_id": cols[-1]["stage"]["id"]})
    assert client.get(f"/api/items/{it['id']}/checklist").json()["required"] is True
    assert client.post(f"/api/items/{it['id']}/advance").status_code == 409


def test_turned_off_and_edited_questions(client):
    _, it, _ = _item_at_last_stage(client)
    s = client.patch("/api/settings", json={"checklist_questions": "Pergunta A\n\n  Pergunta B  \n"}).json()
    assert s["checklist_questions"] == "Pergunta A\nPergunta B"
    assert client.get(f"/api/items/{it['id']}/checklist").json()["questions"] == ["Pergunta A", "Pergunta B"]
    # resposta com as perguntas antigas é recusada
    assert client.post(f"/api/items/{it['id']}/checklist", json=_answers(list(settings_svc.CHECKLIST_QUESTIONS))).status_code == 422
    assert client.patch("/api/settings", json={"checklist_questions": "   "}).status_code == 422
    assert client.patch("/api/settings", json={"checklist_questions": "x" * 201}).status_code == 422
    assert client.patch("/api/settings", json={"checklist_on": False}).json()["checklist_on"] is False
    assert client.get(f"/api/items/{it['id']}/checklist").json()["required"] is False
    assert client.post(f"/api/items/{it['id']}/advance").status_code == 200
    # a lista editada continua salva com o checklist desligado
    assert client.get("/api/settings").json()["checklist_questions"] == "Pergunta A\nPergunta B"


def test_ai_hint_from_approved_stage(client):
    from app.db import get_session
    from app.models import StageOutput
    from app.models import now as utcnow

    _, it, _ = _item_at_last_stage(client)
    assert client.get(f"/api/items/{it['id']}/checklist").json()["hint"] == ""
    db = next(client.app.dependency_overrides[get_session]())
    db.add(StageOutput(item_id=it["id"], room="embalagem", status="approved", approved_at=utcnow(),
                       final_json=json.dumps({"declarar_ia": True})))
    db.commit()
    assert "alterado ou sintético" in client.get(f"/api/items/{it['id']}/checklist").json()["hint"]


def test_only_who_works_on_item_confirms(client):
    _, it, _ = _item_at_last_stage(client)
    qs = client.get(f"/api/items/{it['id']}/checklist").json()["questions"]
    other = client.post("/api/directors", json={"name": "Outro", "password": PASSWORD}).json()["id"]
    login_as(client, other)
    assert client.post(f"/api/items/{it['id']}/checklist", json=_answers(qs)).status_code == 403
