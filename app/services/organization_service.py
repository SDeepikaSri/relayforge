import hashlib
import secrets

from sqlalchemy.orm import Session

from app.models.organization import Organization
from app.models.api_key import APIKey


def generate_api_key() -> str:
    """Generate a cryptographically secure API key."""
    random_secret = secrets.token_urlsafe(32)
    return f"rf_live_{random_secret}"


def hash_api_key(api_key: str) -> str:
    """Return the SHA-256 hash of an API key."""
    return hashlib.sha256(api_key.encode("utf-8")).hexdigest()


def get_key_prefix(api_key: str) -> str:
    """Return a short, non-secret identifier for an API key."""
    return api_key[:12]


def create_organization(
    db: Session,
    name: str,
) -> tuple[Organization, str]:
    """
    Create an organization and its initial API key.

    Both records are persisted in one transaction.
    The raw API key is returned only once.
    """
    api_key = generate_api_key()
    key_hash = hash_api_key(api_key)
    key_prefix = get_key_prefix(api_key)

    try:
        organization = Organization(
            name=name,
            is_active=True,
        )

        db.add(organization)
        db.flush()

        stored_key = APIKey(
            organization_id=organization.id,
            key_hash=key_hash,
            key_prefix=key_prefix,
        )

        db.add(stored_key)
        db.commit()
        db.refresh(organization)

        return organization, api_key

    except Exception:
        db.rollback()
        raise