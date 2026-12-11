import pytest
from sqlalchemy.orm import Session

from app.core.database import Base, build_engine
from app.schemas.monitored_service import (
    MonitoredServiceCreate,
    MonitoredServiceUpdate,
)
from app.services.monitored_services import (
    create_monitored_service,
    delete_monitored_service,
    get_monitored_service,
    list_monitored_services,
    update_monitored_service,
)


@pytest.fixture
def db_session():
    engine = build_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine)

    with Session(engine) as session:
        yield session

    engine.dispose()


def create_service(db_session, name="Public API"):
    return create_monitored_service(
        db_session,
        MonitoredServiceCreate(
            name=name,
            url="https://api.example.com",
        ),
    )


def test_create_monitored_service(db_session):
    service = create_service(db_session)

    assert service.id is not None
    assert service.name == "Public API"
    assert service.url == "https://api.example.com/"
    assert service.is_active is True
    assert service.interval_seconds == 60


def test_list_monitored_services(db_session):
    create_service(db_session, "API A")
    create_service(db_session, "API B")
    create_service(db_session, "API C")

    services = list_monitored_services(db_session)

    assert len(services) == 3
    assert [service.name for service in services] == [
        "API A",
        "API B",
        "API C",
    ]


def test_list_monitored_services_with_pagination(db_session):
    create_service(db_session, "API A")
    create_service(db_session, "API B")
    create_service(db_session, "API C")

    services = list_monitored_services(
        db_session,
        offset=1,
        limit=1,
    )

    assert len(services) == 1
    assert services[0].name == "API B"


def test_get_monitored_service(db_session):
    service = create_service(db_session)

    result = get_monitored_service(db_session, service.id)

    assert result is not None
    assert result.id == service.id


def test_get_monitored_service_returns_none_when_missing(db_session):
    assert get_monitored_service(db_session, 999) is None


def test_update_monitored_service(db_session):
    service = create_service(db_session)

    updated = update_monitored_service(
        db_session,
        service,
        MonitoredServiceUpdate(
            name="Updated API",
            interval_seconds=120,
            is_active=False,
        ),
    )

    assert updated.name == "Updated API"
    assert updated.interval_seconds == 120
    assert updated.is_active is False
    assert updated.url == "https://api.example.com/"


def test_update_monitored_service_url(db_session):
    service = create_service(db_session)

    updated = update_monitored_service(
        db_session,
        service,
        MonitoredServiceUpdate(
            url="https://new-api.example.com",
        ),
    )

    assert updated.url == "https://new-api.example.com/"


def test_delete_monitored_service(db_session):
    service = create_service(db_session)
    service_id = service.id

    delete_monitored_service(db_session, service)

    assert get_monitored_service(db_session, service_id) is None
