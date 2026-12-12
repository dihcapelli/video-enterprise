"""Radar de Nichos (fase 2): subnichos, nome pela IA (automático e manual), Radar Profundo e ideia do subnicho."""
import json

from test_radar import fake  # noqa: F401  (fixture)

from app.models import RadarChannel, RadarSearch, RadarVideo
from app.services import radar
from app.services import radar_niches as rn


def v(i, ch, title, views=1000, ratio=5.0):
    return {"id": i, "youtube_id": f"y{i}", "channel": ch, "title": title, "views": views, "ratio": ratio}


# ---------------------------------------------------------------- contas (as mesmas do hub)
def test_groups_videos_from_different_channels():
    vs = [
        v("1", "A", "O que tem dentro de um buraco negro?", 5000, 8), v("2", "B", "Buraco negro engoliu uma estrela", 3000, 6),
        v("3", "C", "E se a Terra caísse num buraco negro", 2000, 4),
        v("3b", "H", "Não existe ninguém igual", 10), v("3c", "I", "Ninguém sabe, não conte", 10), v("3d", "J", "Não acredito: ninguém viu", 10),
        v("4", "A", "A cidade perdida da Amazônia", 900), v("5", "B", "Cidade perdida encontrada no deserto", 800),
        v("6", "D", "A cidade perdida que ninguém visita", 700), v("7", "D", "Receita de bolo de cenoura", 100),
        v("8", "E", "Como trocar o pneu", 100), v("9", "F", "Vulcão em erupção na Islândia", 100), v("10", "G", "Gatos engraçados", 100),
        *[v(f"x{i}", f"X{i}", f"Assunto aleatório número {i} sobre tema {i}", 10) for i in range(12)],
    ]
    ns = rn.group(vs)
    names = [n["name"] for n in ns]
    assert "buraco negro" in names and "cidade perdida" in names, names
    assert not any(n in ("não", "ninguém") for n in names)
    bn = next(n for n in ns if n["name"] == "buraco negro")
    assert bn["channels"] == ["A", "B", "C"] and bn["videos"] == 3 and bn["views"] == 10000 and bn["ratio_avg"] == 6.0
    assert bn["examples"][0]["id"] == "1"
    every = [e["id"] for n in ns for e in n["examples"]]
    assert len(every) == len(set(every))  # cada vídeo num grupo só


def test_single_channel_and_theme_terms_are_not_niches():
    assert rn.group([v(str(i), "A", f"Minecraft hardcore dia {i}") for i in range(3)]) == []
    everything = [v(str(i), f"C{i}", f"História do Brasil parte {i}") for i in range(10)]
    assert not any(n["name"] == "história" for n in rn.group(everything))
    roma = [v("1", "A", "Documentário sobre Roma antiga"), v("2", "B", "Roma antiga explicada"), v("3", "C", "A queda de Roma antiga"),
            *[v(f"x{i}", f"X{i}", f"outro assunto {i} qualquer {i}") for i in range(20)]]
    assert any(n["name"] == "roma antiga" for n in rn.group(roma))
    assert not any("roma" in n["name"] for n in rn.group(roma, exclude=["roma antiga"]))


def test_derived_terms_for_the_second_round():
    t = rn.derived_terms(["Buracos negros explicados", "O mistério dos buracos negros", "Vulcões submarinos",
                          "Vulcões submarinos gigantes", "história do universo", "história do universo"], ["história do universo"], 3)
    assert t[:2] == ["buracos negros", "vulcões submarinos"] and "história universo" not in t


# ---------------------------------------------------------------- banco + telas
def seed(client):
    """Pesquisa concluída com 4 canais: 3 repetem "cidade perdida", 3 repetem "buraco negro"."""
    from app.db import get_session

    gen = client.app.dependency_overrides[get_session]()
    db = next(gen)
    s = RadarSearch(kind="rapido", country="BR", language="pt", category="historia", status="concluida", step="fim")
    db.add(s)
    db.flush()
    chans = []
    for i in range(4):
        c = RadarChannel(youtube_id=f"UCc{i:021d}", title=f"Canal {i}", language="pt")
        db.add(c)
        db.flush()
        chans.append(c.id)
    titles = [(0, "A cidade perdida da Amazônia", 9000, 12.0), (1, "Cidade perdida no deserto do Saara", 5000, 6.0),
              (2, "A cidade perdida que ninguém visita", 4000, 3.0), (0, "O buraco negro que engoliu tudo", 3000, 2.0),
              (1, "Dentro de um buraco negro", 2000, 1.5), (3, "E se caísse num buraco negro?", 1000, 1.0),
              (3, "O jogo que você precisa jogar", 99999, 50.0)]  # games: categoria fora do tema
    for k, (c, t, views, ratio) in enumerate(titles):
        db.add(RadarVideo(youtube_id=f"vid{k:08d}", channel_id=chans[c], title=t, views=views, ratio=ratio,
                          category="20" if "jogo" in t else "27"))
    for k in range(14):
        db.add(RadarVideo(youtube_id=f"oth{k:08d}", channel_id=chans[k % 4], title=f"Assunto número {k} solto {k}", category="27"))
    s.state = json.dumps({"chosen": chans[:3], "reuse": chans[3:]})
    db.commit()
    sid = s.id
    gen.close()
    return sid


