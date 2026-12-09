"""Configuração via variáveis de ambiente (12-factor), com defaults para uso local."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[2]
DATA_DIR = ROOT_DIR / "data"
FRONTEND_DIR = ROOT_DIR / "frontend"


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
    max_directors: int = 3


settings = Settings()
