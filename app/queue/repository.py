
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.delivery import Delivery
from app.queue.states import DeliveryStatus


def claim_pending_deliveries(
    db: Session,
    worker_id: str,
    batch_size: int = 10,
    lease_duration_seconds: int = 60,
) -> list[Delivery]:
    """
    Atomically claim pending deliveries for a worker.

    Claimed deliveries are marked PROCESSING and assigned
    a worker ID and lease expiration.
    """

    if not worker_id.strip():
        raise ValueError("worker_id cannot be empty.")

    if batch_size <= 0:
        raise ValueError("batch_size must be greater than zero.")

    if lease_duration_seconds <= 0:
        raise ValueError("lease duration must be greater than zero.")

    try:
        statement = (
            select(Delivery)
            .where(
                Delivery.status == DeliveryStatus.PENDING,
                Delivery.next_attempt_at <= func.now(),
            )
            .order_by(
                Delivery.created_at,
                Delivery.id,
            )
            .limit(batch_size)
            .with_for_update(skip_locked=True)
        )

        deliveries = db.execute(
            statement
        ).scalars().all()

        lease_expiration = (
            datetime.now(timezone.utc)
            + timedelta(seconds=lease_duration_seconds)
        )

        for delivery in deliveries:
            delivery.status = DeliveryStatus.PROCESSING
            delivery.locked_by = worker_id
            delivery.lease_expires_at = lease_expiration

        db.commit()

        return list(deliveries)

    except Exception:
        db.rollback()
        raise
