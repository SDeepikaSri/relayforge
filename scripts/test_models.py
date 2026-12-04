from app.core.database import Base
from app.models import (
    Organization,
    APIKey,
    Endpoint,
    Event,
    Delivery,
    DeliveryAttempt,
)


EXPECTED_TABLES = {
    "organizations",
    "api_keys",
    "endpoints",
    "events",
    "deliveries",
    "delivery_attempts",
}


def test_model_registration():
    registered_tables = set(Base.metadata.tables.keys())

    print("Registered tables:")

    for table_name in sorted(registered_tables):
        print("-", table_name)

    assert registered_tables == EXPECTED_TABLES

    print("\nAll six models registered successfully!")


if __name__ == "__main__":
    test_model_registration()