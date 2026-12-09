import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.db import Base, get_session, make_engine  # noqa: E402
from app.main import bootstrap, create_app  # noqa: E402


@pytest.fixture()
def client():
    engine = make_engine("sqlite:///:memory:")
    from app import models  # noqa: F401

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
        yield c
