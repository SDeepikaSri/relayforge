from app.models.organization import Organization
from app.models.api_key import APIKey
from app.services.organization_service import (
    generate_api_key,
    hash_api_key,
    get_key_prefix,
)


def create_test_organization(db_session, is_active=True):
    organization = Organization(
        name="Test Organization",
        is_active=is_active,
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

    return organization, api_key, raw_key


def test_organization_registration(client):
    response = client.post(
        "/api/v1/organizations",
        json={"name": "Acme Technologies"},
    )

    assert response.status_code == 201

    data = response.json()

    assert data["organization"]["name"] == "Acme Technologies"
    assert data["organization"]["is_active"] is True
    assert data["api_key"].startswith("rf_live_")


def test_authentication_with_valid_key(client, db_session):
    organization, _, raw_key = create_test_organization(db_session)

    response = client.get(
        "/api/v1/organizations/me",
        headers={"Authorization": f"Bearer {raw_key}"},
    )

    assert response.status_code == 200
    assert response.json()["id"] == str(organization.id)


def test_authentication_without_key(client):
    response = client.get("/api/v1/organizations/me")

    assert response.status_code == 401
    assert response.json()["detail"] == "Missing API key."


def test_authentication_with_invalid_key(client):
    response = client.get(
        "/api/v1/organizations/me",
        headers={"Authorization": "Bearer rf_live_invalid"},
    )

    assert response.status_code == 401


def test_authentication_with_revoked_key(client, db_session):
    _, api_key, raw_key = create_test_organization(db_session)

    from datetime import datetime, timezone

    api_key.revoked_at = datetime.now(timezone.utc)
    db_session.flush()

    response = client.get(
        "/api/v1/organizations/me",
        headers={"Authorization": f"Bearer {raw_key}"},
    )

    assert response.status_code == 401


def test_authentication_with_inactive_organization(client, db_session):
    _, _, raw_key = create_test_organization(
        db_session,
        is_active=False,
    )

    response = client.get(
        "/api/v1/organizations/me",
        headers={"Authorization": f"Bearer {raw_key}"},
    )

    assert response.status_code == 403