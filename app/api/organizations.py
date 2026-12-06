from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.security import get_current_organization
from app.schemas.organization import OrganizationResponse
from app.models.organization import Organization

from app.core.dependencies import get_db
from app.schemas.organization import (
    OrganizationCreate,
    OrganizationRegistrationResponse,
)
from app.services.organization_service import create_organization

router = APIRouter(
    prefix="/api/v1/organizations",
    tags=["Organizations"],
)


@router.post(
    "",
    response_model=OrganizationRegistrationResponse,
    status_code=status.HTTP_201_CREATED,
)
def register_organization(
    request: OrganizationCreate,
    db: Session = Depends(get_db),
):
    try:
        organization, api_key = create_organization(
            db=db,
            name=request.name,
        )

        return OrganizationRegistrationResponse(
            organization=organization,
            api_key=api_key,
        )

    except SQLAlchemyError:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to register organization.",
        )

@router.get(
    "/me",
    response_model=OrganizationResponse,
)
def get_organization_details(
    organization: Organization = Depends(get_current_organization),
):
    return organization