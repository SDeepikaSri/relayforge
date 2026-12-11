
from types import SimpleNamespace
from unittest.mock import MagicMock

import httpx

from app.services.delivery_service import send_webhook


def test_send_webhook_sends_event_payload():
    event = SimpleNamespace(
        id="event-123",
        event_type="order.created",
        payload={"order_id": "ORD-100"},
    )

    endpoint = SimpleNamespace(
        url="https://example.com/webhook",
    )

    delivery = SimpleNamespace(
        id="delivery-123",
        event_id=event.id,
        endpoint_id="endpoint-123",
        organization_id="org-123",
    )

    db = MagicMock()

    db.execute.side_effect = [
        MagicMock(scalar_one=MagicMock(return_value=event)),
        MagicMock(scalar_one=MagicMock(return_value=endpoint)),
    ]

    expected_response = httpx.Response(
        status_code=200,
        request=httpx.Request("POST", endpoint.url),
    )

    mock_client = MagicMock()
    mock_client.post.return_value = expected_response

    class FakeClient:
        def __init__(self, timeout):
            assert timeout == 10.0

        def __enter__(self):
            return mock_client

        def __exit__(self, *args):
            return None

    from unittest.mock import patch

    with patch(
        "app.services.delivery_service.httpx.Client",
        FakeClient,
    ):
        response = send_webhook(db, delivery)

    assert response.status_code == 200

    mock_client.post.assert_called_once_with(
        endpoint.url,
        json=event.payload,
        headers={
            "Content-Type": "application/json",
            "X-RelayForge-Event-ID": "event-123",
            "X-RelayForge-Event-Type": "order.created",
            "X-RelayForge-Delivery-ID": "delivery-123",
        },
    )
