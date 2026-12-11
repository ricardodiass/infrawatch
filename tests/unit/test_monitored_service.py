import pytest
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.database import Base, build_engine
from app.models import MonitoredService


@pytest.fixture
def session():
    engine = build_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine)

    with Session(engine) as db:
        yield db

    engine.dispose()


def test_service_uses_default_values(session):
    service = MonitoredService(
        name="Public API",
        url="https://api.example.com",
    )

    session.add(service)
    session.commit()

    assert service.id is not None
    assert service.is_active is True
    assert service.interval_seconds == 60
    assert service.created_at is not None
    assert service.updated_at is not None


def test_service_accepts_custom_values(session):
    service = MonitoredService(
        name="Internal API",
        url="https://internal.example.com",
        is_active=False,
        interval_seconds=120,
    )

    session.add(service)
    session.commit()

    assert service.is_active is False
    assert service.interval_seconds == 120


@pytest.mark.parametrize(
    "values",
    [
        {"name": "   "},
        {"url": "   "},
        {"interval_seconds": 0},
        {"interval_seconds": -1},
    ],
)
def test_database_rejects_invalid_values(session, values):
    data = {
        "name": "Test API",
        "url": "https://api.example.com",
        **values,
    }

    session.add(MonitoredService(**data))

    with pytest.raises(IntegrityError):
        session.commit()
