"""Leitura do .env: comentários no fim da linha (como no .env.example) não entram no valor."""
from app.config import load_dotenv


def test_dotenv_inline_comments(tmp_path, monkeypatch):
    env = tmp_path / ".env"
    env.write_text(
        "# comentário\n"
        "T_MODE=local                       # local (Ollama) | api\n"
        "T_EMPTY=                    # ex.: https://seu-provedor/v1\n"
        "T_URL=https://x.com/a#b\n"
        'T_QUOTED="valor # com cerquilha"\n'
        "export T_EXP=1\n"
        "T_KEY=AIzaABC\r\n",
        encoding="utf-8",
    )
    for k in ("T_MODE", "T_EMPTY", "T_URL", "T_QUOTED", "T_EXP", "T_KEY"):
        monkeypatch.delenv(k, raising=False)
    load_dotenv(env)
    import os

    assert os.environ["T_MODE"] == "local" and os.environ["T_EMPTY"] == ""
    assert os.environ["T_URL"] == "https://x.com/a#b"  # # sem espaço antes faz parte do valor
    assert os.environ["T_QUOTED"] == "valor # com cerquilha" and os.environ["T_EXP"] == "1"
    assert os.environ["T_KEY"] == "AIzaABC"
    for k in ("T_MODE", "T_EMPTY", "T_URL", "T_QUOTED", "T_EXP", "T_KEY"):
        monkeypatch.delenv(k, raising=False)


def test_protect_tables_only_runs_on_postgres(monkeypatch):
    """No SQLite o migrate não tenta ligar RLS (só existe no Postgres)."""
    from sqlalchemy import create_engine

    from app import db

    called = []
    monkeypatch.setattr(db, "protect_tables", lambda bind: called.append(bind))
    eng = create_engine("sqlite://")
    db.init_db(eng)
    assert called == []
