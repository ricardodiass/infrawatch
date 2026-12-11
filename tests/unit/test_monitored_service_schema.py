from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from app.schemas.monitored_service import (
    MonitoredServiceCreate,
    MonitoredServiceRead,
    MonitoredServiceUpdate,
)


def test_create_uses_default_values():
    service = MonitoredServiceCreate(
        name="Public API",
        url="https://api.example.com",
    )

    assert service.name == "Public API"
    assert service.is_active is True
    assert service.interval_seconds == 60


def test_create_trims_service_name():
    service = MonitoredServiceCreate(
        name="  Public API  ",
        url="https://api.example.com",
    )

    assert service.name == "Public API"


@pytest.mark.parametrize(
    "url",
    [
        "ftp://api.example.com",
        "https://user:password@api.example.com",
        "invalid-url",
    ],
)
def test_create_rejects_invalid_urls(url):
    with pytest.raises(ValidationError):
        MonitoredServiceCreate(name="Public API", url=url)


@pytest.mark.parametrize("name", ["", " ", "   "])
def test_create_rejects_empty_names(name):
    with pytest.raises(ValidationError):
        MonitoredServiceCreate(
            name=name,
            url="https://api.example.com",
        )


@pytest.mark.parametrize("interval", [0, -1, 3601])
def test_create_rejects_invalid_intervals(interval):
    with pytest.raises(ValidationError):
        MonitoredServiceCreate(
            name="Public API",
            url="https://api.example.com",
            interval_seconds=interval,
        )


def test_update_accepts_partial_data():
    update = MonitoredServiceUpdate(is_active=False)

    assert update.model_dump(exclude_unset=True) == {
        "is_active": False,
    }


@pytest.mark.parametrize(
    "field",
    ["name", "url", "is_active", "interval_seconds"],
)
def test_update_rejects_explicit_null_values(field):
    with pytest.raises(ValidationError):
        MonitoredServiceUpdate(**{field: None})


def test_create_rejects_unexpected_fields():
    with pytest.raises(ValidationError):
        MonitoredServiceCreate(
            name="Public API",
            url="https://api.example.com",
            unexpected="value",
        )


def test_read_schema_accepts_orm_attributes():
    service = SimpleNamespace(
        id=1,
        name="Public API",
        url="https://api.example.com",
        is_active=True,
        interval_seconds=60,
    )

    result = MonitoredServiceRead.model_validate(service)

    assert result.id == 1
    assert result.name == "Public API"
    assert result.is_active is True
