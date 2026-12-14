"""Calendário editorial: publicados x planejados, risco, constância e avisos diários."""
from datetime import date, timedelta

from app.services import calendar as cal

TODAY = date(2026, 12, 14)  # segunda-feira


def _session(client):
    from app.db import get_session

    return next(client.app.dependency_overrides[get_session]())


def _setup(client, monkeypatch, ppw=None):
    monkeypatch.setattr(cal, "_today", lambda: TODAY)
    me = client.get("/api/me").json()["director"]["id"]
    ch = client.post("/api/channels", json={"name": "Canal Cal", "director_id": me}).json()
    pf = client.get(f"/api/channels/{ch['id']}/platforms").json()[0]
    if ppw is not None:
        r = client.patch(f"/api/platforms/{pf['id']}", json={"posts_per_week": ppw})
        assert r.status_code == 200 and r.json()["posts_per_week"] == ppw
    return me, ch, pf


def _item(client, ch, pf, title, **extra):
    r = client.post("/api/items", json={"channel_id": ch["id"], "platform_id": pf["id"], "title": title, **extra})
    assert r.status_code == 201, r.text
    return r.json()


def _get(client, start=TODAY - timedelta(days=7), end=TODAY + timedelta(days=20), **q):
    r = client.get("/api/calendar", params={"start": start.isoformat(), "end": end.isoformat(), **q})
    assert r.status_code == 200, r.text
    return r.json()


def test_published_planned_due_and_risk(client, monkeypatch):
    _, ch, pf = _setup(client, monkeypatch)
    pub = _item(client, ch, pf, "Já foi ao ar")
    assert client.patch(f"/api/items/{pub['id']}", json={"published_at": (TODAY - timedelta(days=2)).isoformat(),
                                                         "planned_publish_date": (TODAY - timedelta(days=3)).isoformat()}).status_code == 200
    _item(client, ch, pf, "Amanhã no início", planned_publish_date=(TODAY + timedelta(days=1)).isoformat())
    _item(client, ch, pf, "Daqui a 10 dias", planned_publish_date=(TODAY + timedelta(days=10)).isoformat(),
          due_date=(TODAY + timedelta(days=8)).isoformat())
    _item(client, ch, pf, "Atrasado", planned_publish_date=(TODAY - timedelta(days=1)).isoformat())
    ev = {(e["title"], e["kind"]): e for e in _get(client)["events"]}
    assert ev[("Já foi ao ar", "published")]["date"] == (TODAY - timedelta(days=2)).isoformat()
    assert ("Já foi ao ar", "planned") not in ev  # publicado não aparece mais como planejado
    assert ev[("Amanhã no início", "planned")]["risk"] == "risk"
    assert ev[("Daqui a 10 dias", "planned")]["risk"] == "ok"
    assert ev[("Daqui a 10 dias", "due")]["date"] == (TODAY + timedelta(days=8)).isoformat()
    assert ev[("Atrasado", "planned")]["risk"] == "late"
    assert ev[("Amanhã no início", "planned")]["platform"] and ev[("Amanhã no início", "planned")]["channel"] == "Canal Cal"


def test_filters_and_range_validation(client, monkeypatch):
    _, ch, pf = _setup(client, monkeypatch)
    _item(client, ch, pf, "Do canal", planned_publish_date=TODAY.isoformat())
    assert [e["title"] for e in _get(client, channel_id=ch["id"])["events"]] == ["Do canal"]
    assert _get(client, channel_id=999999)["events"] == []
    r = client.get("/api/calendar", params={"start": "2026-12-10", "end": "2026-12-01"})
    assert r.status_code == 422
    r = client.get("/api/calendar", params={"start": "2026-01-01", "end": "2026-12-31"})
    assert r.status_code == 422


