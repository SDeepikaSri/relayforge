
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
        event = Event(
            organization_id=organization.id,
            event_type=event_type,
            payload=payload,
        )

        db.add(event)
        db.commit()
        db.refresh(event)

        return event

    except Exception:
        db.rollback()
        raise
