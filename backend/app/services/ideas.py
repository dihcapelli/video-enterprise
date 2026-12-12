"""Banco de ideias, outliers e insights (o "Ideias" do hub-canais).

- Outliers: vídeos de referência que fizeram muito mais views que a mediana do próprio canal.
  Com a YOUTUBE_API_KEY, basta o link: o Studio lê título, views, canal e formato e calcula o
  multiplicador (views ÷ mediana dos últimos uploads do mesmo formato do canal de referência,
  sem contar o próprio vídeo; mínimo de 3). Sem chave, os números são digitados.
- Ideias: anotadas à mão ou guardadas da Sala de Pesquisa; "virar item" cria o item de produção.
- Insights: aprendizados dos diretores; os marcados vão para as salas de Pesquisa e Embalagem.

Registro de um canal só é editado por quem edita o canal; registro geral, por qualquer diretor.
"""
from __future__ import annotations

import json
import re

from sqlalchemy import or_
from sqlalchemy.orm import Session

from ..models import Idea, Insight, Outlier
from ..models import now as utcnow
from ..repositories import ChannelRepo, DirectorRepo, IdeaRepo, InsightRepo, OutlierRepo
from . import performance as perf
from . import youtube as yt_svc
from .errors import Conflict, Invalid, NotFound

IDEA_STATUS = ("nova", "boa", "virou_item", "descartada")
INSIGHT_CATEGORIES = ("thumb", "titulo", "gancho", "roteiro", "formato", "geral")
FORMATS = ("", "longo", "short", "longo+short")
REFS_MAX = 20
AGENT_OUTLIERS = 30
AGENT_INSIGHTS = 40


def _names(session: Session) -> dict[int, str]:
    return {d.id: d.name for d in DirectorRepo(session).list()}


def _channel(session: Session, channel_id: int | None):
    if not channel_id:
        return None
    ch = ChannelRepo(session).get(channel_id)
    if not ch:
        raise Invalid("Canal/time inválido")
    return ch


def _text(v, field: str, limit: int, required: bool = False) -> str:
    v = (v or "").strip() if isinstance(v, str) or v is None else str(v).strip()
    if required and not v:
        raise Invalid(f"Preencha: {field}")
    if len(v) > limit:
        raise Invalid(f"{field}: no máximo {limit} caracteres")
    return v


def _url(v: str | None) -> str:
    v = _text(v, "Link", 300)
    if v and not re.match(r"^https?://\S+$", v):
        raise Invalid("Link inválido: use o endereço completo (https://...)")
    return v


def _load(text: str, default):
    try:
        data = json.loads(text or "")
    except json.JSONDecodeError:
        return default
    return data if isinstance(data, type(default)) else default


# ---------------------------------------------------------------- outliers
def outlier_out(o: Outlier, names: dict[int, str], channels: dict[int, str]) -> dict:
    return {
        "id": o.id, "channel_id": o.channel_id, "channel_name": channels.get(o.channel_id) if o.channel_id else None,
        "niche": o.niche, "youtube_id": o.youtube_id, "url": o.url, "title": o.title,
        "ref_channel": o.ref_channel, "views": o.views, "multiplier": o.multiplier, "base": o.base, "kind": o.kind,
        "published_at": o.published_at, "year": o.published_at.year if o.published_at else None,
        "thumb_url": o.thumb_url, "notes": o.notes, "origin": o.origin,
        "author": names.get(o.created_by, "") if o.created_by else "", "created_at": o.created_at,
    }


def list_outliers(session: Session, channel_id: int | None = None, niche: str | None = None,
                  kind: str | None = None, q: str | None = None) -> list[dict]:
    conds = [
        Outlier.channel_id == channel_id if channel_id else None,
        Outlier.niche == niche if niche else None,
        Outlier.kind == kind if kind in ("longo", "short") else None,
        or_(Outlier.title.ilike(f"%{q}%"), Outlier.ref_channel.ilike(f"%{q}%"), Outlier.notes.ilike(f"%{q}%")) if q else None,
    ]
    rows = OutlierRepo(session).list(*conds, order_by=[Outlier.multiplier.is_(None), Outlier.multiplier.desc(), Outlier.id.desc()])
    names = _names(session)
    channels = {c.id: c.name for c in ChannelRepo(session).list()}
    return [outlier_out(o, names, channels) for o in rows]


