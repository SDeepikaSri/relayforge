
from typing import Any

from sqlalchemy.orm import Session

from app.models.event import Event
from app.models.organization import Organization
from app.services.idempotency import generate_request_hash


def create_event(
    db: Session,
    organization: Organization,
    event_type: str,
    payload: dict[str, Any],
    idempotency_key: str,
) -> Event:
    try:
        request_hash = generate_request_hash(
            event_type=event_type,
            payload=payload,
        )

        event = Event(
            organization_id=organization.id,
            event_type=event_type,
            payload=payload,
            idempotency_key=idempotency_key,
            request_hash=request_hash,
        )

        db.add(event)
        db.commit()
        db.refresh(event)

        return event

    except Exception:
        db.rollback()
        raise
