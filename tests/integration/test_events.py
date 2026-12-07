
from uuid import uuid4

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
