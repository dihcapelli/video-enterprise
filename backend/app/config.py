"""Configuração via variáveis de ambiente (12-factor), com defaults para uso local."""
from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[2]
DATA_DIR = ROOT_DIR / "data"
FRONTEND_DIR = ROOT_DIR / "frontend"


def load_dotenv(path: Path = ROOT_DIR / ".env") -> None:
    """Carrega um arquivo .env simples (CHAVE=valor) sem sobrescrever variáveis já definidas."""
    if not path.is_file():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key, value = key.strip().removeprefix("export ").strip(), value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        elif value.startswith("#"):
            value = ""  # CHAVE=   # comentário  → vazio
        else:
            value = re.split(r"\s+#", value, maxsplit=1)[0].strip()  # tira o comentário no fim da linha
        os.environ.setdefault(key, value)


load_dotenv()


def _split(value: str) -> list[str]:
    return [v.strip() for v in value.split(",") if v.strip()]


@dataclass(frozen=True)
class Settings:
    database_url: str = field(
        default_factory=lambda: os.getenv("DATABASE_URL", f"sqlite:///{DATA_DIR / 'studio.db'}")
    )
    # Origens liberadas para um frontend desacoplado (ex.: app Capacitor, outro domínio).
    cors_origins: list[str] = field(
        default_factory=lambda: _split(os.getenv("CORS_ORIGINS", "capacitor://localhost,http://localhost"))
    )
    serve_frontend: bool = field(default_factory=lambda: os.getenv("SERVE_FRONTEND", "1") == "1")
    seed_demo: bool = field(default_factory=lambda: os.getenv("SEED_DEMO", "1") == "1")


settings = Settings()
