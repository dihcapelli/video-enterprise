#!/usr/bin/env python3
"""Inicia o Studio 16-bit.

    python run.py            ->  http://localhost:8000
    python run.py --open     ->  idem, e abre o navegador quando o servidor estiver pronto

Se o Studio já estiver rodando na porta, apenas abre o navegador (evita dois
servidores no mesmo banco). Se a porta estiver ocupada por outro programa,
usa a próxima livre.
"""
from __future__ import annotations

import argparse
import json
import os
import socket
import sys
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent
BACKEND = ROOT / "backend"
sys.path.insert(0, str(BACKEND))


def is_studio(port: int) -> bool:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/health", timeout=1) as r:
            return json.load(r).get("status") == "ok"
    except Exception:
        return False


def port_free(host: str, port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        try:
            s.bind((host, port))
            return True
        except OSError:
            return False


def open_when_ready(url: str, port: int) -> None:
    def _wait():
        for _ in range(120):
            if is_studio(port):
                webbrowser.open(url)
                return
            time.sleep(0.25)

    threading.Thread(target=_wait, daemon=True).start()


def main() -> None:
    ap = argparse.ArgumentParser(description="Studio 16-bit")
    ap.add_argument("--open", action="store_true", help="abre o navegador automaticamente")
    ap.add_argument("--host", default=os.getenv("HOST", "127.0.0.1"))
    ap.add_argument("--port", type=int, default=int(os.getenv("PORT", "8000")))
    args = ap.parse_args()
    want_open = args.open or os.getenv("OPEN_BROWSER") == "1"

    port = args.port
    if is_studio(port):
        url = f"http://localhost:{port}"
        print(f"O Studio ja esta rodando em {url}")
        if want_open:
            webbrowser.open(url)
        return
    bind_host = "0.0.0.0" if args.host == "0.0.0.0" else args.host
    if not port_free(bind_host, port):
        for candidate in range(port + 1, port + 50):
            if port_free(bind_host, candidate):
                print(f"Porta {port} ocupada; usando {candidate}.")
                port = candidate
                break

    url = f"http://localhost:{port}"
    print("=" * 52)
    print("  STUDIO 16-BIT")
    print(f"  Acesse: {url}")
    if args.host == "0.0.0.0":
        print("  Na rede local: http://<IP-desta-maquina>:%d" % port)
    print("  Para encerrar, feche esta janela (ou Ctrl+C).")
    print("=" * 52)
    if want_open:
        open_when_ready(url, port)

    import uvicorn

    uvicorn.run(
        "app.main:app",
        host=args.host,
        port=port,
        reload=os.getenv("RELOAD", "0") == "1",
        app_dir=str(BACKEND),
        log_level=os.getenv("LOG_LEVEL", "warning"),
    )


if __name__ == "__main__":
    main()
