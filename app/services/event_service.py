
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.event import Event
from app.models.organization import Organization
from app.services.idempotency import generate_request_hash


class IdempotencyConflictError(Exception):
    """Raised when an idempotency key is reused with different data."""


def create_event(
    db: Session,
    organization: Organization,
    event_type: str,
    payload: dict[str, Any],
    idempotency_key: str,
) -> tuple[Event, bool]:
    try:
        request_hash = generate_request_hash(
            event_type=event_type,
            payload=payload,
        )

        # Check whether this organization has already used this key.
        statement = select(Event).where(
            Event.organization_id == organization.id,
            Event.idempotency_key == idempotency_key,
        )

        existing_event = db.execute(statement).scalar_one_or_none()

        if existing_event is not None:
            if existing_event.request_hash != request_hash:
                raise IdempotencyConflictError(
                    "Idempotency key was already used with a different request."
                )

            # Same key and same request: return the existing event.
            return existing_event, False

        # No existing event: create a new one.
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

        return event, True

    except IdempotencyConflictError:
        raise

    except Exception:
        db.rollback()
        raise