def test_niches_from_search_ai_manual_and_idea(client):
    sid = seed(client)
    assert client.post(f"/api/radar/searches/{sid}/niches").json() == {"niches": 2}
    r = client.get("/api/radar/niches").json()
    by = {n["name"]: n for n in r["items"]}
    assert set(by) == {"cidade perdida", "buraco negro"} and r["markets"] == ["BR-pt"] and r["pending_ai"] == 2
    cp = by["cidade perdida"]
    assert cp["videos"] == 3 and cp["views"] == 18000 and cp["ratio_avg"] == 7.0 and cp["market_name"].startswith("Brasil")
    assert [c["title"] for c in cp["channels"]] == ["Canal 0", "Canal 1", "Canal 2"]
    assert cp["examples"][0]["youtube_id"] == "vid00000000" and cp["ai_name"] == ""
    # agrupar de novo não duplica
    client.post(f"/api/radar/searches/{sid}/niches")
    assert len(client.get("/api/radar/niches").json()["items"]) == 2

    # sem credencial da Anthropic: modo manual
    p = client.post("/api/radar/niches/ai-prompt").json()
    assert p["count"] == 2 and "temas_sugeridos" in p["text"] and "A cidade perdida da Amazônia" in p["text"]
    answer = {"subnichos": [{"id": cp["id"], "nome": "Cidades perdidas e ruínas", "padroes_titulo": ["A CIDADE PERDIDA DE [lugar]"],
                             "temas_sugeridos": ["Petra", "Machu Picchu", "Angkor", "Troia", "Pompeia", "a mais"]},
                            {"id": 99999, "nome": "?"}, {"id": "lixo"}]}
    r = client.post("/api/radar/niches/ai-answer", json={"resposta": "```json\n" + json.dumps(answer) + "\n```"}).json()
    assert r["named"] == 1 and set(r["ignored"]) == {"99999", "lixo"}
    n = next(x for x in client.get("/api/radar/niches").json()["items"] if x["id"] == cp["id"])
    assert n["ai_name"] == "Cidades perdidas e ruínas" and len(n["topics"]) == 5 and n["patterns"] == ["A CIDADE PERDIDA DE [lugar]"]
    assert client.get("/api/radar/niches").json()["pending_ai"] == 1
    assert client.post("/api/radar/niches/ai-answer", json={"resposta": "{}"}).status_code == 422

    # tema sugerido vira ideia do canal, com os vídeos de exemplo como referência
    ch = client.post("/api/channels", json={"name": "Hist", "niche": "história"}).json()
    i = client.post(f"/api/radar/niches/{cp['id']}/idea", json={"topic": "Petra", "channel_id": ch["id"]}).json()
    assert i["title"] == "Petra" and i["channel_id"] == ch["id"] and len(i["refs"]) == 3
    assert "Cidades perdidas e ruínas" in i["notes"] and "7,0×" in i["notes"] and "A CIDADE PERDIDA" in i["notes"]

    # esconder tira da lista (e da fila da IA)
    bn = by["buraco negro"]
    client.patch(f"/api/radar/niches/{bn['id']}", json={"hidden": True})
    r = client.get("/api/radar/niches").json()
    assert [x["name"] for x in r["items"]] == ["cidade perdida"] and r["pending_ai"] == 0 and r["hidden_count"] == 1
    assert client.post("/api/radar/niches/ai-prompt").status_code == 422
    assert [x["name"] for x in client.get("/api/radar/niches", params={"hidden": True}).json()["items"]] == ["buraco negro"]


def test_niches_ai_automatic(client, monkeypatch):
    sid = seed(client)
    client.post(f"/api/radar/searches/{sid}/niches")
    items = client.get("/api/radar/niches").json()["items"]

    class Block:
        type = "tool_use"

        def __init__(self, data):
            self.input = data

    class Resp:
        def __init__(self, data):
            self.content = [Block(data)]

    seen = {}

    def fake_call(cfg, params):
        seen["system"] = params["system"]
        data = json.loads(params["messages"][0]["content"].split("```json\n")[1].split("\n```")[0])
        return Resp({"subnichos": [{"id": x["id"], "nome": f"Nome {x['id']}", "temas_sugeridos": ["a", "b", "c"]}
                                   for x in data["subnichos"]]})

    from app.services import agents

    monkeypatch.setattr(agents, "claude_call", fake_call)
    assert client.post("/api/radar/niches/ai-run").json()["named"] == 2
    assert "entregar" in seen["system"]
    assert all(n["ai_name"].startswith("Nome ") for n in client.get("/api/radar/niches").json()["items"])
    assert len(items) == 2


def test_deep_search_runs_second_round(client, fake):  # noqa: F811
    est = client.post("/api/radar/searches", json={"kind": "profundo", "category": "historia", "estimate_only": True}).json()
    assert est["units"] == 1 + 10 * 101 + 2 + 2 * 60  # 3 termos × 2 páginas + 4 da 2ª rodada; até 60 canais
    assert client.post("/api/radar/searches", json={"kind": "profundo"}).status_code == 422  # precisa de categoria
    r = client.post("/api/radar/searches", json={"kind": "profundo", "category": "historia", "ai_check": False})
    assert r.status_code == 201, r.text
    s = client.get("/api/radar/searches").json()["items"][0]
    assert s["status"] == "concluida" and s["max_channels"] == 60 and s["pages"] == 2, s
    assert fake.calls.count("search") == 6 + 4
    from app.db import get_session

    gen = client.app.dependency_overrides[get_session]()
    db = next(gen)
    st = json.loads(db.get(RadarSearch, s["id"]).state)
    gen.close()
    assert len(st["derived"]) == 4 and not any("conta" in t for t in st["derived"])  # termo já buscado não volta
    assert "jogo precisa" in st["derived"] or "precisa jogar" in st["derived"]
    # um canal só: sem subnicho (precisa de 2 canais), mas a pesquisa conclui
    assert client.get("/api/radar/niches").json()["items"] == []
    assert radar.estimate("rapido", "historia", "pt") == 366
