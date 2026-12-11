import asyncio

import httpx
import pytest
from pydantic import SecretStr
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.core.database import Base, get_db
from app.core.settings import Settings, get_settings
from app.main import app

TEST_API_KEY = "a" * 64


@pytest.fixture
def client():
    engine = create_engine(
        "sqlite+pysqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)

    def override_get_db():
        with Session(engine) as db:
            yield db

    configured_key = TEST_API_KEY

    def override_get_settings():
        return Settings(
            _env_file=None,
            api_key=SecretStr(configured_key),
        )

    previous_db = app.dependency_overrides.get(get_db)
    previous_settings = app.dependency_overrides.get(get_settings)
    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_settings] = override_get_settings

    async def send_request(method, path, **kwargs):
        transport = httpx.ASGITransport(app=app)

        async with httpx.AsyncClient(
            transport=transport,
            base_url="http://test",
        ) as test_client:
            return await test_client.request(method, path, **kwargs)

    def request(
        method,
        path,
        *,
        authenticated=True,
        api_key_configured=True,
        **kwargs,
    ):
        nonlocal configured_key
        configured_key = TEST_API_KEY if api_key_configured else ""

        headers = dict(kwargs.pop("headers", {}))

        if authenticated:
            headers.setdefault("X-API-Key", TEST_API_KEY)

        kwargs["headers"] = headers
        return asyncio.run(send_request(method, path, **kwargs))

    try:
        yield request
    finally:
        if previous_db is None:
            app.dependency_overrides.pop(get_db, None)
        else:
            app.dependency_overrides[get_db] = previous_db

        if previous_settings is None:
            app.dependency_overrides.pop(get_settings, None)
        else:
            app.dependency_overrides[get_settings] = previous_settings

        engine.dispose()


def service_payload(name="Public API"):
    return {
        "name": name,
        "url": "https://api.example.com",
    }


def test_services_reject_missing_or_invalid_api_key(client):
    missing_key = client("GET", "/services", authenticated=False)
    invalid_key = client(
        "GET",
        "/services",
        authenticated=False,
        headers={"X-API-Key": "invalid"},
    )

    assert missing_key.status_code == 401
    assert invalid_key.status_code == 401


def test_services_are_unavailable_without_configured_api_key(client):
    response = client("GET", "/services", api_key_configured=False)

    assert response.status_code == 503
    assert response.json() == {
        "detail": "API authentication is not configured."
    }


def test_create_and_get_service(client):
    response = client("POST", "/services", json=service_payload())

    assert response.status_code == 201

    service = response.json()
    assert service["id"] is not None
    assert service["name"] == "Public API"
    assert service["url"] == "https://api.example.com/"
    assert service["is_active"] is True

    detail = client("GET", f"/services/{service['id']}")

    assert detail.status_code == 200
    assert detail.json()["id"] == service["id"]


def test_list_services_with_pagination(client):
    for name in ["API A", "API B", "API C"]:
        response = client("POST", "/services", json=service_payload(name))
        assert response.status_code == 201

    response = client("GET", "/services", params={"offset": 1, "limit": 1})

    assert response.status_code == 200
    assert len(response.json()) == 1
    assert response.json()[0]["name"] == "API B"


def test_list_services_rejects_invalid_pagination(client):
    response = client("GET", "/services", params={"offset": -1})

    assert response.status_code == 422


def test_update_service(client):
    created = client("POST", "/services", json=service_payload())
    service_id = created.json()["id"]

    response = client(
        "PATCH",
        f"/services/{service_id}",
        json={"name": "Updated API", "is_active": False},
    )

    assert response.status_code == 200
    assert response.json()["name"] == "Updated API"
    assert response.json()["is_active"] is False
    assert response.json()["url"] == "https://api.example.com/"


def test_update_rejects_empty_body(client):
    created = client("POST", "/services", json=service_payload())
    service_id = created.json()["id"]

    response = client("PATCH", f"/services/{service_id}", json={})

    assert response.status_code == 422


def test_delete_service(client):
    created = client("POST", "/services", json=service_payload())
    service_id = created.json()["id"]

    response = client("DELETE", f"/services/{service_id}")

    assert response.status_code == 204
    assert response.content == b""

    detail = client("GET", f"/services/{service_id}")
    assert detail.status_code == 404


def test_service_not_found(client):
    assert client("GET", "/services/999").status_code == 404
    assert client("PATCH", "/services/999", json={"name": "Updated"}).status_code == 404
    assert client("DELETE", "/services/999").status_code == 404


@pytest.mark.parametrize(
    "payload",
    [
        {"name": "", "url": "https://api.example.com"},
        {"name": "Invalid API", "url": "ftp://api.example.com"},
        {"name": "Invalid API", "url": "https://user:pass@api.example.com"},
        {
            "name": "Invalid API",
            "url": "https://api.example.com",
            "interval_seconds": 0,
        },
    ],
)
def test_create_rejects_invalid_payloads(client, payload):
    response = client("POST", "/services", json=payload)

    assert response.status_code == 422
