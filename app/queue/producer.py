
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.delivery import Delivery
from app.models.endpoint import Endpoint
from app.models.event import Event
from app.models.organization import Organization
from app.queue.states import DeliveryStatus


def enqueue_event_deliveries(
    db: Session,
    event: Event,
    organization: Organization,
) -> list[Delivery]:
    """
    Create pending delivery jobs for all active endpoints
    belonging to the event's organization.

    The caller owns the database transaction.
    This function must not commit or rollback.
    """

    if event.organization_id != organization.id:
        raise ValueError(
            "Event and organization do not belong to the same tenant."
        )

    endpoint_statement = select(Endpoint).where(
        Endpoint.organization_id == organization.id,
        Endpoint.is_active.is_(True),
    )

    endpoints = db.execute(
        endpoint_statement
    ).scalars().all()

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

    return deliveries