def test_constancy_gaps(client, monkeypatch):
    _, ch, pf = _setup(client, monkeypatch, ppw=2)
    last_week = TODAY - timedelta(days=7)  # semana passada: 1 de 2 publicados = buraco
    a = _item(client, ch, pf, "A")
    client.patch(f"/api/items/{a['id']}", json={"published_at": last_week.isoformat()})
    # esta semana: 1 publicado + 1 planejado = meta atingida
    b = _item(client, ch, pf, "B")
    client.patch(f"/api/items/{b['id']}", json={"published_at": TODAY.isoformat()})
    _item(client, ch, pf, "C", planned_publish_date=(TODAY + timedelta(days=3)).isoformat())
    row = _get(client, start=last_week, end=TODAY + timedelta(days=6))["constancy"][0]
    assert row["target"] == 2 and row["channel"] == "Canal Cal"
    wk = {w["week"]: w for w in row["weeks"]}
    assert wk[last_week.isoformat()]["published"] == 1 and wk[last_week.isoformat()]["gap"] is True
    assert wk[TODAY.isoformat()]["published"] == 1 and wk[TODAY.isoformat()]["planned"] == 1
    assert wk[TODAY.isoformat()]["gap"] is False
    # tirar a meta: 0 = sem meta
    assert client.patch(f"/api/platforms/{pf['id']}", json={"posts_per_week": 0}).json()["posts_per_week"] is None
    assert _get(client)["constancy"] == []


def test_daily_notices_once(client, monkeypatch):
    _, ch, pf = _setup(client, monkeypatch, ppw=2)  # meta 2/semana: avisa após 5 dias sem publicar
    old = _item(client, ch, pf, "Velho")
    client.patch(f"/api/items/{old['id']}", json={"published_at": (TODAY - timedelta(days=6)).isoformat()})
    _item(client, ch, pf, "Sai amanhã", planned_publish_date=(TODAY + timedelta(days=1)).isoformat())
    db = _session(client)
    assert cal.daily_due(db)
    assert cal.run_daily(db, TODAY) == {"idle": 1, "risk": 1}
    assert not cal.daily_due(db)
    # no dia seguinte não repete as mesmas situações
    assert cal.run_daily(db, TODAY + timedelta(days=1)) == {"idle": 0, "risk": 0}
    # o diretor é o dono do time: os avisos chegam a ele (não foi ele quem "fez" a ação)
    titles = [n["title"] for n in client.get("/api/notifications").json()["items"]]
    assert any("Canal Cal" in t and "6 dias sem publicar" in t for t in titles)
    assert any('"Sai amanhã" vai ao ar em' in t for t in titles)


def test_no_idle_notice_inside_target(client, monkeypatch):
    _, ch, pf = _setup(client, monkeypatch, ppw=2)
    it = _item(client, ch, pf, "Recente")
    client.patch(f"/api/items/{it['id']}", json={"published_at": (TODAY - timedelta(days=2)).isoformat()})
    assert cal.run_daily(_session(client), TODAY)["idle"] == 0


def test_assignee_can_plan_and_change_is_reported(client, monkeypatch):
    from conftest import PASSWORD, login_as

    owner, ch, pf = _setup(client, monkeypatch)
    dai = client.post("/api/directors", json={"name": "Daisuke", "password": PASSWORD}).json()["id"]
    it = _item(client, ch, pf, "Item do Daisuke", director_id=dai)
    login_as(client, dai)
    r = client.patch(f"/api/items/{it['id']}", json={"planned_publish_date": (TODAY + timedelta(days=4)).isoformat()})
    assert r.status_code == 200 and r.json()["planned_publish_date"] == (TODAY + timedelta(days=4)).isoformat()
    login_as(client, owner)
    assert any("data de publicação" in (n.get("body") or "") for n in client.get("/api/notifications").json()["items"])


def test_no_idle_notice_for_platform_never_used_without_target(client, monkeypatch):
    _setup(client, monkeypatch)  # sem meta e sem nenhuma publicação
    assert cal.run_daily(_session(client), TODAY + timedelta(days=30))["idle"] == 0
