
from uuid import uuid4
from sqlalchemy.exc import IntegrityError
import pytest
from sqlalchemy import func, select

from app.models.delivery import Delivery
from app.models.endpoint import Endpoint
from app.models.event import Event


from app.models.event import Event
from app.models.organization import Organization
from app.models.api_key import APIKey
from app.services.organization_service import (
    generate_api_key,
    hash_api_key,
    get_key_prefix,
)


def create_test_organization(db_session):
    organization = Organization(
        name=f"Test Org {uuid4().hex[:8]}",
        is_active=True,
    )
    db_session.add(organization)
    db_session.flush()

    raw_key = generate_api_key()

    api_key = APIKey(
        organization_id=organization.id,
        key_hash=hash_api_key(raw_key),
        key_prefix=get_key_prefix(raw_key),
    )
    db_session.add(api_key)
    db_session.flush()

    return organization, raw_key


def test_successful_event_ingestion(client, db_session):
    organization, raw_key = create_test_organization(db_session)

    payload = {
        "order_id": "ORD-1024",
        "amount": 2499,
    }

    response = client.post(
        "/api/v1/events",
        headers={
            "Authorization": f"Bearer {raw_key}",
            "Idempotency-Key": "test-order-1024",
        },
        json={
            "event_type": "order.created",
            "payload": payload,
        },
    )

    assert response.status_code == 201

    data = response.json()

    assert data["event_type"] == "order.created"
    assert data["payload"] == payload
    assert data["id"] is not None

    event = db_session.query(Event).filter_by(
        id=data["id"]
    ).one()

    assert event.organization_id == organization.id
    assert event.idempotency_key == "test-order-1024"
    assert len(event.request_hash) == 64


def test_event_ingestion_without_api_key(client):
    response = client.post(
        "/api/v1/events",
        headers={"Idempotency-Key": "test-order-unauthorized"},
        json={
            "event_type": "order.created",
            "payload": {"order_id": "ORD-1024"},
        },
    )

    assert response.status_code == 401


def test_event_ingestion_with_invalid_api_key(client):
    response = client.post(
        "/api/v1/events",
        headers={
            "Authorization": "Bearer invalid_key",
            "Idempotency-Key": "test-order-invalid",
        },
        json={
            "event_type": "order.created",
            "payload": {"order_id": "ORD-1024"},
        },
    )

    assert response.status_code == 401


def test_event_ingestion_without_idempotency_key(client, db_session):
    _, raw_key = create_test_organization(db_session)

    response = client.post(
        "/api/v1/events",
        headers={"Authorization": f"Bearer {raw_key}"},
        json={
            "event_type": "order.created",
            "payload": {"order_id": "ORD-1024"},
        },
    )

    assert response.status_code == 422


def test_event_ingestion_with_missing_event_type(client, db_session):
    _, raw_key = create_test_organization(db_session)

    response = client.post(
        "/api/v1/events",
        headers={
            "Authorization": f"Bearer {raw_key}",
            "Idempotency-Key": "test-missing-event-type",
        },
        json={
            "payload": {"order_id": "ORD-1024"},
        },
    )

    assert response.status_code == 422


def test_event_ingestion_with_invalid_payload_type(client, db_session):
    _, raw_key = create_test_organization(db_session)

    response = client.post(
        "/api/v1/events",
        headers={
            "Authorization": f"Bearer {raw_key}",
            "Idempotency-Key": "test-invalid-payload",
        },
        json={
            "event_type": "order.created",
            "payload": ["invalid", "payload"],
        },
    )

    assert response.status_code == 422


def test_event_belongs_to_authenticated_organization(client, db_session):
    organization_a, key_a = create_test_organization(db_session)
    organization_b, _ = create_test_organization(db_session)

    response = client.post(
        "/api/v1/events",
        headers={
            "Authorization": f"Bearer {key_a}",
            "Idempotency-Key": "test-tenant-isolation",
        },
        json={
            "event_type": "payment.completed",
            "payload": {"payment_id": "PAY-100"},
        },
    )

    assert response.status_code == 201

    event = db_session.query(Event).filter_by(
        id=response.json()["id"]
    ).one()

    assert event.organization_id == organization_a.id
    assert event.organization_id != organization_b.id


