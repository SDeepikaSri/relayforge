
from typing import Annotated

from fastapi import APIRouter, Depends, Header, status
from sqlalchemy.orm import Session

from app.core.dependencies import get_db
from app.core.security import get_current_organization
from app.models.organization import Organization
from app.schemas.event import EventCreate, EventResponse
from app.services.event_service import create_event


router = APIRouter(
    prefix="/api/v1/events",
    tags=["Events"],
)


@router.post(
    "",
    response_model=EventResponse,
    status_code=status.HTTP_201_CREATED,
)
def ingest_event(
    request: EventCreate,
    idempotency_key: Annotated[
        str,
        Header(
            alias="Idempotency-Key",
            min_length=1,
            max_length=255,
        ),
    ],
    db: Session = Depends(get_db),
    organization: Organization = Depends(get_current_organization),
):
    event = create_event(
        db=db,
        organization=organization,
        event_type=request.event_type,
        payload=request.payload,
        idempotency_key=idempotency_key,
    )

    return event
