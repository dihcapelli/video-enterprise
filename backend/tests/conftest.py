import os
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.db import Base, get_session, make_engine
from app.main import bootstrap, create_app

PASSWORD = "senha123"


def login_as(client, director_id: int, password: str = PASSWORD) -> dict:
    r = client.post("/api/auth/login", json={"director_id": director_id, "password": password})
    assert r.status_code == 200, r.text
    client.headers["Authorization"] = f"Bearer {r.json()['token']}"
    return r.json()


@pytest.fixture()
def client():
    # TEST_DATABASE_URL=postgresql+psycopg://... roda a suíte num PostgreSQL descartável
    url = os.getenv("TEST_DATABASE_URL", "sqlite:///:memory:")
    engine = make_engine(url)
    from app import models  # noqa: F401

    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    bootstrap(Session, demo=False)

    app = create_app(auto_init=False)

    def _session():
        s = Session()
        try:
            yield s
        finally:
            s.close()

    app.dependency_overrides[get_session] = _session
    with TestClient(app) as c:
        # Toda a API (exceto escritório/login) exige diretor logado: entra como um diretor de teste.
        login_as(c, c.post("/api/directors", json={"name": "Teste", "password": PASSWORD}).json()["id"])
        yield c
    engine.dispose()
