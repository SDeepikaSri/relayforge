from app.core.database import Base
from app.models import (
    Organization,
    APIKey,
    Endpoint,
    Event,
    Delivery,
    DeliveryAttempt,
)


for table_name, table in Base.metadata.tables.items():

    print(f"\nTABLE: {table_name}")
    print("-" * 60)

    for column in table.columns:
        print(
            f"Column: {column.name:<25}"
            f"Type: {str(column.type):<20}"
            f"Nullable: {column.nullable}"
            f"Primary Key: {column.primary_key}"
        )

    print("\nConstraints:")

    for constraint in table.constraints:
        print("-", constraint)

    print("\nIndexes:")

    for index in table.indexes:
        print("-", index.name)