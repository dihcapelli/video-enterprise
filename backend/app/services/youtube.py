"""Cliente mínimo da YouTube Data API v3 (só dados públicos, com chave de API).

A chave fica só na variável de ambiente YOUTUBE_API_KEY: nunca no banco, nunca em erro ou log
(semChave() limpa qualquer texto antes de mostrar). Custo por chamada (cota de 10.000/dia):
videos.list, channels.list e playlistItems.list = 1 unidade por página de até 50 itens.
"""
from __future__ import annotations

import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass, field

from .errors import Invalid

BASE = "https://www.googleapis.com/youtube/v3"
COST = {"videos": 1, "channels": 1, "playlistItems": 1, "search": 100}
QUOTA_REASONS = {"quotaExceeded", "dailyLimitExceeded", "rateLimitExceeded", "userRateLimitExceeded"}
_ID = r"[A-Za-z0-9_-]{11}"


def api_key() -> str:
    return (os.getenv("YOUTUBE_API_KEY") or "").strip()


def hide_key(text: str) -> str:
    """Tira qualquer key=... e qualquer chave do Google (AIza...) de um texto antes de mostrar."""
    text = re.sub(r"([?&]key=)[^&\s\"']+", r"\1[oculta]", text or "", flags=re.IGNORECASE)
    return re.sub(r"AIza[0-9A-Za-z_-]{20,}", "[chave oculta]", text)


def video_id(url: str | None) -> str | None:
    """Id do vídeo em qualquer link comum do YouTube (watch, youtu.be, shorts, live, embed)."""
    url = (url or "").strip()
    if not url:
        return None
    if re.fullmatch(_ID, url):
        return url
    try:
        u = urllib.parse.urlparse(url if "://" in url else "https://" + url)
    except ValueError:
        return None
    host = (u.hostname or "").lower().removeprefix("www.").removeprefix("m.")
    if host == "youtu.be":
        m = re.match(rf"/({_ID})", u.path)
        return m.group(1) if m else None
    if host.endswith("youtube.com") or host == "youtube-nocookie.com":
        v = urllib.parse.parse_qs(u.query).get("v", [""])[0]
        if re.fullmatch(_ID, v):
            return v
        m = re.match(rf"/(?:shorts|live|embed|v)/({_ID})", u.path)
        return m.group(1) if m else None
    return None


def handle_of(text: str | None) -> str | None:
    """@handle a partir de "@canal", "canal" ou de um link youtube.com/@canal."""
    text = (text or "").strip()
    m = re.search(r"youtube\.com/(@[\w.\-]+)", text) or re.fullmatch(r"(@?[\w.\-]{3,})", text)
    if not m:
        return None
    h = m.group(1)
    return h if h.startswith("@") else "@" + h


def channel_id_of(text: str | None) -> str | None:
    """Id UC... a partir de um link youtube.com/channel/UC..."""
    m = re.search(r"(UC[A-Za-z0-9_-]{22})", text or "")
    return m.group(1) if m else None


def duration_s(iso: str | None) -> int | None:
    """PT1H2M3S → 3723."""
    m = re.fullmatch(r"P(?:(\d+)D)?T?(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", iso or "")
    if not m or not iso:
        return None
    d, h, mi, s = (int(x or 0) for x in m.groups())
    return d * 86400 + h * 3600 + mi * 60 + s


def chunks(items: list, size: int = 50) -> list[list]:
    return [items[i:i + size] for i in range(0, len(items), size)]


