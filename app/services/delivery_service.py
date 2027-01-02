
from datetime import datetime, timedelta, timezone

import httpx
from sqlalchemy import func, select

from app.core.database import SessionLocal
from app.models.delivery import Delivery
from app.models.delivery_attempt import DeliveryAttempt
from app.models.endpoint import Endpoint
from app.models.event import Event
from app.queue.states import DeliveryStatus
from app.services.retry_policy import (
    calculate_retry_delay,
    should_retry,
)


def process_delivery(delivery: Delivery) -> None:
    """
    Process one previously claimed delivery.

    1. Persist the attempt before making the HTTP request.
    2. Perform HTTP outside the database transaction.
    3. Persist the result and schedule a retry if appropriate.
    """

    # Phase 1: Load data and persist the attempt.
    with SessionLocal() as db:
        stored_delivery = db.execute(
            select(Delivery)
            .where(Delivery.id == delivery.id)
            .with_for_update()
        ).scalar_one_or_none()

        if stored_delivery is None:
            return

        if stored_delivery.status != DeliveryStatus.PROCESSING:
            return

        event = db.execute(
            select(Event).where(
                Event.id == stored_delivery.event_id,
                Event.organization_id == stored_delivery.organization_id,
            )
        ).scalar_one()

        endpoint = db.execute(
            select(Endpoint).where(
                Endpoint.id == stored_delivery.endpoint_id,
                Endpoint.organization_id == stored_delivery.organization_id,
            )
        ).scalar_one()

        attempt_number = stored_delivery.attempts + 1

        attempt = DeliveryAttempt(
            delivery_id=stored_delivery.id,
            attempt_number=attempt_number,
        )

        stored_delivery.attempts = attempt_number
        db.add(attempt)
        db.commit()

        attempt_id = attempt.id
        delivery_id = stored_delivery.id
        endpoint_url = endpoint.url
        event_payload = event.payload
        event_id = event.id
        event_type = event.event_type

    # Phase 2: Perform HTTP outside the database transaction.
    response_status = None
    response_excerpt = None
    error_message = None

    try:
        headers = {
            "Content-Type": "application/json",
            "X-RelayForge-Event-ID": str(event_id),
            "X-RelayForge-Event-Type": event_type,
            "X-RelayForge-Delivery-ID": str(delivery_id),
        }

        with httpx.Client(timeout=10.0) as client:
            response = client.post(
                endpoint_url,
                json=event_payload,
                headers=headers,
            )

        response_status = response.status_code
        response_excerpt = response.text[:1000]

        if not 200 <= response.status_code < 300:
            error_message = (
                f"Webhook returned HTTP {response.status_code}"
            )

    except httpx.RequestError as exc:
        error_message = str(exc)[:1000]

    # Phase 3: Persist the HTTP result and schedule retry if needed.
    with SessionLocal() as db:
        stored_delivery = db.execute(
            select(Delivery)
            .where(Delivery.id == delivery_id)
            .with_for_update()
        ).scalar_one()

        stored_attempt = db.execute(
            select(DeliveryAttempt).where(
                DeliveryAttempt.id == attempt_id
            )
        ).scalar_one()

        stored_attempt.completed_at = datetime.now(timezone.utc)
        stored_attempt.response_status = response_status
        stored_attempt.response_body_excerpt = response_excerpt
        stored_attempt.error_message = error_message

        if error_message is None:
            stored_delivery.status = DeliveryStatus.SUCCEEDED

        else:
            network_error = response_status is None

            retryable = should_retry(
                response_status=response_status,
                network_error=network_error,
            )

            if retryable:
                retry_delay = calculate_retry_delay(
                    failed_attempt_number=attempt_number,
                )

                stored_delivery.status = DeliveryStatus.PENDING

                # Use PostgreSQL's clock for scheduling.
                stored_delivery.next_attempt_at = (
                    func.now() + timedelta(seconds=retry_delay)
                )

            else:
                stored_delivery.status = DeliveryStatus.DEAD

        db.commit()
