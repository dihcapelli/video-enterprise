"""Gera o par de chaves VAPID para os avisos no celular (web push).

Uso (uma vez só):
    python tools/gerar_chaves_push.py
Copie as linhas para o .env (local) e para Environment no painel do Render.
Guarde a chave privada como senha: quem tiver ela consegue mandar avisos para os aparelhos inscritos.
"""
from __future__ import annotations

import base64

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec


def b64url(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def gerar() -> tuple[str, str]:
    key = ec.generate_private_key(ec.SECP256R1())
    private = key.private_numbers().private_value.to_bytes(32, "big")
    public = key.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    return b64url(public), b64url(private)


if __name__ == "__main__":
    pub, priv = gerar()
    print("# Avisos no celular (web push)")
    print(f"VAPID_PUBLIC_KEY={pub}")
    print(f"VAPID_PRIVATE_KEY={priv}")
    print("VAPID_SUBJECT=mailto:troque-pelo-seu-email@exemplo.com")
