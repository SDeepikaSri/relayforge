
from typing import Any
from app.queue.states import DeliveryStatus
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.models.delivery import Delivery
from app.models.endpoint import Endpoint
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
        # 1. Attempt to insert the event.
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

        # 2. Handle an existing idempotency key.
        if inserted_id is None:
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

            # Same request: return the original event.
            # Do not create additional delivery records.
            db.commit()
            return existing_event, False

        # 3. Fetch the newly inserted event.
        event = db.get(Event, inserted_id)

        if event is None:
            raise RuntimeError("Newly inserted event could not be retrieved.")

        # 4. Find all active endpoints belonging to this organization.
        endpoint_statement = select(Endpoint).where(
            Endpoint.organization_id == organization.id,
            Endpoint.is_active.is_(True),
        )

        endpoints = db.execute(
            endpoint_statement
        ).scalars().all()

        # 5. Create one delivery record per active endpoint.
        deliveries = [
            Delivery(
                organization_id=organization.id,
                event_id=event.id,
                endpoint_id=endpoint.id,
                status=DeliveryStatus.PENDING,
                attempts=0,
            )
            for endpoint in endpoints
        ]

        db.add_all(deliveries)

        # 6. Commit event and all delivery records together.
        db.commit()

        return event, True

    except IdempotencyConflictError:
        db.rollback()
        raise

    except Exception:
        db.rollback()
        raise
