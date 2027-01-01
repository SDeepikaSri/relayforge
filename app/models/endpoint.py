import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base


class Endpoint(Base):
    __tablename__ = "endpoints"

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True,
        default=uuid.uuid4,
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )

    url: Mapped[str] = mapped_column(
        Text,
        nullable=False,
    )

    description: Mapped[str | None] = mapped_column(
        String(200),
        nullable=True,
    )

    signing_secret: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        comment="Encrypted endpoint signing secret",
    )

    is_active: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default="true",
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    organization: Mapped["Organization"] = relationship(
        back_populates="endpoints",
    )

    deliveries: Mapped[list["Delivery"]] = relationship(
        back_populates="endpoint",
        primaryjoin=(
            "and_("
            "Endpoint.id == foreign(Delivery.endpoint_id), "
            "Endpoint.organization_id == Delivery.organization_id"
            ")"
        ),
        foreign_keys="[Delivery.endpoint_id]",
    )

    __table_args__ = (
        UniqueConstraint(
            "organization_id",
            "id",
            name="uq_endpoints_org_id",
        ),
    )