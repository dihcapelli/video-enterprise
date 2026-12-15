"""Avisos no celular (web push).

Cada diretor inscreve os aparelhos dele (Ajustes → Avisos no celular). Quando um aviso nasce
no Correio (`notifications.emit` / `send_message`), quem tem aparelho inscrito e deixou aquele
tipo ligado no celular recebe uma notificação. O envio roda em segundo plano para não atrasar
a ação de quem gerou o aviso.

Chaves VAPID só em variáveis de ambiente (nunca no banco):
    VAPID_PUBLIC_KEY, VAPID_PRIVATE_KEY, VAPID_SUBJECT (mailto:voce@exemplo.com)
Gere o par com `python tools/gerar_chaves_push.py`.

Regras:
- respeita o Correio: tipo desligado lá não vai para o celular;
- cada tipo tem um padrão no celular (PUSH_DEFAULT_ON); o diretor muda em Ajustes;
- inscrição que o serviço de push recusa (404/410: aparelho trocado, permissão retirada)
  é apagada sozinha; outros erros só contam falha.
"""
from __future__ import annotations

import json
import logging
import os
import threading
from collections.abc import Callable
from urllib.parse import urlsplit

from sqlalchemy.orm import Session

from ..models import NotificationPref, PushSubscription
from ..models import now as utcnow
from ..repositories import DirectorRepo, NotificationPrefRepo, PushSubscriptionRepo
from .errors import Invalid, NotFound

log = logging.getLogger("studio.push")

# Ligados no celular por padrão: os que pedem ação. Os barulhentos ficam só no Correio.
PUSH_DEFAULT_ON = {
    "item_assigned", "task_assigned", "direct_message", "item_comment",
    "stage_ai_ready", "video_highlight", "item_blocked",
}
MAX_DEVICES = 10
TTL_S = 24 * 3600


# ---------------------------------------------------------------- chaves
def keys() -> dict:
    return {"public": os.getenv("VAPID_PUBLIC_KEY", "").strip(),
            "private": os.getenv("VAPID_PRIVATE_KEY", "").strip(),
            "subject": os.getenv("VAPID_SUBJECT", "").strip()}


def configured() -> bool:
    k = keys()
    return bool(k["public"] and k["private"])


def _subject() -> str:
    s = keys()["subject"] or "mailto:studio@example.com"
    return s if s.startswith(("mailto:", "https:")) else f"mailto:{s}"


# ---------------------------------------------------------------- envio (trocável nos testes)
class Gone(Exception):
    """O serviço de push diz que a inscrição não existe mais (404/410)."""


def _send_webpush(sub: dict, payload: str) -> None:
    from pywebpush import WebPushException, webpush

    try:
        webpush(subscription_info=sub, data=payload, vapid_private_key=keys()["private"],
                vapid_claims={"sub": _subject()}, ttl=TTL_S, timeout=10)
    except WebPushException as e:
        code = getattr(e.response, "status_code", None)
        if code in (404, 410):
            raise Gone(str(code)) from e
        raise RuntimeError(f"HTTP {code}" if code else str(e)[:150]) from e


sender: Callable[[dict, str], None] = _send_webpush


def _run_in_background(fn: Callable[[], None]) -> None:
    threading.Thread(target=fn, daemon=True).start()


runner: Callable[[Callable[[], None]], None] = _run_in_background


# ---------------------------------------------------------------- preferências
def wants(session: Session, director_ids: set[int], type_: str) -> set[int]:
    """Dos diretores (que já vão receber no Correio), quais querem este tipo no celular."""
    if not director_ids:
        return set()
    rows = {r.director_id: r.push for r in NotificationPrefRepo(session).list(
        NotificationPref.type == type_, NotificationPref.director_id.in_(director_ids))}
    default = type_ in PUSH_DEFAULT_ON
    return {d for d in director_ids if (rows.get(d) if rows.get(d) is not None else default)}


