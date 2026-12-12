"""Radar de Nichos, fase 2: subnichos.

Ao fim de cada pesquisa, os vídeos dos canais achados são agrupados pelos pares de palavras que se
repetem nos títulos ("buraco negro", "cidade perdida"). Sem IA, só contagem (como no hub-canais):
um par vira subnicho quando aparece em pelo menos 3 vídeos de pelo menos 2 canais e em no máximo 15%
dos vídeos (acima disso é o próprio tema da pesquisa). Cada vídeo entra em um grupo só.

Depois, a IA dá a cada subnicho um nome legível, os padrões de título e 3 temas de vídeo novos. Com
credencial da Anthropic roda sozinha; sem ela, o diretor copia o prompt para o claude.ai e cola a
resposta. Tudo o que vem da IA aparece na tela como sugestão.
"""
from __future__ import annotations

import json
import math
import re
import unicodedata

from sqlalchemy.orm import Session

from ..models import RadarChannel, RadarNiche, RadarSearch, RadarVideo
from ..models import now as utcnow
from ..repositories import ChannelRepo, RadarChannelRepo, RadarNicheRepo, RadarVideoRepo
from .errors import Invalid, NotFound

MAX_NICHES = 12
MAX_AI = 15
MIN_VIDEOS = 3
MIN_CHANNELS = 2


