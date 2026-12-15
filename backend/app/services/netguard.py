"""Proteção contra SSRF nas requisições que os diretores configuram (agentes webhook e Motor LLM).

Por padrão, uma requisição só alcança endereços públicos da internet. Destinos internos (127.0.0.1, rede
privada 10/172.16/192.168, IPv6 local) só com WEBHOOK_ALLOW_PRIVATE=1 no .env (ex.: n8n ou Ollama na
mesma máquina, numa instalação local). Link-local (169.254.x.x, onde ficam os metadados das nuvens),
multicast e endereços reservados ficam sempre bloqueados. Redirecionamentos passam pela mesma checagem.

O endereço é resolvido uma vez, conferido e a conexão é aberta nesse mesmo IP (com o nome original no
Host e no certificado TLS). Assim um domínio não consegue responder um IP público na conferência e um
interno na hora de conectar (DNS rebinding).
"""
from __future__ import annotations

import http.client
import ipaddress
import os
import socket
import urllib.request
from functools import partial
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


def resolve_checked(host: str, port: int) -> str:
    """Resolve o nome, recusa se algum IP for bloqueado e devolve o IP em que a conexão deve ser aberta."""
    try:
        infos = socket.getaddrinfo(host, port, proto=socket.IPPROTO_TCP)
    except socket.gaierror as e:
        raise Invalid(f"Não foi possível encontrar o endereço {host}") from e
    if not infos:
        raise Invalid(f"Não foi possível encontrar o endereço {host}")
    for info in infos:
        why = _blocked(ipaddress.ip_address(info[4][0].split("%")[0]))
        if why:
            hint = "" if "nuvem" in why else " Numa instalação local, libere com WEBHOOK_ALLOW_PRIVATE=1 no .env."
            raise Invalid(f"Endereço bloqueado: {host} é um {why}.{hint}")
    return infos[0][4][0]


def check_url(url: str) -> None:
    """Levanta Invalid se a URL apontar para um destino bloqueado."""
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise Invalid("URL inválida (use http:// ou https://)")
    resolve_checked(parts.hostname, parts.port or (443 if parts.scheme == "https" else 80))


# ---------------------------------------------------------------- conexão presa ao IP conferido
class _PinnedHTTPConnection(http.client.HTTPConnection):
    def __init__(self, *args, pinned_ip: str, **kwargs):
        super().__init__(*args, **kwargs)
        self._pinned_ip = pinned_ip

    def connect(self):
        self.sock = socket.create_connection((self._pinned_ip, self.port), self.timeout, self.source_address)


class _PinnedHTTPSConnection(http.client.HTTPSConnection):
    def __init__(self, *args, pinned_ip: str, **kwargs):
        super().__init__(*args, **kwargs)
        self._pinned_ip = pinned_ip

    def connect(self):
        sock = socket.create_connection((self._pinned_ip, self.port), self.timeout, self.source_address)
        self.sock = self._context.wrap_socket(sock, server_hostname=self.host)  # certificado do nome original


def _pinned(req: urllib.request.Request, default_port: int) -> str:
    parts = urlsplit(req.full_url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise Invalid("URL inválida (use http:// ou https://)")
    return resolve_checked(parts.hostname, parts.port or default_port)


class _GuardedHTTPHandler(urllib.request.HTTPHandler):
    def http_open(self, req):
        return self.do_open(partial(_PinnedHTTPConnection, pinned_ip=_pinned(req, 80)), req)


class _GuardedHTTPSHandler(urllib.request.HTTPSHandler):
    def https_open(self, req):
        return self.do_open(partial(_PinnedHTTPSConnection, pinned_ip=_pinned(req, 443)), req,
                            context=self._context)


class _SafeRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        check_url(newurl)  # aviso claro antes de seguir; a conexão nova passa de novo pelo IP conferido
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _opener() -> urllib.request.OpenerDirector:
    # Sem proxy de ambiente: com proxy, a conexão iria para o proxy e o IP conferido não valeria.
    return urllib.request.build_opener(urllib.request.ProxyHandler({}), _GuardedHTTPHandler(),
                                       _GuardedHTTPSHandler(), _SafeRedirect())


def safe_urlopen(req: urllib.request.Request, timeout: float):
    check_url(req.full_url)
    return _opener().open(req, timeout=timeout)
