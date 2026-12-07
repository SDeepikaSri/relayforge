
from typing import Any

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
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
    request_hash = generate_request_hash(
        event_type=event_type,
        payload=payload,
    )

    try:
        statement = (
            insert(Event)
            .values(
                organization_id=organization.id,
                event_type=event_type,
                payload=payload,
                idempotency_key=idempotency_key,
                request_hash=request_hash,
            )
            .on_conflict_do_nothing(
                constraint="uq_events_org_idempotency",
            )
            .returning(Event.id)
        )

        inserted_id = db.execute(statement).scalar_one_or_none()

        if inserted_id is not None:
            db.commit()

            event = db.get(Event, inserted_id)
            return event, True

        # Another request already inserted this organization/key pair.
        existing_statement = select(Event).where(
            Event.organization_id == organization.id,
            Event.idempotency_key == idempotency_key,
        )

        existing_event = db.execute(
            existing_statement
        ).scalar_one_or_none()

        if existing_event is None:
            raise RuntimeError(
                "Conflicting event was not found after insert conflict."
            )

        if existing_event.request_hash != request_hash:
            raise IdempotencyConflictError(
                "Idempotency key was already used with a different request."
            )

        db.commit()
        return existing_event, False

    except IdempotencyConflictError:
        db.rollback()
        raise

    except Exception:
        db.rollback()
        raise
