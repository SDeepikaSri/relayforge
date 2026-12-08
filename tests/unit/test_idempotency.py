
from app.services.idempotency import generate_request_hash


def test_same_payload_generates_same_hash():
    hash_one = generate_request_hash(
        "order.created",
        {"order_id": "ORD-1024", "amount": 2499},
    )

    hash_two = generate_request_hash(
        "order.created",
        {"amount": 2499, "order_id": "ORD-1024"},
    )

    assert hash_one == hash_two


def test_different_payload_generates_different_hash():
    hash_one = generate_request_hash(
        "order.created",
        {"order_id": "ORD-1024"},
    )

    hash_two = generate_request_hash(
        "order.created",
        {"order_id": "ORD-1025"},
    )

    assert hash_one != hash_two


def test_different_event_type_generates_different_hash():
    hash_one = generate_request_hash(
        "order.created",
        {"order_id": "ORD-1024"},
    )

    hash_two = generate_request_hash(
        "order.updated",
        {"order_id": "ORD-1024"},
    )

    assert hash_one != hash_two
