"""Engine e sessão SQLAlchemy. Trocar SQLite por PostgreSQL = trocar DATABASE_URL."""
from __future__ import annotations

from collections.abc import Iterator

from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from .config import DATA_DIR, settings


class Base(DeclarativeBase):
    pass


def make_engine(url: str) -> Engine:
    kwargs: dict = {}
    if url.startswith("sqlite"):
        if ":memory:" not in url:
            DATA_DIR.mkdir(parents=True, exist_ok=True)
        kwargs["connect_args"] = {"check_same_thread": False}
        if ":memory:" in url:
            from sqlalchemy.pool import StaticPool

            kwargs["poolclass"] = StaticPool
    engine = create_engine(url, **kwargs)
    if url.startswith("sqlite"):

        @event.listens_for(engine, "connect")
        def _fk_on(dbapi_conn, _):  # pragma: no cover - trivial
            cur = dbapi_conn.cursor()
            cur.execute("PRAGMA foreign_keys=ON")
            cur.close()

    return engine


engine = make_engine(settings.database_url)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


# Colunas adicionadas depois da primeira versão. create_all() não altera tabelas
# existentes, então bancos antigos recebem as colunas aqui (ADD COLUMN é portável).
# Em produção com PostgreSQL, prefira Alembic.
ADDED_COLUMNS = [
    ("production_items", "platform_id", "INTEGER"),
    ("tasks", "platform_id", "INTEGER"),
    ("snapshots", "platform_id", "INTEGER"),
    ("agent_runs", "steps", "TEXT"),
]


def migrate(bind: Engine) -> None:
    from sqlalchemy import inspect, text

    insp = inspect(bind)
    tables = set(insp.get_table_names())
    with bind.begin() as conn:
        for table, column, ddl in ADDED_COLUMNS:
            if table in tables and column not in {c["name"] for c in insp.get_columns(table)}:
                conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {column} {ddl}"))


def init_db(bind: Engine | None = None) -> None:
    from . import models  # noqa: F401  (registra as tabelas)

    bind = bind or engine
    Base.metadata.create_all(bind=bind)
    migrate(bind)


def get_session() -> Iterator[Session]:
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()
