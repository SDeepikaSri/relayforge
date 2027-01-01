import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base


class Delivery(Base):
    __tablename__ = "deliveries"

    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "event_id"],
            ["events.organization_id", "events.id"],
            name="fk_deliveries_event_tenant",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "endpoint_id"],
            ["endpoints.organization_id", "endpoints.id"],
            name="fk_deliveries_endpoint_tenant",
            ondelete="RESTRICT",
        ),
        UniqueConstraint(
            "event_id",
            "endpoint_id",
            name="uq_deliveries_event_endpoint",
        ),
        CheckConstraint(
            "attempts >= 0",
            name="ck_deliveries_attempts_nonnegative",
        ),
        CheckConstraint(
            "status IN ('PENDING', 'PROCESSING', 'SUCCEEDED', 'DEAD')",
            name="ck_deliveries_status",
        ),
        Index(
            "idx_deliveries_pending",
            "next_attempt_at",
            "created_at",
            postgresql_where=text("status = 'PENDING'"),
        ),
        Index(
            "idx_deliveries_lease_expiry",
            "lease_expires_at",
            postgresql_where=text("status = 'PROCESSING'"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True,
        default=uuid.uuid4,
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="RESTRICT"),
        nullable=False,
    )

    event_id: Mapped[uuid.UUID] = mapped_column(
        nullable=False,
    )

    endpoint_id: Mapped[uuid.UUID] = mapped_column(
        nullable=False,
    )

    status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default="PENDING",
        server_default="PENDING",
    )

    attempts: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default="0",
    )

    next_attempt_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    locked_by: Mapped[str | None] = mapped_column(
        String(100),
        nullable=True,
    )

    lease_expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    organization: Mapped["Organization"] = relationship(
        back_populates="deliveries",
        foreign_keys="[Delivery.organization_id]",
    )

    event: Mapped["Event"] = relationship(
        back_populates="deliveries",
        primaryjoin=(
            "and_("
            "Event.id == foreign(Delivery.event_id), "
            "Event.organization_id == Delivery.organization_id"
            ")"
        ),
        foreign_keys="[Delivery.event_id]",
    )

    endpoint: Mapped["Endpoint"] = relationship(
        back_populates="deliveries",
        primaryjoin=(
            "and_("
            "Endpoint.id == foreign(Delivery.endpoint_id), "
            "Endpoint.organization_id == Delivery.organization_id"
            ")"
        ),
        foreign_keys="[Delivery.endpoint_id]",
    )

    delivery_attempts: Mapped[list["DeliveryAttempt"]] = relationship(
        back_populates="delivery",
        cascade="all, delete-orphan",
    )