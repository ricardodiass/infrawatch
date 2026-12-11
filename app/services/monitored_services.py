from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.models import MonitoredService
from app.schemas.monitored_service import (
    MonitoredServiceCreate,
    MonitoredServiceUpdate,
)


def create_monitored_service(
    db: Session,
    data: MonitoredServiceCreate,
) -> MonitoredService:
    service = MonitoredService(
        name=data.name,
        url=str(data.url),
        is_active=data.is_active,
        interval_seconds=data.interval_seconds,
    )

    db.add(service)

    try:
        db.commit()
        db.refresh(service)
    except SQLAlchemyError:
        db.rollback()
        raise

    return service


def list_monitored_services(
    db: Session,
    *,
    offset: int = 0,
    limit: int = 100,
) -> list[MonitoredService]:
    statement = (
        select(MonitoredService)
        .order_by(MonitoredService.id)
        .offset(offset)
        .limit(limit)
    )

    return list(db.scalars(statement).all())


def get_monitored_service(
    db: Session,
    service_id: int,
) -> MonitoredService | None:
    return db.get(MonitoredService, service_id)


def update_monitored_service(
    db: Session,
    service: MonitoredService,
    data: MonitoredServiceUpdate,
) -> MonitoredService:
    changes = data.model_dump(exclude_unset=True)

    if "url" in changes:
        changes["url"] = str(changes["url"])

    for field, value in changes.items():
        setattr(service, field, value)

    try:
        db.commit()
        db.refresh(service)
    except SQLAlchemyError:
        db.rollback()
        raise

    return service


def delete_monitored_service(
    db: Session,
    service: MonitoredService,
) -> None:
    try:
        db.delete(service)
        db.commit()
    except SQLAlchemyError:
        db.rollback()
        raise
