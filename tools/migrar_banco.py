"""Copia todos os dados do Studio de um banco para outro (ex.: SQLite local -> Supabase/PostgreSQL).

Uso (na pasta do Studio):
    python tools/migrar_banco.py                      # data/studio.db -> DATABASE_URL do .env
    python tools/migrar_banco.py --para "postgresql://usuario:senha@host:5432/postgres"
    python tools/migrar_banco.py --de "sqlite:///outro.db" --para "..." --substituir

No modo portátil (Windows): runtime\\python\\python.exe tools\\migrar_banco.py

- Cria as tabelas no destino se não existirem.
- Recusa copiar para um destino que já tem dados, a menos que use --substituir
  (que APAGA os dados do Studio no destino antes de copiar).
- Mantém os ids e ajusta as sequências do PostgreSQL ao final.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app import models  # noqa: F401  (registra as tabelas)
from app.config import DATA_DIR
from app.db import Base, init_db, make_engine, normalize_url
from sqlalchemy import Integer, func, select, text


def _mask(url: str) -> str:
    from sqlalchemy.engine import make_url

    return make_url(normalize_url(url)).render_as_string(hide_password=True)


def main() -> int:
    import os

    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--de", default=f"sqlite:///{DATA_DIR / 'studio.db'}", help="banco de origem (padrão: data/studio.db)")
    ap.add_argument("--para", default=os.getenv("DATABASE_URL", ""), help="banco de destino (padrão: DATABASE_URL do .env)")
    ap.add_argument("--substituir", action="store_true", help="apaga os dados do Studio no destino antes de copiar")
    args = ap.parse_args()

    if not args.para:
        print("Informe o destino com --para ou defina DATABASE_URL no arquivo .env")
        return 2
    if normalize_url(args.de) == normalize_url(args.para):
        print("Origem e destino são o mesmo banco.")
        return 2
    if args.de.startswith("sqlite:///") and not Path(args.de.replace("sqlite:///", "", 1)).exists():
        print(f"Banco de origem não encontrado: {args.de}")
        return 2

    src, dst = make_engine(args.de), make_engine(args.para)
    print(f"Origem : {_mask(args.de)}\nDestino: {_mask(args.para)}")
    init_db(src)  # garante colunas novas na origem (bancos antigos)
    init_db(dst)
    tables = Base.metadata.sorted_tables  # ordem que respeita as chaves estrangeiras

    with dst.connect() as conn:
        existing = sum(conn.scalar(select(func.count()).select_from(t)) or 0
                       for t in tables if t.name not in ("app_settings",))
    if existing and not args.substituir:
        print(f"O destino já tem {existing} registro(s). Use --substituir para apagar e copiar de novo.")
        return 1

    with src.connect() as s, dst.begin() as d:
        if args.substituir:
            for t in reversed(tables):
                d.execute(t.delete())
        for t in tables:
            rows = [dict(r._mapping) for r in s.execute(select(t))]
            if rows:
                for i in range(0, len(rows), 500):
                    d.execute(t.insert(), rows[i:i + 500])
            print(f"  {t.name:<22} {len(rows):>6}")
        if dst.dialect.name == "postgresql":
            for t in tables:
                pk = list(t.primary_key.columns)
                if len(pk) == 1 and isinstance(pk[0].type, Integer):
                    col = pk[0].name
                    d.execute(text(f"SELECT setval(pg_get_serial_sequence('{t.name}', '{col}'), "
                                   f"COALESCE((SELECT MAX({col}) FROM {t.name}), 1), "
                                   f"(SELECT MAX({col}) FROM {t.name}) IS NOT NULL)"))
    print("Pronto! Dados copiados. Inicie o Studio com DATABASE_URL apontando para o destino.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
