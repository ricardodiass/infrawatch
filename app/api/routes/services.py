from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.orm import Session

from app.api.security import require_api_key
from app.core.database import get_db
from app.schemas.monitored_service import (
    MonitoredServiceCreate,
    MonitoredServiceRead,
    MonitoredServiceUpdate,
)
from app.services.monitored_services import (
    create_monitored_service,
    delete_monitored_service,
    get_monitored_service,
    list_monitored_services,
    update_monitored_service,
)

router = APIRouter(
    prefix="/services",
    tags=["Services"],
    dependencies=[Depends(require_api_key)],
)

DatabaseSession = Annotated[Session, Depends(get_db)]


@router.post(
    "",
    response_model=MonitoredServiceRead,
    status_code=status.HTTP_201_CREATED,
)
def create_service(
    data: MonitoredServiceCreate,
    db: DatabaseSession,
):
    return create_monitored_service(db, data)


@router.get(
    "",
    response_model=list[MonitoredServiceRead],
)
def list_services(
    db: DatabaseSession,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 100,
):
    return list_monitored_services(db, offset=offset, limit=limit)


@router.get(
    "/{service_id}",
    response_model=MonitoredServiceRead,
)
def get_service(service_id: int, db: DatabaseSession):
    service = get_monitored_service(db, service_id)

    if service is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Monitored service not found.",
        )

    return service


@router.patch(
    "/{service_id}",
    response_model=MonitoredServiceRead,
)
def update_service(
    service_id: int,
    data: MonitoredServiceUpdate,
    db: DatabaseSession,
):
    service = get_monitored_service(db, service_id)

    if service is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Monitored service not found.",
        )

    if not data.model_fields_set:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="At least one field must be provided.",
        )

    return update_monitored_service(db, service, data)


@router.delete(
    "/{service_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def delete_service(service_id: int, db: DatabaseSession):
    service = get_monitored_service(db, service_id)

    if service is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Monitored service not found.",
        )

    delete_monitored_service(db, service)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
