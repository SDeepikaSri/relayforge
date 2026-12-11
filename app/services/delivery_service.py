
import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.delivery import Delivery
from app.models.endpoint import Endpoint
from app.models.event import Event


def send_webhook(
    db: Session,
    delivery: Delivery,
    timeout_seconds: float = 10.0,
) -> httpx.Response:
    """
    Send the event payload to its registered webhook endpoint.
    """

    event = db.execute(
        select(Event).where(
            Event.id == delivery.event_id,
            Event.organization_id == delivery.organization_id,
        )
    ).scalar_one()

    endpoint = db.execute(
        select(Endpoint).where(
            Endpoint.id == delivery.endpoint_id,
            Endpoint.organization_id == delivery.organization_id,
        )
    ).scalar_one()

    headers = {
        "Content-Type": "application/json",
        "X-RelayForge-Event-ID": str(event.id),
        "X-RelayForge-Event-Type": event.event_type,
        "X-RelayForge-Delivery-ID": str(delivery.id),
    }

    with httpx.Client(timeout=timeout_seconds) as client:
        response = client.post(
            endpoint.url,
            json=event.payload,
            headers=headers,
        )

    return response