def get_outlier(session: Session, outlier_id: int) -> Outlier:
    o = OutlierRepo(session).get(outlier_id)
    if not o:
        raise NotFound("Outlier não encontrado")
    return o


def read_from_youtube(yt, video_id: str) -> dict:
    """Título, views, canal e formato do vídeo, e o multiplicador contra o canal de referência.
    Custo: ~4 unidades (vídeo + canal + uploads + detalhes dos uploads)."""
    found = yt.videos([video_id])
    if not found:
        raise Invalid("Vídeo não encontrado no YouTube (link errado, privado ou removido).")
    v = perf._vm(found[0])
    snip = found[0].get("snippet", {})
    thumbs = snip.get("thumbnails", {})
    thumb = next((thumbs[k]["url"] for k in ("maxres", "standard", "high", "medium", "default")
                  if isinstance(thumbs.get(k), dict) and thumbs[k].get("url")), "")
    out = {"title": (snip.get("title") or "")[:200], "views": v["views"], "published_at": v["published_at"],
           "kind": "short" if perf.is_short(v["duration_s"]) else "longo", "ref_channel": (snip.get("channelTitle") or "")[:120],
           "ref_channel_id": v["channel"] or "", "thumb_url": thumb[:300], "multiplier": None, "base": None}
    ch = yt.channels([v["channel"]]) if v["channel"] else []
    playlist = ch[0].get("contentDetails", {}).get("relatedPlaylists", {}).get("uploads") if ch else None
    if playlist:
        ids = [i for i in yt.uploads(playlist, perf.UPLOADS_READ) if i != video_id]
        others = [perf._vm(x) for x in (yt.videos(ids) if ids else [])]
        same = [o["views"] for o in others if o["views"] is not None and perf.is_short(o["duration_s"]) == perf.is_short(v["duration_s"])]
        base = perf.median(same) if len(same) >= perf.MIN_COMPARED else None
        if base and v["views"] is not None:
            out["base"], out["multiplier"] = base, round(v["views"] / base, 1)
    return out


def _outlier_fields(session: Session, data: dict, current: Outlier | None = None) -> dict:
    f: dict = {}
    if "channel_id" in data:
        _channel(session, data["channel_id"])
        f["channel_id"] = data["channel_id"] or None
    for k, limit in (("niche", 60), ("title", 200), ("ref_channel", 120), ("notes", 4000)):
        if k in data:
            f[k] = _text(data[k], k, limit)
    if "kind" in data:
        if data["kind"] not in ("longo", "short"):
            raise Invalid("Formato: longo ou short")
        f["kind"] = data["kind"]
    for k in ("views", "multiplier"):
        if k in data and data[k] is not None and data[k] < 0:
            raise Invalid(f"{k} não pode ser negativo")
        if k in data:
            f[k] = data[k]
    if data.get("median") and f.get("views") is not None and data.get("multiplier") is None:
        f["base"], f["multiplier"] = data["median"], round(f["views"] / data["median"], 1)
    return f


