
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import httpx

from app.queue.states import DeliveryStatus
from app.services.delivery_service import process_delivery


def create_test_objects():
    delivery = SimpleNamespace(
        id="delivery-123",
        event_id="event-123",
        endpoint_id="endpoint-123",
        organization_id="org-123",
        status=DeliveryStatus.PROCESSING,
        attempts=0,
        next_attempt_at=None,
    )

    event = SimpleNamespace(
        id="event-123",
        event_type="order.created",
        payload={"order_id": "ORD-100"},
    )

    endpoint = SimpleNamespace(
        url="https://example.com/webhook",
    )

    attempt = SimpleNamespace(
        id="attempt-123",
        completed_at=None,
        response_status=None,
        response_body_excerpt=None,
        error_message=None,
    )

    return delivery, event, endpoint, attempt


def create_mock_delivery_session(delivery, event, endpoint, attempt):
    db = MagicMock()

    # Make `with SessionLocal() as db` return this same mock.
    db.__enter__.return_value = db
    db.__exit__.return_value = False

    db.execute.side_effect = [
        MagicMock(scalar_one_or_none=MagicMock(return_value=delivery)),
        MagicMock(scalar_one=MagicMock(return_value=event)),
        MagicMock(scalar_one=MagicMock(return_value=endpoint)),
        MagicMock(scalar_one=MagicMock(return_value=delivery)),
        MagicMock(scalar_one=MagicMock(return_value=attempt)),
    ]

    return db


def test_process_delivery_successful_response():
    delivery, event, endpoint, attempt = create_test_objects()

    db = create_mock_delivery_session(
        delivery,
        event,
        endpoint,
        attempt,
    )

    response = httpx.Response(
        status_code=200,
        text="OK",
        request=httpx.Request("POST", endpoint.url),
    )

    mock_client = MagicMock()
    mock_client.post.return_value = response

    with (
        patch(
            "app.services.delivery_service.SessionLocal",
            return_value=db,
        ),
        patch(
            "app.services.delivery_service.httpx.Client",
        ) as client_class,
    ):
        client_class.return_value.__enter__.return_value = mock_client

        process_delivery(delivery)

    assert delivery.attempts == 1
    assert delivery.status == DeliveryStatus.SUCCEEDED

    assert attempt.response_status == 200
    assert attempt.response_body_excerpt == "OK"
    assert attempt.error_message is None
    assert attempt.completed_at is not None

    mock_client.post.assert_called_once()
    assert db.commit.call_count == 2


def test_process_delivery_http_error():
    delivery, event, endpoint, attempt = create_test_objects()

    db = create_mock_delivery_session(
        delivery,
        event,
        endpoint,
        attempt,
    )

    response = httpx.Response(
        status_code=500,
        text="Internal Server Error",
        request=httpx.Request("POST", endpoint.url),
    )

    mock_client = MagicMock()
    mock_client.post.return_value = response

    with (
        patch(
            "app.services.delivery_service.SessionLocal",
            return_value=db,
        ),
        patch(
            "app.services.delivery_service.httpx.Client",
        ) as client_class,
    ):
        client_class.return_value.__enter__.return_value = mock_client

        process_delivery(delivery)

    assert delivery.attempts == 1

    # HTTP 500 is retryable.
    assert delivery.status == DeliveryStatus.PENDING
    assert delivery.next_attempt_at is not None

    assert attempt.response_status == 500
    assert attempt.response_body_excerpt == "Internal Server Error"
    assert attempt.error_message == "Webhook returned HTTP 500"
    assert attempt.completed_at is not None

    mock_client.post.assert_called_once()
    assert db.commit.call_count == 2


def test_process_delivery_network_error():
    delivery, event, endpoint, attempt = create_test_objects()

    db = create_mock_delivery_session(
        delivery,
        event,
        endpoint,
        attempt,
    )

    mock_client = MagicMock()
    mock_client.post.side_effect = httpx.ConnectError(
        "Connection refused"
    )

    with (
        patch(
            "app.services.delivery_service.SessionLocal",
            return_value=db,
        ),
        patch(
            "app.services.delivery_service.httpx.Client",
        ) as client_class,
    ):
        client_class.return_value.__enter__.return_value = mock_client

        process_delivery(delivery)

    assert delivery.attempts == 1

    # Network failures are retryable.
    assert delivery.status == DeliveryStatus.PENDING
    assert delivery.next_attempt_at is not None

    assert attempt.response_status is None
    assert "Connection refused" in attempt.error_message
    assert attempt.completed_at is not None

    mock_client.post.assert_called_once()
    assert db.commit.call_count == 2


def test_process_delivery_ignores_non_processing_delivery():
    delivery, event, endpoint, attempt = create_test_objects()

    delivery.status = DeliveryStatus.SUCCEEDED

    db = create_mock_delivery_session(
        delivery,
        event,
        endpoint,
        attempt,
    )

    with (
        patch(
            "app.services.delivery_service.SessionLocal",
            return_value=db,
        ),
        patch(
            "app.services.delivery_service.httpx.Client",
        ) as client_class,
    ):
        process_delivery(delivery)

    assert delivery.attempts == 0
    assert delivery.status == DeliveryStatus.SUCCEEDED

    db.commit.assert_not_called()
    client_class.assert_not_called()