def test_duplicate_event_returns_existing_event(client, db_session):
    _, raw_key = create_test_organization(db_session)

    headers = {
        "Authorization": f"Bearer {raw_key}",
        "Idempotency-Key": "duplicate-order-1024",
    }

    payload = {
        "event_type": "order.created",
        "payload": {"order_id": "ORD-1024", "amount": 2499},
    }

    first_response = client.post(
        "/api/v1/events",
        headers=headers,
        json=payload,
    )

    second_response = client.post(
        "/api/v1/events",
        headers=headers,
        json=payload,
    )

    assert first_response.status_code == 201
    assert second_response.status_code == 200

    assert first_response.json()["id"] == second_response.json()["id"]

    event_count = db_session.query(Event).filter_by(
        idempotency_key="duplicate-order-1024"
    ).count()

    assert event_count == 1


def test_same_idempotency_key_with_different_payload_returns_409(
    client,
    db_session,
):
    _, raw_key = create_test_organization(db_session)

    headers = {
        "Authorization": f"Bearer {raw_key}",
        "Idempotency-Key": "conflicting-order-1024",
    }

    first_response = client.post(
        "/api/v1/events",
        headers=headers,
        json={
            "event_type": "order.created",
            "payload": {"order_id": "ORD-1024", "amount": 2499},
        },
    )

    second_response = client.post(
        "/api/v1/events",
        headers=headers,
        json={
            "event_type": "order.created",
            "payload": {"order_id": "ORD-1024", "amount": 3999},
        },
    )

    assert first_response.status_code == 201
    assert second_response.status_code == 409


def test_same_idempotency_key_is_independent_across_organizations(
    client,
    db_session,
):
    organization_a, key_a = create_test_organization(db_session)
    organization_b, key_b = create_test_organization(db_session)

    payload = {
        "event_type": "order.created",
        "payload": {"order_id": "ORD-1024"},
    }

    response_a = client.post(
        "/api/v1/events",
        headers={
            "Authorization": f"Bearer {key_a}",
            "Idempotency-Key": "shared-order-key",
        },
        json=payload,
    )

    response_b = client.post(
        "/api/v1/events",
        headers={
            "Authorization": f"Bearer {key_b}",
            "Idempotency-Key": "shared-order-key",
        },
        json=payload,
    )

    assert response_a.status_code == 201
    assert response_b.status_code == 201
    assert response_a.json()["id"] != response_b.json()["id"]

    event_a = db_session.query(Event).filter_by(
        id=response_a.json()["id"]
    ).one()

    event_b = db_session.query(Event).filter_by(
        id=response_b.json()["id"]
    ).one()

    assert event_a.organization_id == organization_a.id
    assert event_b.organization_id == organization_b.id

def test_event_creates_deliveries_for_active_endpoints(
    client,
    db_session,
):
    organization, raw_key = create_test_organization(db_session)

    endpoint_1 = Endpoint(
        organization_id=organization.id,
        url="https://service-a.example.com/webhook",
        signing_secret="test-secret-a",
        is_active=True,
    )

    endpoint_2 = Endpoint(
        organization_id=organization.id,
        url="https://service-b.example.com/webhook",
        signing_secret="test-secret-b",
        is_active=True,
    )

    inactive_endpoint = Endpoint(
        organization_id=organization.id,
        url="https://service-c.example.com/webhook",
        signing_secret="test-secret-c",
        is_active=False,
    )

    db_session.add_all([
        endpoint_1,
        endpoint_2,
        inactive_endpoint,
    ])
    db_session.flush()

    response = client.post(
        "/api/v1/events",
        headers={
            "Authorization": f"Bearer {raw_key}",
            "Idempotency-Key": "atomic-event-001",
        },
        json={
            "event_type": "order.created",
            "payload": {"order_id": "ORD-001"},
        },
    )

    assert response.status_code == 201

    event_id = response.json()["id"]

    deliveries = db_session.execute(
        select(Delivery).where(
            Delivery.event_id == event_id
        )
    ).scalars().all()

    assert len(deliveries) == 2

    endpoint_ids = {
        delivery.endpoint_id for delivery in deliveries
    }

    assert endpoint_ids == {
        endpoint_1.id,
        endpoint_2.id,
    }

    assert all(
        delivery.status == "PENDING"
        for delivery in deliveries
    )

    assert all(
        delivery.attempts == 0
        for delivery in deliveries
    )