def create_outlier(session: Session, data: dict, me: int | None, yt=None) -> dict:
    url = _url(data.get("url"))
    if not url:
        raise Invalid("Cole o link do vídeo de referência")
    vid = yt_svc.video_id(url)
    if vid and OutlierRepo(session).first(Outlier.youtube_id == vid, Outlier.channel_id == (data.get("channel_id") or None)):
        raise Conflict("Este vídeo já está nos outliers (para este canal)")
    fields = _outlier_fields(session, data)
    origin = "manual"
    if vid and yt is not None:
        read = read_from_youtube(yt, vid)
        # O que veio do YouTube vale; o que o diretor digitou completa (notas, nicho, canal).
        fields = {**fields, **{k: v for k, v in read.items() if v not in (None, "")}}
        origin = "youtube"
    if not fields.get("niche") and fields.get("channel_id"):
        fields["niche"] = ChannelRepo(session).get(fields["channel_id"]).niche
    o = OutlierRepo(session).create(url=url, youtube_id=vid or "", origin=origin, created_by=me, **fields)
    session.commit()
    return outlier_out(o, _names(session), {c.id: c.name for c in ChannelRepo(session).list()})


def update_outlier(session: Session, outlier_id: int, data: dict) -> dict:
    o = get_outlier(session, outlier_id)
    OutlierRepo(session).update(o, **_outlier_fields(session, data, o), updated_at=utcnow())
    session.commit()
    return outlier_out(o, _names(session), {c.id: c.name for c in ChannelRepo(session).list()})


def refresh_outlier(session: Session, outlier_id: int, yt) -> dict:
    """Relê views e multiplicador no YouTube (mantém notas, nicho e canal)."""
    o = get_outlier(session, outlier_id)
    if not o.youtube_id:
        raise Invalid("Este outlier não é do YouTube: edite os números à mão")
    read = read_from_youtube(yt, o.youtube_id)
    OutlierRepo(session).update(o, **{k: v for k, v in read.items() if v not in (None, "")}, origin="youtube",
                                updated_at=utcnow())
    session.commit()
    return outlier_out(o, _names(session), {c.id: c.name for c in ChannelRepo(session).list()})


def delete_outlier(session: Session, outlier_id: int) -> None:
    OutlierRepo(session).delete(get_outlier(session, outlier_id))
    session.commit()


def _scope(model, channel):
    """Do canal + gerais do mesmo nicho + gerais sem nicho."""
    return or_(model.channel_id == channel.id,
               (model.channel_id.is_(None)) & (model.niche == channel.niche),
               (model.channel_id.is_(None)) & (model.niche == ""))


def outliers_for_agents(session: Session, channel) -> list[dict]:
    rows = OutlierRepo(session).list(_scope(Outlier, channel),
                                     order_by=[Outlier.multiplier.is_(None), Outlier.multiplier.desc(), Outlier.id.desc()])
    return [{"canal_referencia": o.ref_channel, "titulo": o.title, "views": o.views, "multiplicador": o.multiplier,
             "formato": o.kind, "ano": o.published_at.year if o.published_at else None, "notas": o.notes, "url": o.url}
            for o in rows[:AGENT_OUTLIERS]]


# ---------------------------------------------------------------- ideias
def idea_out(i: Idea, names: dict[int, str], channels: dict[int, str]) -> dict:
    return {
        "id": i.id, "channel_id": i.channel_id, "channel_name": channels.get(i.channel_id) if i.channel_id else None,
        "niche": i.niche, "title": i.title, "notes": i.notes, "refs": _load(i.refs, []), "format": i.format,
        "status": i.status, "item_id": i.item_id, "origin": i.origin, "details": _load(i.details, {}) or None,
        "author": names.get(i.created_by, "") if i.created_by else "", "created_at": i.created_at, "updated_at": i.updated_at,
    }


def _ctx(session: Session):
    return _names(session), {c.id: c.name for c in ChannelRepo(session).list()}


def list_ideas(session: Session, channel_id: int | None = None, status: str | None = None, q: str | None = None) -> list[dict]:
    conds = [
        Idea.channel_id == channel_id if channel_id else None,
        Idea.status == status if status in IDEA_STATUS else (Idea.status.in_(("nova", "boa")) if status == "abertas" else None),
        or_(Idea.title.ilike(f"%{q}%"), Idea.notes.ilike(f"%{q}%")) if q else None,
    ]
    rows = IdeaRepo(session).list(*conds, order_by=[Idea.updated_at.desc(), Idea.id.desc()])
    names, channels = _ctx(session)
    return [idea_out(i, names, channels) for i in rows]


