"""Engine e sessão SQLAlchemy. Trocar SQLite por PostgreSQL = trocar DATABASE_URL."""
from __future__ import annotations

from collections.abc import Iterator

from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from .config import DATA_DIR, settings


class Base(DeclarativeBase):
    pass


def normalize_url(url: str) -> str:
    """Aceita as URLs copiadas de painéis (Supabase, Neon, Render...).

    - postgres:// e postgresql:// viram postgresql+psycopg:// (driver psycopg 3);
    - senha com caracteres especiais (@ : / # ? %) é codificada automaticamente.
    """
    from urllib.parse import quote, unquote

    url = url.strip()
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            url = "postgresql+psycopg://" + url[len(prefix):]
    if not url.startswith("postgresql") or "://" not in url:
        return url
    scheme, rest = url.split("://", 1)
    slash = rest.find("/", rest.rfind("@") + 1)
    authority, tail = (rest, "") if slash < 0 else (rest[:slash], rest[slash:])
    if "@" not in authority:
        return url
    creds, host = authority.rsplit("@", 1)  # o host vem depois do ÚLTIMO @
    user, sep, password = creds.partition(":")
    if sep:
        creds = f"{user}:{quote(unquote(password), safe='')}"
    return f"{scheme}://{creds}@{host}{tail}"


def make_engine(url: str) -> Engine:
    url = normalize_url(url)
    kwargs: dict = {}
    if url.startswith("postgresql"):
        # poolers (Supabase/PgBouncer) derrubam conexões ociosas: testa antes de usar e recicla
        kwargs.update(pool_pre_ping=True, pool_recycle=300, pool_size=5, max_overflow=5)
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
    ("directors", "appearance", "TEXT"),
    ("directors", "password_hash", "VARCHAR(255)"),
    ("tasks", "created_by", "INTEGER"),
    ("production_items", "published_url", "VARCHAR(300) NOT NULL DEFAULT ''"),
    ("production_items", "published_at", "DATE"),
    ("pipeline_stages", "agent_id", "INTEGER"),
    ("channels", "briefing", "TEXT NOT NULL DEFAULT '{}'"),
    ("production_items", "format", "VARCHAR(20) NOT NULL DEFAULT ''"),
    ("production_items", "published_url_short", "VARCHAR(300) NOT NULL DEFAULT ''"),
    ("radar_videos", "category", "VARCHAR(5) NOT NULL DEFAULT ''"),
    ("radar_searches", "min_ratio_short", "FLOAT NOT NULL DEFAULT 10"),
    ("radar_searches", "ai_check", "BOOLEAN NOT NULL DEFAULT TRUE"),
    ("notification_prefs", "push", "BOOLEAN"),
    ("production_items", "planned_publish_date", "DATE"),
    ("channel_platforms", "posts_per_week", "INTEGER"),
    ("production_items", "checklist_json", "TEXT NOT NULL DEFAULT ''"),
    ("production_items", "parent_id", "INTEGER REFERENCES production_items(id) ON DELETE SET NULL"),
]


def migrate(bind: Engine) -> None:
    from sqlalchemy import inspect, text

    insp = inspect(bind)
    tables = set(insp.get_table_names())
    with bind.begin() as conn:
        for table, column, ddl in ADDED_COLUMNS:
            if table in tables and column not in {c["name"] for c in insp.get_columns(table)}:
                conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {column} {ddl}"))
    create_missing_indexes(bind)
    if bind.dialect.name == "postgresql":
        protect_tables(bind)


def create_missing_indexes(bind: Engine) -> None:
    """Cria os índices declarados nos models que ainda não existem (create_all só cria em tabelas novas)."""
    from sqlalchemy import inspect

    insp = inspect(bind)
    tables = set(insp.get_table_names())
    for table in Base.metadata.sorted_tables:
        if table.name not in tables:
            continue
        have = {i["name"] for i in insp.get_indexes(table.name)}
        cols = {c["name"] for c in insp.get_columns(table.name)}
        for idx in table.indexes:
            # só cria se o banco já tem todas as colunas (banco muito antigo: o índice espera, o Studio sobe)
            if idx.name and idx.name not in have and {c.name for c in idx.columns} <= cols:
                idx.create(bind, checkfirst=True)


def protect_tables(bind: Engine) -> None:
    """Postgres (Supabase): liga o RLS em toda tabela do schema public que ainda não tem.

    O Studio entra como dono das tabelas e não é afetado; a API do Supabase (chave anon/authenticated)
    fica sem acesso. Desfazer, se um dia precisar: ALTER TABLE <tabela> DISABLE ROW LEVEL SECURITY.
    """
    from sqlalchemy import text

    with bind.begin() as conn:
        names = conn.execute(text(
            "SELECT c.relname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
            "WHERE n.nspname = 'public' AND c.relkind = 'r' AND NOT c.relrowsecurity "
            "AND pg_get_userbyid(c.relowner) = current_user")).scalars().all()
        for name in names:
            conn.execute(text(f'ALTER TABLE public."{name}" ENABLE ROW LEVEL SECURITY'))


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