def types_for(session: Session, director_id: int) -> list[dict]:
    from .notifications import CATEGORIES, TYPES

    prefs = {p.type: p for p in NotificationPrefRepo(session).list(NotificationPref.director_id == director_id)}
    out = []
    for k, t in TYPES.items():
        p = prefs.get(k)
        mail_on = p.enabled if p else t["default"]
        push_on = p.push if p and p.push is not None else k in PUSH_DEFAULT_ON
        out.append({"key": k, "label": t["label"], "category": t["category"],
                    "category_label": CATEGORIES[t["category"]], "trigger": t["trigger"],
                    "mail": mail_on, "push": push_on, "push_default": k in PUSH_DEFAULT_ON})
    return out


def set_prefs(session: Session, director_id: int, prefs: dict[str, bool]) -> list[dict]:
    from .notifications import TYPES

    repo = NotificationPrefRepo(session)
    for k, on in prefs.items():
        if k not in TYPES:
            continue
        row = repo.get((director_id, k))
        if row:
            row.push = bool(on)
        else:
            repo.create(director_id=director_id, type=k, enabled=TYPES[k]["default"], push=bool(on))
    session.commit()
    return types_for(session, director_id)


# ---------------------------------------------------------------- serviços de push aceitos
# Só os serviços de push dos navegadores recebem requisições do servidor; sem esta lista, um endereço
# qualquer (https://servidor-interno/...) faria o Studio mandar requisições para onde o diretor quisesse.
PUSH_HOSTS = ("fcm.googleapis.com", "android.googleapis.com", "updates.push.services.mozilla.com",
              "push.services.mozilla.com", "web.push.apple.com")
PUSH_SUFFIXES = (".notify.windows.com", ".push.apple.com")


def endpoint_allowed(endpoint: str) -> bool:
    parts = urlsplit(endpoint or "")
    host = (parts.hostname or "").lower()
    if parts.scheme != "https" or not host:
        return False
    extra = {h.strip().lower() for h in os.getenv("PUSH_ALLOWED_HOSTS", "").split(",") if h.strip()}
    return host in PUSH_HOSTS or host in extra or host.endswith(PUSH_SUFFIXES)


# ---------------------------------------------------------------- aparelhos
def device_out(s: PushSubscription) -> dict:
    return {"id": s.id, "device": s.device or "Aparelho", "created_at": s.created_at,
            "last_sent_at": s.last_sent_at, "failures": s.failures, "last_error": s.last_error,
            "endpoint_tail": s.endpoint[-12:]}


def devices(session: Session, director_id: int) -> list[dict]:
    rows = PushSubscriptionRepo(session).list(PushSubscription.director_id == director_id)
    return [device_out(s) for s in sorted(rows, key=lambda s: s.id)]


def subscribe(session: Session, director_id: int, endpoint: str, p256dh: str, auth: str, device: str = "") -> dict:
    endpoint = (endpoint or "").strip()
    if not endpoint.startswith("https://"):
        raise Invalid("Inscrição inválida: o navegador não mandou um endereço de push.")
    if not endpoint_allowed(endpoint):
        raise Invalid("Inscrição recusada: o endereço não é de um serviço de push conhecido "
                      "(Chrome, Firefox, Safari ou Edge).")
    if not p256dh or not auth:
        raise Invalid("Inscrição inválida: faltam as chaves do navegador.")
    repo = PushSubscriptionRepo(session)
    row = repo.first(PushSubscription.endpoint == endpoint)
    if row:  # mesmo aparelho: atualiza (pode ter trocado de diretor no mesmo celular)
        row.director_id, row.p256dh, row.auth = director_id, p256dh, auth
        row.device, row.failures, row.last_error = (device or row.device)[:80], 0, ""
    else:
        if len(repo.list(PushSubscription.director_id == director_id)) >= MAX_DEVICES:
            raise Invalid(f"Limite de {MAX_DEVICES} aparelhos. Desative um antes.")
        row = repo.create(director_id=director_id, endpoint=endpoint[:800], p256dh=p256dh[:200],
                          auth=auth[:100], device=(device or "")[:80])
    session.commit()
    return device_out(row)


