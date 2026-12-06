
import hashlib
import json
from uuid import uuid4

from sqlalchemy.orm import Session

from app.models.event import Event
from app.models.organization import Organization


def create_event(
    db: Session,
    organization: Organization,
    event_type: str,
    payload: dict,
) -> Event:
    try:
        request_data = {
            "event_type": event_type,
            "payload": payload,
        }

        canonical_data = json.dumps(
            request_data,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
        )

        request_hash = hashlib.sha256(
            canonical_data.encode("utf-8")
        ).hexdigest()

        event = Event(
            organization_id=organization.id,
            event_type=event_type,
            payload=payload,
            idempotency_key=str(uuid4()),
            request_hash=request_hash,
        )

        db.add(event)
        db.commit()
        db.refresh(event)

        return event

    except Exception:
        db.rollback()
        raise
