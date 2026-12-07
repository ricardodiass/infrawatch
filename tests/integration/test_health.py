import asyncio

import httpx
import pytest
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.database import build_engine, get_db
from app.main import app


@pytest.fixture
def client():
    engine = build_engine("sqlite+pysqlite:///:memory:")

    def override_get_db():
        with Session(engine) as db:
            yield db

    previous = app.dependency_overrides.get(get_db)
    app.dependency_overrides[get_db] = override_get_db

    async def send_request(method: str, path: str):
        transport = httpx.ASGITransport(app=app)

        async with httpx.AsyncClient(
            transport=transport,
            base_url="http://test",
        ) as test_client:
            return await test_client.request(method, path)

    def request(method: str, path: str):
        return asyncio.run(send_request(method, path))

    try:
        yield request
    finally:
        if previous is None:
            app.dependency_overrides.pop(get_db, None)
        else:
            app.dependency_overrides[get_db] = previous

        engine.dispose()


def test_health_endpoint(client):
    response = client("GET", "/health")

    assert response.status_code == 200
    assert response.json() == {"status": "healthy"}


def test_readiness_endpoint(client):
    response = client("GET", "/health/ready")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ready",
        "database": "available",
    }


def test_readiness_returns_503_when_database_fails(client):
    class UnavailableSession:
        def execute(self, statement):
            raise SQLAlchemyError("Database unavailable")

    def override_unavailable_db():
        yield UnavailableSession()

    previous = app.dependency_overrides[get_db]
    app.dependency_overrides[get_db] = override_unavailable_db

    try:
        response = client("GET", "/health/ready")
    finally:
        app.dependency_overrides[get_db] = previous

    assert response.status_code == 503
    assert response.json() == {"detail": "Database unavailable"}
