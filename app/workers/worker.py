
import logging
import threading
from collections.abc import Callable

from app.core.database import SessionLocal
from app.models.delivery import Delivery
from app.queue.repository import claim_pending_deliveries

logger = logging.getLogger(__name__)


def run_worker(
    worker_id: str,
    process_delivery: Callable[[Delivery], None],
    batch_size: int = 10,
    poll_interval_seconds: float = 2.0,
    lease_duration_seconds: int = 60,
    stop_event: threading.Event | None = None,
) -> None:
    """
    Continuously claim pending deliveries and pass them
    to the supplied processing function.
    """

    if not worker_id.strip():
        raise ValueError("worker_id cannot be empty.")

    if batch_size <= 0:
        raise ValueError("batch_size must be greater than zero.")

    if poll_interval_seconds <= 0:
        raise ValueError("poll interval must be greater than zero.")

    if lease_duration_seconds <= 0:
        raise ValueError("lease duration must be greater than zero.")

    if stop_event is None:
        stop_event = threading.Event()

    logger.info("Worker %s started.", worker_id)

    while not stop_event.is_set():

        db = SessionLocal()

        try:
            deliveries = claim_pending_deliveries(
                db=db,
                worker_id=worker_id,
                batch_size=batch_size,
                lease_duration_seconds=lease_duration_seconds,
            )

        except Exception:
            logger.exception(
                "Worker %s failed to claim deliveries.",
                worker_id,
            )
            stop_event.wait(poll_interval_seconds)
            continue

        finally:
            db.close()

        if not deliveries:
            logger.debug(
                "Worker %s found no pending deliveries.",
                worker_id,
            )
            stop_event.wait(poll_interval_seconds)
            continue

        logger.info(
            "Worker %s claimed %d deliveries.",
            worker_id,
            len(deliveries),
        )

        for delivery in deliveries:

            if stop_event.is_set():
                break

            try:
                process_delivery(delivery)

            except Exception:
                logger.exception(
                    "Worker %s failed to process delivery %s.",
                    worker_id,
                    delivery.id,
                )

    logger.info("Worker %s stopped.", worker_id)
