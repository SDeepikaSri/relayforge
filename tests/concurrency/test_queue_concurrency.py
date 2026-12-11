
from uuid import uuid4

from sqlalchemy import select

from app.core.database import SessionLocal
from app.models.delivery import Delivery
from app.models.endpoint import Endpoint
from app.models.event import Event
from app.models.organization import Organization
from app.queue.repository import claim_pending_deliveries
from app.queue.states import DeliveryStatus


def test_concurrent_workers_skip_locked_deliveries():
    setup_db = SessionLocal()
    worker_a_db = SessionLocal()
    worker_b_db = SessionLocal()
    cleanup_db = SessionLocal()

    organization = None

    try:
        # Create committed test data so all sessions can see it.
        organization = Organization(
            name=f"Concurrency Test {uuid4().hex[:8]}",
            is_active=True,
        )
        setup_db.add(organization)
        setup_db.flush()

        # Create two separate events.
        event_a = Event(
            organization_id=organization.id,
            event_type="order.created",
            payload={"order_id": "ORD-100"},
            idempotency_key=str(uuid4()),
            request_hash="a" * 64,
        )

        event_b = Event(
            organization_id=organization.id,
            event_type="order.created",
            payload={"order_id": "ORD-101"},
            idempotency_key=str(uuid4()),
            request_hash="b" * 64,
        )

        setup_db.add_all([event_a, event_b])
        setup_db.flush()

        endpoint = Endpoint(
            organization_id=organization.id,
            url="https://example.com/webhook",
            signing_secret="test-secret",
            is_active=True,
        )
        setup_db.add(endpoint)
        setup_db.flush()

        # Each event gets one delivery to the same endpoint.
        deliveries = [
            Delivery(
                organization_id=organization.id,
                event_id=event_a.id,
                endpoint_id=endpoint.id,
                status=DeliveryStatus.PENDING,
                attempts=0,
            ),
            Delivery(
                organization_id=organization.id,
                event_id=event_b.id,
                endpoint_id=endpoint.id,
                status=DeliveryStatus.PENDING,
                attempts=0,
            ),
        ]

        setup_db.add_all(deliveries)
        setup_db.commit()

        # Worker A locks the first delivery but does not commit.
        worker_a_db.execute(
            select(Delivery)
            .where(Delivery.id == deliveries[0].id)
            .with_for_update()
        )

        # Worker B must skip the locked delivery and claim the second.
        worker_b_jobs = claim_pending_deliveries(
            db=worker_b_db,
            worker_id="worker-B",
            batch_size=1,
        )

        assert len(worker_b_jobs) == 1
        assert worker_b_jobs[0].id == deliveries[1].id
        assert worker_b_jobs[0].locked_by == "worker-B"

        worker_a_db.rollback()

    finally:
        worker_a_db.rollback()
        worker_b_db.rollback()

        if organization is not None:
            cleanup_db.query(Delivery).filter(
                Delivery.organization_id == organization.id
            ).delete(synchronize_session=False)

            cleanup_db.query(Event).filter(
                Event.organization_id == organization.id
            ).delete(synchronize_session=False)

            cleanup_db.query(Endpoint).filter(
                Endpoint.organization_id == organization.id
            ).delete(synchronize_session=False)

            cleanup_db.query(Organization).filter(
                Organization.id == organization.id
            ).delete(synchronize_session=False)

            cleanup_db.commit()

        setup_db.close()
        worker_a_db.close()
        worker_b_db.close()
        cleanup_db.close()
