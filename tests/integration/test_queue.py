
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest
from sqlalchemy import select

from app.models.delivery import Delivery
from app.models.endpoint import Endpoint
from app.models.event import Event
from app.models.organization import Organization
from app.queue.repository import claim_pending_deliveries
from app.queue.states import DeliveryStatus


def create_test_delivery(
    db_session,
    next_attempt_at=None,
):
    organization = Organization(
        name=f"Queue Test Org {uuid4().hex[:8]}",
        is_active=True,
    )
    db_session.add(organization)
    db_session.flush()

    event = Event(
        organization_id=organization.id,
        event_type="order.created",
        payload={"order_id": str(uuid4())},
        idempotency_key=str(uuid4()),
        request_hash="a" * 64,
    )
    db_session.add(event)
    db_session.flush()

    endpoint = Endpoint(
        organization_id=organization.id,
        url=f"https://service-{uuid4().hex[:8]}.example.com/webhook",
        signing_secret="test-secret",
        is_active=True,
    )
    db_session.add(endpoint)
    db_session.flush()

    delivery = Delivery(
        organization_id=organization.id,
        event_id=event.id,
        endpoint_id=endpoint.id,
        status=DeliveryStatus.PENDING,
        attempts=0,
        **(
            {"next_attempt_at": next_attempt_at}
            if next_attempt_at is not None
            else {}
        ),
    )

    db_session.add(delivery)
    db_session.flush()

    return delivery


def test_worker_claims_pending_delivery(db_session):
    delivery = create_test_delivery(db_session)

    claimed = claim_pending_deliveries(
        db=db_session,
        worker_id="worker-1",
    )

    assert len(claimed) == 1
    assert claimed[0].id == delivery.id

    db_session.refresh(delivery)

    assert delivery.status == DeliveryStatus.PROCESSING
    assert delivery.locked_by == "worker-1"
    assert delivery.lease_expires_at is not None
    assert delivery.lease_expires_at > datetime.now(timezone.utc)


def test_worker_respects_batch_size(db_session):
    for _ in range(5):
        create_test_delivery(db_session)

    claimed = claim_pending_deliveries(
        db=db_session,
        worker_id="worker-1",
        batch_size=2,
    )

    assert len(claimed) == 2

    processing_count = db_session.execute(
        select(Delivery).where(
            Delivery.status == DeliveryStatus.PROCESSING,
            Delivery.locked_by == "worker-1",
        )
    ).scalars().all()

    assert len(processing_count) == 2


def test_worker_does_not_claim_future_deliveries(db_session):
    ready_delivery = create_test_delivery(db_session)

    future_delivery = create_test_delivery(
        db_session,
        next_attempt_at=(
            datetime.now(timezone.utc) + timedelta(hours=1)
        ),
    )

    claimed = claim_pending_deliveries(
        db=db_session,
        worker_id="worker-1",
    )

    claimed_ids = {delivery.id for delivery in claimed}

    assert ready_delivery.id in claimed_ids
    assert future_delivery.id not in claimed_ids


def test_worker_receives_empty_list_when_queue_is_empty(db_session):
    claimed = claim_pending_deliveries(
        db=db_session,
        worker_id="worker-1",
    )

    assert claimed == []


def test_claim_rejects_empty_worker_id(db_session):
    with pytest.raises(ValueError):
        claim_pending_deliveries(
            db=db_session,
            worker_id=" ",
        )


def test_claim_rejects_invalid_batch_size(db_session):
    with pytest.raises(ValueError):
        claim_pending_deliveries(
            db=db_session,
            worker_id="worker-1",
            batch_size=0,
        )


def test_claim_rejects_invalid_lease_duration(db_session):
    with pytest.raises(ValueError):
        claim_pending_deliveries(
            db=db_session,
            worker_id="worker-1",
            lease_duration_seconds=0,
        )

def test_claimed_delivery_is_not_claimed_by_another_worker(
    db_session,
):
    delivery = create_test_delivery(db_session)

    # Worker A claims the delivery.
    worker_a_jobs = claim_pending_deliveries(
        db=db_session,
        worker_id="worker-A",
        batch_size=1,
    )

    assert len(worker_a_jobs) == 1
    assert worker_a_jobs[0].id == delivery.id

    # Worker B attempts to claim another job.
    worker_b_jobs = claim_pending_deliveries(
        db=db_session,
        worker_id="worker-B",
        batch_size=1,
    )

    assert len(worker_b_jobs) == 0

    db_session.refresh(delivery)

    assert delivery.status == DeliveryStatus.PROCESSING
    assert delivery.locked_by == "worker-A"
