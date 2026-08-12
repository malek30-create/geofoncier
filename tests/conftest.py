import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.main import app
from app.database import engine, Base


@pytest.fixture(scope="session", autouse=True)
def setup_database():
    Base.metadata.create_all(bind=engine)
    yield


@pytest.fixture(autouse=True)
def clean_table():
    """Vide la table avant chaque test pour l'isolation (DB de test dédiée recommandée)."""
    with engine.begin() as conn:
        conn.execute(text("TRUNCATE TABLE parcelles RESTART IDENTITY"))
    yield


@pytest.fixture
def client():
    return TestClient(app)
