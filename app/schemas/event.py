from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class EventCreate(BaseModel):
    event_type: str = Field(
        min_length=1,
        max_length=150,
        examples=["order.created"],
    )

    payload: dict[str, Any] = Field(
        examples=[
            {
                "order_id": "ORD-1024",
                "amount": 2499,
                "currency": "INR",
            }
        ]
    )


class EventResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    event_type: str
    payload: dict[str, Any]
    created_at: datetime