
import threading
from types import SimpleNamespace

import pytest

import app.workers.worker as worker_module


class FakeSession:
    def __init__(self):
        self.closed = False

    def close(self):
        self.closed = True


def test_worker_processes_claimed_deliveries(monkeypatch):
    stop_event = threading.Event()
    session = FakeSession()

    deliveries = [
        SimpleNamespace(id="delivery-1"),
        SimpleNamespace(id="delivery-2"),
    ]

    processed = []

    def fake_claim(**kwargs):
        return deliveries

    def process_delivery(delivery):
        processed.append(delivery.id)

        if len(processed) == 2:
            stop_event.set()

    monkeypatch.setattr(
        worker_module,
        "SessionLocal",
        lambda: session,
    )

    monkeypatch.setattr(
        worker_module,
        "claim_pending_deliveries",
        fake_claim,
    )

    worker_module.run_worker(
        worker_id="worker-test",
        process_delivery=process_delivery,
        stop_event=stop_event,
    )

    assert processed == ["delivery-1", "delivery-2"]
    assert session.closed


def test_worker_waits_when_queue_is_empty(monkeypatch):
    stop_event = threading.Event()
    session = FakeSession()

    def fake_claim(**kwargs):
        stop_event.set()
        return []

    monkeypatch.setattr(
        worker_module,
        "SessionLocal",
        lambda: session,
    )

    monkeypatch.setattr(
        worker_module,
        "claim_pending_deliveries",
        fake_claim,
    )

    worker_module.run_worker(
        worker_id="worker-test",
        process_delivery=lambda delivery: None,
        stop_event=stop_event,
    )

    assert session.closed


def test_worker_rejects_empty_worker_id():
    with pytest.raises(ValueError):
        worker_module.run_worker(
            worker_id=" ",
            process_delivery=lambda delivery: None,
        )


def test_worker_rejects_invalid_batch_size():
    with pytest.raises(ValueError):
        worker_module.run_worker(
            worker_id="worker-test",
            process_delivery=lambda delivery: None,
            batch_size=0,
        )


def test_worker_rejects_invalid_poll_interval():
    with pytest.raises(ValueError):
        worker_module.run_worker(
            worker_id="worker-test",
            process_delivery=lambda delivery: None,
            poll_interval_seconds=0,
        )