@dataclass
class YouTubeClient:
    """Chamadas HTTP à API. `units` soma a cota gasta por este cliente.

    budget(custo) é chamado antes de cada chamada e levanta erro se ela passaria do teto;
    on_call(endpoint, unidades, status, ms) registra cada chamada (sem a chave)."""

    key: str
    timeout: int = 20
    units: int = 0
    calls: list[str] = field(default_factory=list)
    budget: Callable[[int], None] | None = None
    on_call: Callable[[str, int, str, int], None] | None = None

    def _get(self, endpoint: str, params: dict) -> dict:
        cost = COST[endpoint]
        if self.budget:
            self.budget(cost)
        qs = urllib.parse.urlencode({**{k: v for k, v in params.items() if v not in (None, "")}, "key": self.key})
        req = urllib.request.Request(f"{BASE}/{endpoint}?{qs}", headers={"Accept": "application/json"})
        self.units += cost
        self.calls.append(endpoint)
        t0, status = time.monotonic(), "erro"
        try:
            data = self._send(req)
            status = "ok"
            return data
        finally:
            if self.on_call:
                self.on_call(endpoint, cost, status, int((time.monotonic() - t0) * 1000))

    def _send(self, req) -> dict:
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                return json.loads(r.read() or b"{}")
        except urllib.error.HTTPError as e:
            try:
                err = json.loads(e.read() or b"{}").get("error", {})
            except (json.JSONDecodeError, AttributeError):
                err = {}
            reasons = {x.get("reason") for x in err.get("errors", []) if isinstance(x, dict)}
            if reasons & QUOTA_REASONS:
                raise Invalid("Cota diária da YouTube Data API esgotada. Tente amanhã.") from None
            if e.code in (400, 403) and ("keyInvalid" in reasons or "API key" in str(err.get("message", ""))):
                raise Invalid("A chave YOUTUBE_API_KEY foi recusada pelo Google. Confira a chave e se a "
                              "YouTube Data API v3 está ativada no projeto.") from None
            raise Invalid(hide_key(f"YouTube respondeu {e.code}: {err.get('message') or e.reason}")) from None
        except (urllib.error.URLError, TimeoutError) as e:
            raise Invalid(hide_key(f"Sem conexão com a API do YouTube ({e})")) from None

    def videos(self, ids: list[str]) -> list[dict]:
        out: list[dict] = []
        for part in chunks(list(dict.fromkeys(ids))):
            r = self._get("videos", {"part": "snippet,statistics,contentDetails", "id": ",".join(part), "maxResults": 50})
            out += r.get("items", [])
        return out

    def channels(self, ids: list[str] | None = None, handle: str | None = None) -> list[dict]:
        params = {"part": "snippet,statistics,contentDetails", "maxResults": 50}
        if handle:
            return self._get("channels", {**params, "forHandle": handle}).get("items", [])
        out: list[dict] = []
        for part in chunks(list(dict.fromkeys(ids or []))):
            out += self._get("channels", {**params, "id": ",".join(part)}).get("items", [])
        return out

    def search(self, q: str, region: str | None = None, language: str | None = None, category: str | None = None,
               page_token: str | None = None) -> dict:
        """search.list de vídeos: 100 unidades por página de até 50. Devolve {items, nextPageToken}."""
        return self._get("search", {"part": "snippet", "type": "video", "q": q, "maxResults": 50, "regionCode": region,
                                    "relevanceLanguage": language, "videoCategoryId": category, "pageToken": page_token})

    def popular(self, region: str, category: str | None = None) -> list[dict]:
        """Vídeos em alta no país (e na categoria): 1 unidade. Categoria sem "em alta" devolve lista vazia."""
        try:
            r = self._get("videos", {"part": "snippet,statistics,contentDetails", "chart": "mostPopular",
                                     "regionCode": region, "videoCategoryId": category, "maxResults": 50})
        except Invalid as e:
            if category and ("404" in e.message or "400" in e.message):
                return []
            raise
        return r.get("items", [])

    def uploads(self, playlist_id: str, limit: int = 50) -> list[str]:
        """Ids dos vídeos mais recentes do canal (playlist de uploads), até `limit`."""
        ids: list[str] = []
        token = None
        while len(ids) < limit:
            r = self._get("playlistItems", {"part": "contentDetails", "playlistId": playlist_id,
                                            "maxResults": 50, "pageToken": token})
            ids += [i["contentDetails"]["videoId"] for i in r.get("items", []) if i.get("contentDetails", {}).get("videoId")]
            token = r.get("nextPageToken")
            if not token:
                break
        return ids[:limit]


def client(budget=None, on_call=None) -> YouTubeClient:
    key = api_key()
    if not key:
        raise Invalid("Falta a chave da YouTube Data API: coloque YOUTUBE_API_KEY=... no arquivo .env e reinicie o Studio.")
    return YouTubeClient(key, budget=budget, on_call=on_call)