def unsubscribe(session: Session, director_id: int, sub_id: int | None = None, endpoint: str = "") -> None:
    repo = PushSubscriptionRepo(session)
    row = repo.get(sub_id) if sub_id else repo.first(PushSubscription.endpoint == endpoint)
    if not row or row.director_id != director_id:
        raise NotFound("Aparelho não encontrado.")
    session.delete(row)
    session.commit()


# ---------------------------------------------------------------- envio
def payload(title: str, body: str = "", link: str = "", tag: str = "") -> str:
    return json.dumps({"title": title[:120], "body": body[:240], "link": link or "#/mail", "tag": tag[:80]},
                      ensure_ascii=False)


def _deliver(bind, jobs: list[tuple[int, dict, str]]) -> dict:
    """Envia e grava o resultado de cada aparelho. jobs = (sub_id, subscription_info, payload)."""
    sent = failed = gone = 0
    results: dict[int, str | None] = {}
    for sid, info, data in jobs:
        try:
            if not endpoint_allowed(info.get("endpoint", "")):  # inscrição antiga fora da lista
                raise RuntimeError("endereço fora dos serviços de push aceitos")
            sender(info, data)
            results[sid] = None
            sent += 1
        except Gone:
            results[sid] = "gone"
            gone += 1
        except Exception as e:  # noqa: BLE001 - aviso nunca derruba nada
            results[sid] = str(e)[:200] or e.__class__.__name__
            failed += 1
    with Session(bind=bind) as s:
        for sid, err in results.items():
            row = s.get(PushSubscription, sid)
            if not row:
                continue
            if err == "gone":
                s.delete(row)
            elif err:
                row.failures, row.last_error = row.failures + 1, err
            else:
                row.last_sent_at, row.failures, row.last_error = utcnow(), 0, ""
        s.commit()
    if failed:
        log.warning("push: %s envio(s) falharam", failed)
    return {"sent": sent, "failed": failed, "removed": gone}


def _jobs(session: Session, director_ids: set[int], data: str) -> list[tuple[int, dict, str]]:
    if not director_ids:
        return []
    rows = PushSubscriptionRepo(session).list(PushSubscription.director_id.in_(director_ids))
    return [(r.id, {"endpoint": r.endpoint, "keys": {"p256dh": r.p256dh, "auth": r.auth}}, data) for r in rows]


def notify(session: Session, director_ids: set[int], type_: str, title: str, body: str = "",
           link: str = "", ref: str = "") -> int:
    """Chamado depois que o aviso entra no Correio. Nunca levanta erro."""
    try:
        if not configured():
            return 0
        jobs = _jobs(session, wants(session, set(director_ids), type_), payload(title, body, link, f"{type_}:{ref}" if ref else type_))
        if jobs:
            bind = session.get_bind()
            runner(lambda: _deliver(bind, jobs))
        return len(jobs)
    except Exception:
        log.exception("push: falha ao preparar envio")
        return 0


def send_test(session: Session, director_id: int) -> dict:
    if not configured():
        raise Invalid("O servidor ainda não tem as chaves de push (VAPID_PUBLIC_KEY e VAPID_PRIVATE_KEY).")
    me = DirectorRepo(session).get(director_id)
    jobs = _jobs(session, {director_id}, payload("Studio 16-bit", f"Teste de aviso para {me.name if me else 'você'}. Funcionou!", "#/settings", "teste"))
    if not jobs:
        raise Invalid("Nenhum aparelho ativado. Toque em \"Ativar neste aparelho\" primeiro.")
    return _deliver(session.get_bind(), jobs)


def status(session: Session, director_id: int) -> dict:
    return {"configured": configured(), "public_key": keys()["public"], "devices": devices(session, director_id),
            "types": types_for(session, director_id)}