def get_idea(session: Session, idea_id: int) -> Idea:
    i = IdeaRepo(session).get(idea_id)
    if not i:
        raise NotFound("Ideia não encontrada")
    return i


def _refs(v) -> str:
    refs = [_url(x) for x in (v or []) if (x or "").strip()]
    if len(refs) > REFS_MAX:
        raise Invalid(f"No máximo {REFS_MAX} links por ideia")
    return json.dumps(list(dict.fromkeys(refs)))


def _idea_fields(session: Session, data: dict) -> dict:
    f: dict = {}
    if "channel_id" in data:
        _channel(session, data["channel_id"])
        f["channel_id"] = data["channel_id"] or None
    if "title" in data:
        f["title"] = _text(data["title"], "Título", 200, required=True)
    for k, limit in (("notes", 8000), ("niche", 60)):
        if k in data:
            f[k] = _text(data[k], k, limit)
    if "refs" in data:
        f["refs"] = _refs(data["refs"])
    if "format" in data:
        if (data["format"] or "") not in FORMATS:
            raise Invalid("Formato inválido")
        f["format"] = data["format"] or ""
    if "status" in data:
        if data["status"] not in IDEA_STATUS or data["status"] == "virou_item":
            raise Invalid("Status inválido (para virar item, use o botão \"Virar item\")")
        f["status"] = data["status"]
    return f


def create_idea(session: Session, data: dict, me: int | None) -> dict:
    f = _idea_fields(session, {"title": data.get("title"), **data})
    if not f.get("niche") and f.get("channel_id"):
        f["niche"] = ChannelRepo(session).get(f["channel_id"]).niche
    i = IdeaRepo(session).create(created_by=me, **f)
    session.commit()
    return idea_out(i, *_ctx(session))


def update_idea(session: Session, idea_id: int, data: dict) -> dict:
    i = get_idea(session, idea_id)
    IdeaRepo(session).update(i, **_idea_fields(session, data), updated_at=utcnow())
    session.commit()
    return idea_out(i, *_ctx(session))


def add_reference(session: Session, idea_id: int, url: str) -> dict:
    i = get_idea(session, idea_id)
    i.refs = _refs([*_load(i.refs, []), url])
    i.updated_at = utcnow()
    session.commit()
    return idea_out(i, *_ctx(session))


def delete_idea(session: Session, idea_id: int) -> None:
    IdeaRepo(session).delete(get_idea(session, idea_id))
    session.commit()


def item_data_from_idea(i: Idea) -> dict:
    """Título, briefing e formato do item criado a partir da ideia."""
    refs = _load(i.refs, [])
    desc = i.notes + (("\n\nReferências:\n" + "\n".join(refs)) if refs else "")
    return {"title": i.title[:160], "description": desc.strip(), "format": i.format if i.format in FORMATS else ""}


def mark_turned_into_item(session: Session, idea_id: int, item_id: int, channel_id: int) -> dict:
    i = get_idea(session, idea_id)
    i.status, i.item_id, i.channel_id, i.updated_at = "virou_item", item_id, channel_id, utcnow()
    session.commit()
    return idea_out(i, *_ctx(session))