def test_event_without_endpoints_is_accepted(
    client,
    db_session,
):
    organization, raw_key = create_test_organization(db_session)

    response = client.post(
        "/api/v1/events",
        headers={
            "Authorization": f"Bearer {raw_key}",
            "Idempotency-Key": "atomic-event-002",
        },
        json={
            "event_type": "user.registered",
            "payload": {"user_id": "USR-001"},
        },
    )

    assert response.status_code == 201

    event_id = response.json()["id"]

    delivery_count = db_session.execute(
        select(func.count())
        .select_from(Delivery)
        .where(Delivery.event_id == event_id)
    ).scalar_one()

    assert delivery_count == 0


def test_duplicate_event_does_not_create_duplicate_deliveries(
    client,
    db_session,
):
    organization, raw_key = create_test_organization(db_session)

    endpoint = Endpoint(
        organization_id=organization.id,
        url="https://service-a.example.com/webhook",
        signing_secret="test-secret",
        is_active=True,
    )

    db_session.add(endpoint)
    db_session.flush()

    headers = {
        "Authorization": f"Bearer {raw_key}",
        "Idempotency-Key": "atomic-event-003",
    }

    payload = {
        "event_type": "payment.completed",
        "payload": {"payment_id": "PAY-001"},
    }

    first_response = client.post(
        "/api/v1/events",
        headers=headers,
        json=payload,
    )

    second_response = client.post(
        "/api/v1/events",
        headers=headers,
        json=payload,
    )

    assert first_response.status_code == 201
    assert second_response.status_code == 200

    assert first_response.json()["id"] == second_response.json()["id"]

    event_id = first_response.json()["id"]

    delivery_count = db_session.execute(
        select(func.count())
        .select_from(Delivery)
        .where(Delivery.event_id == event_id)
    ).scalar_one()

    assert delivery_count == 1



def test_event_rolls_back_when_delivery_creation_fails(
    db_session,
    monkeypatch,
):
    organization, _ = create_test_organization(db_session)

    endpoint = Endpoint(
        organization_id=organization.id,
        url="https://service-a.example.com/webhook",
        signing_secret="test-secret",
        is_active=True,
    )

    db_session.add(endpoint)
    db_session.flush()

    original_add_all = db_session.add_all

    def add_invalid_delivery(deliveries):
        original_add_all(deliveries)

        # This endpoint does not exist.
        invalid_delivery = Delivery(
            organization_id=organization.id,
            event_id=deliveries[0].event_id,
            endpoint_id=uuid4(),
            status="PENDING",
            attempts=0,
        )

        db_session.add(invalid_delivery)

    monkeypatch.setattr(
        db_session,
        "add_all",
        add_invalid_delivery,
    )

    with pytest.raises(IntegrityError):
        from app.services.event_service import create_event

        create_event(
            db=db_session,
            organization=organization,
            event_type="order.created",
            payload={"order_id": "ORD-ROLLBACK"},
            idempotency_key="rollback-test-001",
        )

    event_count = db_session.execute(
        select(func.count())
        .select_from(Event)
        .where(
            Event.organization_id == organization.id,
            Event.idempotency_key == "rollback-test-001",
        )
    ).scalar_one()

    delivery_count = db_session.execute(
        select(func.count())
        .select_from(Delivery)
        .where(
            Delivery.organization_id == organization.id,
        )
    ).scalar_one()

    assert event_count == 0
    assert delivery_count == 0