def _strip(w: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", w) if not unicodedata.combining(c))


_EMPTY = (
    "a o os as um uma uns umas de do da dos das no na nos nas em por para com sem e ou que se seu sua seus suas ele ela eles elas isso esse essa este esta "
    "é foi ser ter tem mais muito como quando porque por que já não sim the a an of to in on for and or is are was were be by with at from this that it its "
    "you your we our how what why who when el la los las un una de del en por para con y o que es su sus der die das ein eine und oder ist von zu mit le la les un une des du et ou est il en au aux "
    "il lo la gli le un una di da del della e o è che per con vs x 1 2 3 4 5 10 2024 2025 2026 "
    "não nao ninguém ninguem alguém alguem todo toda todos todas tudo nada sobre depois antes entre até pra pro aqui agora ainda sempre nunca "
    "só mas era são está estão vai vou fez faz fazer quem qual onde meu minha nós vocês você eu lhe hoje ontem cada outro outra "
    "they their he she his her we my me him them but not all one just can will has have had does did more most only also even after "
    "before into out over sin pero muy esto esta este todo nada aos às pelo pela pelos pelas num numa dum duma"
)
EMPTY = {_strip(w) for w in _EMPTY.split()}

# Palavras que aparecem em qualquer nicho e não dizem nada sobre o assunto.
_GENERIC = (
    "shorts short video videos parte part episodio episode new novo nova top melhores melhor best facts fatos curiosidades curiosidade "
    "voce sabia sabia did know you nunca never mundo world incrivel amazing real verdade truth coisas things porque why como how vez "
    "dia day ano year anos years viral trend tiktok react reacao live "
    "vida cidade mundo brasil historia documentario documentario pessoas pessoa homem mulher casa coisa tempo dias final primeiro primeira "
    "maior maiores pior piores grande novo velho verdadeira verdadeiro completo completa explicado explicada entenda conheca descubra "
    "life city people man woman house time first last biggest largest worst great full complete explained documentary story history "
    "ciudad gente documental explicada mesmo mesma estado anos meses horas minutos segundos vez vezes"
)
GENERIC = frozenset(_GENERIC.split())


def tokens(text: str) -> list[str]:
    t = _strip((text or "").lower())
    t = re.sub(r"[^\w\s]|_", " ", t)
    return [w for w in t.split() if len(w) > 2 and w not in EMPTY]


def _words(title: str) -> tuple[list[str], dict[str, str]]:
    orig = [w for w in re.split(r"[^\w]+|_", (title or "").lower()) if w]
    show = {_strip(w): w for w in orig}
    return [c for c in tokens(title) if not c.isdigit()], show


def group(videos: list[dict], max_groups: int = MAX_NICHES, exclude: list[str] | None = None) -> list[dict]:
    """videos: {id, channel, title, views, ratio}. Devolve os subnichos (nome, termos, canais, vídeos...)."""
    theme = {t for x in (exclude or []) for t in tokens(x)}
    weak = lambda c: c in GENERIC or c in theme
    terms_of: dict = {}
    shows: dict[str, dict[str, int]] = {}

    def count_show(key: str, form: str) -> None:
        m = shows.setdefault(key, {})
        m[form] = m.get(form, 0) + 1

    for v in videos:
        keys, ex = _words(v["title"])
        s: set[str] = set()
        for i, c in enumerate(keys):
            if not weak(c):
                s.add(c)
                count_show(c, ex.get(c, c))
            d = keys[i + 1] if i + 1 < len(keys) else None
            if d and not (weak(c) and weak(d)) and not (c in theme or d in theme):
                pair = f"{c} {d}"
                s.add(pair)
                count_show(pair, f"{ex.get(c, c)} {ex.get(d, d)}")
        terms_of[v["id"]] = s

    by_term: dict[str, list[dict]] = {}
    for v in videos:
        for t in terms_of[v["id"]]:
            by_term.setdefault(t, []).append(v)

    ceiling = max(MIN_VIDEOS, math.ceil(len(videos) * 0.15))
    cands = []
    for term, vs in by_term.items():
        chans = len({v["channel"] for v in vs})
        pair = " " in term
        if len(vs) >= MIN_VIDEOS and chans >= MIN_CHANNELS and len(vs) <= ceiling and (pair or len(term) >= 5):
            cands.append({"term": term, "vs": vs, "pair": pair, "score": chans * math.log2(1 + len(vs)) * (2 if pair else 1)})
    cands.sort(key=lambda c: (-int(c["pair"]), -c["score"], c["term"]))

    used: set = set()
    groups: list[dict] = []
    for c in cands:
        if len(groups) >= max_groups:
            break
        ids = {v["id"] for v in c["vs"]}
        owner = next((g for g in groups if len(ids & g["ids"]) >= len(c["vs"]) * 0.7), None)
        if owner:  # termo que repete quase os mesmos vídeos vira termo extra do grupo
            if len(owner["extras"]) < 4 and c["term"] not in owner["term"] and owner["term"] not in c["term"]:
                owner["extras"].append(c["term"])
            continue
        if not c["pair"]:
            continue
        free = [v for v in c["vs"] if v["id"] not in used]
        if len(free) < MIN_VIDEOS or len({v["channel"] for v in free}) < MIN_CHANNELS:
            continue
        used |= {v["id"] for v in free}
        groups.append({"term": c["term"], "vs": free, "ids": {v["id"] for v in free}, "extras": []})

    def form(t: str) -> str:
        m = shows.get(t)
        return max(m.items(), key=lambda kv: (kv[1], kv[0]))[0] if m else t

    out = []
    for g in groups:
        rs = [v["ratio"] for v in g["vs"] if v.get("ratio") is not None]
        top = sorted(g["vs"], key=lambda v: -(v.get("views") or 0))[:3]
        out.append({
            "name": form(g["term"]), "terms": [form(t) for t in [g["term"], *g["extras"]]],
            "channels": sorted({v["channel"] for v in g["vs"]}), "videos": len(g["vs"]),
            "views": sum(v.get("views") or 0 for v in g["vs"]),
            "ratio_avg": round(sum(rs) / len(rs), 1) if rs else None,
            "examples": [{"id": v["id"], "title": v["title"], "views": v.get("views"), "ratio": v.get("ratio"),
                          "youtube_id": v.get("youtube_id", "")} for v in top],
        })
    return out


def derived_terms(titles: list[str], searched: list[str], n: int) -> list[str]:
    """Termos da segunda rodada do Radar Profundo: os pares mais repetidos nos títulos que ainda não foram buscados."""
    done = {t for x in searched for t in tokens(x)}
    count: dict[str, dict] = {}
    for title in titles:
        keys, ex = _words(title)
        seen: set[str] = set()
        for i in range(len(keys) - 1):
            c, d = keys[i], keys[i + 1]
            pair = f"{c} {d}"
            if pair in seen or (c in GENERIC and d in GENERIC):
                continue
            seen.add(pair)
            e = count.setdefault(pair, {"n": 0, "forms": {}})
            e["n"] += 1
            f = f"{ex.get(c, c)} {ex.get(d, d)}"
            e["forms"][f] = e["forms"].get(f, 0) + 1
    rows = [(p, e) for p, e in count.items() if e["n"] >= 2 and not all(w in done for w in p.split())]
    rows.sort(key=lambda r: (-r[1]["n"], r[0]))
    return [max(e["forms"].items(), key=lambda kv: kv[1])[0] for _, e in rows[:n]]


# ---------------------------------------------------------------- banco
def market_of(s: RadarSearch) -> str:
    return f"{s.country}-{s.language}"


def compute_for_search(session: Session, s: RadarSearch) -> int:
    """Agrupa os vídeos dos canais da pesquisa e grava (ou atualiza) os subnichos. Devolve quantos."""
    from . import radar as radar_svc

    state = json.loads(s.state or "{}")
    ids = list(dict.fromkeys(state.get("chosen", []) + state.get("reuse", [])))
    if not ids:
        return 0
    rows = RadarVideoRepo(session).list(RadarVideo.channel_id.in_(ids))
    compat = set(radar_svc.TERMS["compativeis"].get(s.category, [])) if s.category else set()
    if compat:
        rows = [v for v in rows if not v.category or v.category in compat]
    removed = {str(x.get("id")) for x in (state.get("ai") or {}).get("removed", []) if isinstance(x, dict)}
    rows = [v for v in rows if v.youtube_id not in removed]
    videos = [{"id": v.id, "youtube_id": v.youtube_id, "channel": v.channel_id, "title": v.title, "views": v.views,
               "ratio": v.ratio} for v in rows]
    searched = json.loads(s.terms or "[]") + radar_svc._terms_for(s.category, s.language) + state.get("derived", [])
    groups = group(videos, exclude=searched)
    repo, market, now = RadarNicheRepo(session), market_of(s), utcnow()
    for g in groups:
        n = repo.first(RadarNiche.market == market, RadarNiche.name == g["name"][:80])
        fields = {"terms": json.dumps(g["terms"], ensure_ascii=False), "category": s.category,
                  "channels": json.dumps(g["channels"]), "videos": g["videos"], "views": g["views"],
                  "ratio_avg": g["ratio_avg"], "examples": json.dumps(g["examples"], ensure_ascii=False),
                  "search_id": s.id, "updated_at": now}
        if n:
            repo.update(n, **fields)
        else:
            repo.create(market=market, name=g["name"][:80], **fields)
    session.flush()
    return len(groups)


def _load(x: str, default):
    try:
        return json.loads(x or "")
    except ValueError:
        return default


def niche_out(n: RadarNiche, chans: dict[int, RadarChannel]) -> dict:
    from . import radar as radar_svc

    country, _, lang = n.market.partition("-")
    ch_ids = _load(n.channels, [])
    return {
        "id": n.id, "market": n.market,
        "market_name": f"{radar_svc.TERMS['paises'].get(country, country)} · {radar_svc.TERMS['idiomas'].get(lang, lang)}",
        "name": n.name, "ai_name": n.ai_name, "terms": _load(n.terms, []), "category": n.category,
        "category_name": radar_svc.TERMS["categorias"].get(n.category, {}).get("nome", ""),
        "channels": [{"id": c, "title": chans[c].title if c in chans else "?"} for c in ch_ids],
        "videos": n.videos, "views": n.views, "ratio_avg": n.ratio_avg, "examples": _load(n.examples, []),
        "patterns": _load(n.patterns, []), "topics": _load(n.topics, []), "ai_at": n.ai_at,
        "hidden": n.hidden, "search_id": n.search_id, "updated_at": n.updated_at,
    }


def list_niches(session: Session, market: str = "", search_id: int | None = None, hidden: bool = False) -> dict:
    conds = [RadarNiche.hidden.is_(hidden)]
    if market:
        conds.append(RadarNiche.market == market)
    if search_id:
        conds.append(RadarNiche.search_id == search_id)
    rows = RadarNicheRepo(session).list(*conds, order_by=[RadarNiche.updated_at.desc(), RadarNiche.id.desc()])
    ids = {c for n in rows for c in _load(n.channels, [])}
    chans = {c.id: c for c in RadarChannelRepo(session).list(RadarChannel.id.in_(ids))} if ids else {}
    markets = sorted({n.market for n in RadarNicheRepo(session).list()})
    return {"items": [niche_out(n, chans) for n in rows], "markets": markets,
            "pending_ai": len(pending_ai(session)), "hidden_count": RadarNicheRepo(session).count(RadarNiche.hidden.is_(True))}


def get(session: Session, niche_id: int) -> RadarNiche:
    n = RadarNicheRepo(session).get(niche_id)
    if not n:
        raise NotFound("Subnicho não encontrado")
    return n


def set_hidden(session: Session, niche_id: int, hidden: bool) -> dict:
    n = get(session, niche_id)
    n.hidden = bool(hidden)
    session.commit()
    return {"id": n.id, "hidden": n.hidden}


def recompute(session: Session, search_id: int) -> dict:
    from . import radar as radar_svc

    s = radar_svc.get_search(session, search_id)
    if s.status != "concluida":
        raise Invalid("Só dá para agrupar subnichos de uma pesquisa concluída")
    n = compute_for_search(session, s)
    session.commit()
    return {"niches": n}


# ---------------------------------------------------------------- IA: nome, padrões e temas
AI_SYSTEM = """Você ajuda os diretores de um estúdio brasileiro de canais do YouTube a ler o Radar de Nichos.
O Radar já coletou dados reais da API do YouTube. Seu trabalho é só interpretar os subnichos abaixo;
não invente números, canais ou vídeos que não estejam nos dados.

Cada subnicho é um grupo de vídeos de canais diferentes que repetem os mesmos termos no título. Para cada um:
- `nome`: nome curto e legível em português do Brasil (2 a 5 palavras), que um criador entenderia.
  Ex.: "Tragédias naturais contadas em documentário".
- `padroes_titulo`: 2 ou 3 padrões de título que os exemplos repetem, com a parte variável entre colchetes.
  Ex.: "A TRAGÉDIA DE [lugar]: [o que aconteceu] em [tempo]".
- `temas_sugeridos`: 3 temas de vídeo novos dentro do subnicho (sugestões, não fatos).

Entregue SOMENTE pela ferramenta `entregar`, com os `id` exatamente como vieram:
{"subnichos": [{"id": 1, "nome": "...", "padroes_titulo": ["..."], "temas_sugeridos": ["...", "...", "..."]}]}"""

AI_MANUAL = """## Modo manual (chat do claude.ai)

Neste chat não existe a ferramenta `entregar`. Responda APENAS com um único bloco de código ```json com o
objeto acima. Nada de texto antes ou depois do bloco."""


def pending_ai(session: Session) -> list[RadarNiche]:
    return RadarNicheRepo(session).list(RadarNiche.ai_name == "", RadarNiche.hidden.is_(False),
                                        order_by=[RadarNiche.updated_at.desc()])[:MAX_AI]


def _ai_input(session: Session, rows: list[RadarNiche]) -> dict:
    from . import radar as radar_svc

    out = []
    for n in rows:
        country, _, lang = n.market.partition("-")
        out.append({"id": n.id,
                    "mercado": f"{radar_svc.TERMS['paises'].get(country, country)} · {radar_svc.TERMS['idiomas'].get(lang, lang)}",
                    "termos": _load(n.terms, []),
                    "exemplos": [{"titulo": e.get("title"), "views": e.get("views"), "vezes_a_mediana_do_canal": e.get("ratio")}
                                 for e in _load(n.examples, [])]})
    return {"subnichos": out}


def ai_prompt(session: Session) -> dict:
    rows = pending_ai(session)
    if not rows:
        raise Invalid("Nenhum subnicho esperando a IA")
    text = (f"{AI_SYSTEM}\n\n{AI_MANUAL}\n\n---\n\n# DADOS DE ENTRADA\n\n```json\n"
            f"{json.dumps(_ai_input(session, rows), ensure_ascii=False, indent=2)}\n```")
    return {"text": text, "count": len(rows)}


def _texts(v, n: int, size: int) -> list[str]:
    return [str(x).strip()[:size] for x in v if isinstance(x, str) and x.strip()][:n] if isinstance(v, list) else []


def apply_ai(session: Session, answer: dict) -> dict:
    """Grava a resposta. Só mexe em subnichos com id conhecido; o resto é ignorado."""
    done, ignored = 0, []
    items = answer.get("subnichos") if isinstance(answer, dict) else None
    for x in items if isinstance(items, list) else []:
        if not isinstance(x, dict):
            continue
        try:
            nid = int(x.get("id"))
        except (TypeError, ValueError):
            ignored.append(str(x.get("id") or "?"))
            continue
        n = RadarNicheRepo(session).get(nid)
        name = str(x.get("nome") or "").strip()[:80]
        if not n or not name:
            ignored.append(str(nid))
            continue
        n.ai_name, n.ai_at = name, utcnow()
        n.patterns = json.dumps(_texts(x.get("padroes_titulo"), 3, 140), ensure_ascii=False)
        n.topics = json.dumps(_texts(x.get("temas_sugeridos"), 5, 140), ensure_ascii=False)
        done += 1
    if not done and not ignored:
        raise Invalid('A resposta não tem a lista "subnichos"')
    session.commit()
    return {"named": done, "ignored": ignored}


def ai_answer(session: Session, resposta: str) -> dict:
    from .stage_ai import parse_pasted

    return apply_ai(session, parse_pasted(resposta or ""))


def ai_run(session: Session) -> dict:
    """Com credencial da Anthropic, nomeia sozinho. Sem ela, levanta Invalid (use o modo manual)."""
    from . import agents as agents_svc
    from .stage_ai import ENTREGAR_TOOL

    rows = pending_ai(session)
    if not rows:
        return {"named": 0, "ignored": []}
    cfg = {"model": agents_svc.DEFAULT_MODEL, "api_key_env": "ANTHROPIC_API_KEY", "effort": "low", "max_tokens": 8000}
    resp = agents_svc.claude_call(cfg, {
        "system": AI_SYSTEM,
        "messages": [{"role": "user", "content": "# DADOS DE ENTRADA\n\n```json\n"
                      + json.dumps(_ai_input(session, rows), ensure_ascii=False, indent=2) + "\n```"}],
        "tools": [ENTREGAR_TOOL], "tool_choice": {"type": "tool", "name": "entregar"},
    })
    block = next((b for b in resp.content if getattr(b, "type", "") == "tool_use"), None)
    if not block or not isinstance(block.input, dict):
        raise Invalid("A IA não entregou os subnichos")
    return apply_ai(session, block.input)


def try_ai_quietly(session: Session) -> None:
    """Fim de pesquisa: tenta nomear sozinho; sem credencial (ou com erro) fica para o modo manual."""
    try:
        ai_run(session)
    except Exception:  # noqa: BLE001 - nomear é extra, nunca derruba a pesquisa
        session.rollback()


# ---------------------------------------------------------------- virar ideia
def to_idea(session: Session, niche_id: int, topic: str, channel_id: int | None, me: int | None) -> dict:
    from . import ideas as ideas_svc

    n = get(session, niche_id)
    topic = (topic or "").strip()
    if not topic:
        raise Invalid("Escolha o tema da ideia")
    if channel_id and not ChannelRepo(session).get(channel_id):
        raise Invalid("Canal/time inválido")
    examples = _load(n.examples, [])
    refs = [f"https://www.youtube.com/watch?v={e['youtube_id']}" for e in examples if e.get("youtube_id")]
    pats = _load(n.patterns, [])
    notes = (f"Do Radar · subnicho \"{n.ai_name or n.name}\" ({n.videos} vídeos de {len(_load(n.channels, []))} canais"
             f"{', média ' + format(n.ratio_avg, '.1f').replace('.', ',') + '× a mediana' if n.ratio_avg is not None else ''})."
             + (f"\nPadrões de título (sugestão da IA): {' | '.join(pats)}" if pats else ""))
    return ideas_svc.create_idea(session, {"title": topic[:200], "channel_id": channel_id, "refs": refs[:3],
                                           "notes": notes, "niche": (n.ai_name or n.name)[:60]}, me)
