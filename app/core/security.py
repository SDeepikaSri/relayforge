import hashlib

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.core.dependencies import get_db
from app.models.api_key import APIKey
from app.models.organization import Organization


bearer_scheme = HTTPBearer(auto_error=False)


def get_current_organization(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> Organization:

    # 1. Check whether an API key was supplied.
    if credentials is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing API key.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    # 2. Hash the supplied API key.
    api_key = credentials.credentials
    key_hash = hashlib.sha256(
        api_key.encode("utf-8")
    ).hexdigest()

    # 3. Find the matching API key and load its organization.
    statement = (
        select(APIKey)
        .options(joinedload(APIKey.organization))
        .where(APIKey.key_hash == key_hash)
    )

    stored_key = db.execute(statement).scalar_one_or_none()

    # 4. Reject unknown or revoked API keys.
    if stored_key is None or stored_key.revoked_at is not None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or revoked API key.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    # 5. Reject inactive organizations.
    organization = stored_key.organization

    if not organization.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Organization is inactive.",
        )

    # 6. Return the authenticated tenant.
    return organization