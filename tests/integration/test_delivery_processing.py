
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock, patch

import httpx
from sqlalchemy import select

from app.models.delivery import Delivery
from app.models.delivery_attempt import DeliveryAttempt
from app.queue.states import DeliveryStatus
from app.services import delivery_service
from app.services.delivery_service import process_delivery
from tests.integration.test_queue import create_test_delivery


def mark_delivery_as_processing(db_session, delivery):
    delivery.status = DeliveryStatus.PROCESSING
    db_session.flush()
    return delivery


def mock_session_local(monkeypatch, db_session):
    @contextmanager
    def fake_session_local():
        yield db_session

    monkeypatch.setattr(
        delivery_service,
        "SessionLocal",
        fake_session_local,
    )


def test_successful_delivery_updates_database(
    db_session,
    monkeypatch,
):
    delivery = create_test_delivery(db_session)
    mark_delivery_as_processing(db_session, delivery)
    mock_session_local(monkeypatch, db_session)

    response = MagicMock()
    response.status_code = 200
    response.text = '{"message": "delivered"}'

    mock_client = MagicMock()
    mock_client.__enter__.return_value = mock_client
    mock_client.__exit__.return_value = False
    mock_client.post.return_value = response

    with patch(
        "app.services.delivery_service.httpx.Client",
        return_value=mock_client,
    ):
        process_delivery(delivery)

    db_session.expire_all()

    stored_delivery = db_session.execute(
        select(Delivery).where(Delivery.id == delivery.id)
    ).scalar_one()

    attempt = db_session.execute(
        select(DeliveryAttempt).where(
            DeliveryAttempt.delivery_id == delivery.id
        )
    ).scalar_one()

    assert stored_delivery.status == DeliveryStatus.SUCCEEDED
    assert stored_delivery.attempts == 1

    assert attempt.attempt_number == 1
    assert attempt.response_status == 200
    assert attempt.response_body_excerpt == '{"message": "delivered"}'
    assert attempt.error_message is None
    assert attempt.completed_at is not None

    mock_client.post.assert_called_once()


def test_retryable_http_failure_schedules_retry(
    db_session,
    monkeypatch,
):
    delivery = create_test_delivery(db_session)
    mark_delivery_as_processing(db_session, delivery)
    mock_session_local(monkeypatch, db_session)

    before_processing = datetime.now(timezone.utc)

    response = MagicMock()
    response.status_code = 500
    response.text = '{"error": "server error"}'

    mock_client = MagicMock()
    mock_client.__enter__.return_value = mock_client
    mock_client.__exit__.return_value = False
    mock_client.post.return_value = response

    with patch(
        "app.services.delivery_service.httpx.Client",
        return_value=mock_client,
    ):
        process_delivery(delivery)

    db_session.expire_all()

    stored_delivery = db_session.execute(
        select(Delivery).where(Delivery.id == delivery.id)
    ).scalar_one()

    attempt = db_session.execute(
        select(DeliveryAttempt).where(
            DeliveryAttempt.delivery_id == delivery.id
        )
    ).scalar_one()

    assert stored_delivery.status == DeliveryStatus.PENDING
    assert stored_delivery.attempts == 1
    assert stored_delivery.next_attempt_at is not None

    # First retry should be scheduled approximately 5 seconds later.
    assert stored_delivery.next_attempt_at >= (
        before_processing + timedelta(seconds=4)
    )

    assert attempt.attempt_number == 1
    assert attempt.response_status == 500
    assert attempt.response_body_excerpt == '{"error": "server error"}'
    assert attempt.error_message == "Webhook returned HTTP 500"
    assert attempt.completed_at is not None


def test_non_retryable_http_failure_marks_delivery_dead(
    db_session,
    monkeypatch,
):
    delivery = create_test_delivery(db_session)
    mark_delivery_as_processing(db_session, delivery)
    mock_session_local(monkeypatch, db_session)

    response = MagicMock()
    response.status_code = 400
    response.text = '{"error": "bad request"}'

    mock_client = MagicMock()
    mock_client.__enter__.return_value = mock_client
    mock_client.__exit__.return_value = False
    mock_client.post.return_value = response

    with patch(
        "app.services.delivery_service.httpx.Client",
        return_value=mock_client,
    ):
        process_delivery(delivery)

    db_session.expire_all()

    stored_delivery = db_session.execute(
        select(Delivery).where(Delivery.id == delivery.id)
    ).scalar_one()

    attempt = db_session.execute(
        select(DeliveryAttempt).where(
            DeliveryAttempt.delivery_id == delivery.id
        )
    ).scalar_one()

    assert stored_delivery.status == DeliveryStatus.DEAD
    assert stored_delivery.attempts == 1

    assert attempt.attempt_number == 1
    assert attempt.response_status == 400
    assert attempt.response_body_excerpt == '{"error": "bad request"}'
    assert attempt.error_message == "Webhook returned HTTP 400"
    assert attempt.completed_at is not None


def test_network_failure_schedules_retry(
    db_session,
    monkeypatch,
):
    delivery = create_test_delivery(db_session)
    mark_delivery_as_processing(db_session, delivery)
    mock_session_local(monkeypatch, db_session)

    before_processing = datetime.now(timezone.utc)

    mock_client = MagicMock()
    mock_client.__enter__.return_value = mock_client
    mock_client.__exit__.return_value = False

    mock_client.post.side_effect = httpx.ConnectError(
        "Connection refused"
    )

    with patch(
        "app.services.delivery_service.httpx.Client",
        return_value=mock_client,
    ):
        process_delivery(delivery)

    db_session.expire_all()

    stored_delivery = db_session.execute(
        select(Delivery).where(Delivery.id == delivery.id)
    ).scalar_one()

    attempt = db_session.execute(
        select(DeliveryAttempt).where(
            DeliveryAttempt.delivery_id == delivery.id
        )
    ).scalar_one()

    assert stored_delivery.status == DeliveryStatus.PENDING
    assert stored_delivery.attempts == 1
    assert stored_delivery.next_attempt_at is not None

    assert stored_delivery.next_attempt_at >= (
        before_processing + timedelta(seconds=4)
    )

    assert attempt.attempt_number == 1
    assert attempt.response_status is None
    assert attempt.response_body_excerpt is None
    assert attempt.error_message == "Connection refused"
    assert attempt.completed_at is not None
