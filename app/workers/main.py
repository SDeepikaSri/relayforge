
import logging
import signal
import threading
from uuid import uuid4

from app.services.delivery_service import process_delivery
from app.workers.worker import run_worker


def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

    stop_event = threading.Event()

    def shutdown_handler(signum, frame):
        logging.info("Shutdown signal received.")
        stop_event.set()

    signal.signal(signal.SIGINT, shutdown_handler)
    signal.signal(signal.SIGTERM, shutdown_handler)

    worker_id = f"worker-{uuid4().hex[:8]}"

    run_worker(
        worker_id=worker_id,
        process_delivery=process_delivery,
        batch_size=10,
        poll_interval_seconds=2.0,
        lease_duration_seconds=60,
        stop_event=stop_event,
    )


if __name__ == "__main__":
    main()
