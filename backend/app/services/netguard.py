"""Proteção contra SSRF nas requisições que os diretores configuram (agentes webhook).

Por padrão, um webhook só alcança endereços públicos da internet. Destinos internos (127.0.0.1, rede
privada 10/172.16/192.168, IPv6 local) só com WEBHOOK_ALLOW_PRIVATE=1 no .env (ex.: n8n ou Ollama na
mesma máquina, numa instalação local). Link-local (169.254.x.x, onde ficam os metadados das nuvens),
multicast e endereços reservados ficam sempre bloqueados. Redirecionamentos passam pela mesma checagem.
"""
from __future__ import annotations

import ipaddress
import os
import socket
import urllib.request
from urllib.parse import urlsplit

from .errors import Invalid


def private_allowed() -> bool:
    return os.getenv("WEBHOOK_ALLOW_PRIVATE", "0") == "1"


def _blocked(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> str | None:
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    if ip.is_link_local or ip.is_multicast or ip.is_unspecified or (ip.is_reserved and not ip.is_private):
        return "endereço reservado/local da nuvem"
    if (ip.is_loopback or ip.is_private) and not private_allowed():
        return "endereço interno (este servidor ou a rede privada)"
    return None


def check_url(url: str) -> None:
    """Levanta Invalid se a URL apontar para um destino bloqueado."""
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise Invalid("URL do webhook inválida (use http:// ou https://)")
    try:
        infos = socket.getaddrinfo(parts.hostname, parts.port or (443 if parts.scheme == "https" else 80), proto=socket.IPPROTO_TCP)
    except socket.gaierror as e:
        raise Invalid(f"Não foi possível encontrar o endereço {parts.hostname}") from e
    for info in infos:
        why = _blocked(ipaddress.ip_address(info[4][0].split("%")[0]))
        if why:
            hint = "" if "nuvem" in why else " Numa instalação local, libere com WEBHOOK_ALLOW_PRIVATE=1 no .env."
            raise Invalid(f"Webhook bloqueado: {parts.hostname} é um {why}.{hint}")


class _SafeRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        check_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def safe_urlopen(req: urllib.request.Request, timeout: float):
    check_url(req.full_url)
    return urllib.request.build_opener(_SafeRedirect).open(req, timeout=timeout)