def save_from_research(session: Session, item, ideias: list[dict], chosen: int, me: int | None, keep_others: bool) -> int:
    """Aprovação da Pesquisa: a escolhida vira "virou_item" (ligada ao item); as outras, "nova" no banco.
    Não duplica ideias que o banco já tem com o mesmo título para o canal."""
    ch = ChannelRepo(session).get(item.channel_id)
    existing = {i.title.strip().lower() for i in IdeaRepo(session).list(Idea.channel_id == item.channel_id)}
    saved = 0
    for idx, ideia in enumerate(ideias):
        title = (ideia.get("titulo") or "").strip()[:200]
        if not title or (idx != chosen and not keep_others) or title.lower() in existing:
            continue
        notes = "\n".join(x for x in (ideia.get("descricao"), ideia.get("pergunta_central") and f"Pergunta: {ideia['pergunta_central']}",
                                      ideia.get("gancho") and f"Gancho: {ideia['gancho']}") if isinstance(x, str) and x)
        fmt = {"short": "short", "longo": "longo", "os_dois": "longo+short"}.get(ideia.get("formato_sugerido"), "")
        IdeaRepo(session).create(
            channel_id=item.channel_id, niche=ch.niche if ch else "", title=title, notes=notes[:8000], format=fmt,
            status="virou_item" if idx == chosen else "nova", item_id=item.id if idx == chosen else None,
            origin="pesquisa", details=json.dumps(ideia, ensure_ascii=False), created_by=me)
        existing.add(title.lower())
        saved += 1
    session.commit()
    return saved


# ---------------------------------------------------------------- insights
def insight_out(i: Insight, names: dict[int, str], channels: dict[int, str]) -> dict:
    return {"id": i.id, "channel_id": i.channel_id, "channel_name": channels.get(i.channel_id) if i.channel_id else None,
            "niche": i.niche, "category": i.category, "text": i.text, "source": i.source,
            "use_in_agents": i.use_in_agents, "author": names.get(i.created_by, "") if i.created_by else "",
            "created_at": i.created_at}


def list_insights(session: Session, channel_id: int | None = None, category: str | None = None) -> list[dict]:
    rows = InsightRepo(session).list(Insight.channel_id == channel_id if channel_id else None,
                                     Insight.category == category if category in INSIGHT_CATEGORIES else None,
                                     order_by=[Insight.created_at.desc(), Insight.id.desc()])
    names, channels = _ctx(session)
    return [insight_out(i, names, channels) for i in rows]


def get_insight(session: Session, insight_id: int) -> Insight:
    i = InsightRepo(session).get(insight_id)
    if not i:
        raise NotFound("Insight não encontrado")
    return i


def _insight_fields(session: Session, data: dict) -> dict:
    f: dict = {}
    if "channel_id" in data:
        _channel(session, data["channel_id"])
        f["channel_id"] = data["channel_id"] or None
    if "text" in data:
        f["text"] = _text(data["text"], "Insight", 2000, required=True)
    if "category" in data:
        if data["category"] not in INSIGHT_CATEGORIES:
            raise Invalid("Categoria inválida")
        f["category"] = data["category"]
    if "source" in data:
        f["source"] = _text(data["source"], "Fonte", 300)
    if "niche" in data:
        f["niche"] = _text(data["niche"], "Nicho", 60)
    if "use_in_agents" in data and data["use_in_agents"] is not None:
        f["use_in_agents"] = bool(data["use_in_agents"])
    return f


def create_insight(session: Session, data: dict, me: int | None) -> dict:
    f = _insight_fields(session, {"text": data.get("text"), **data})
    if not f.get("niche") and f.get("channel_id"):
        f["niche"] = ChannelRepo(session).get(f["channel_id"]).niche
    i = InsightRepo(session).create(created_by=me, **f)
    session.commit()
    return insight_out(i, *_ctx(session))


def update_insight(session: Session, insight_id: int, data: dict) -> dict:
    i = get_insight(session, insight_id)
    InsightRepo(session).update(i, **_insight_fields(session, data))
    session.commit()
    return insight_out(i, *_ctx(session))


def delete_insight(session: Session, insight_id: int) -> None:
    InsightRepo(session).delete(get_insight(session, insight_id))
    session.commit()


def insights_for_agents(session: Session, channel) -> list[dict]:
    rows = InsightRepo(session).list(Insight.use_in_agents.is_(True), _scope(Insight, channel),
                                     order_by=[Insight.created_at.desc(), Insight.id.desc()])
    return [{"categoria": i.category, "texto": i.text} for i in rows[:AGENT_INSIGHTS]]
