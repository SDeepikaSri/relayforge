
import pytest

from app.services.retry_policy import (
    calculate_retry_delay,
    should_retry,
)


@pytest.mark.parametrize(
    "status_code",
    [408, 429, 500, 502, 503, 504],
)
def test_retryable_http_status_codes(status_code):
    assert should_retry(status_code) is True


@pytest.mark.parametrize(
    "status_code",
    [200, 201, 301, 400, 401, 403, 404],
)
def test_non_retryable_http_status_codes(status_code):
    assert should_retry(status_code) is False


def test_network_error_is_retryable():
    assert should_retry(None, network_error=True) is True


def test_missing_response_without_network_error_is_not_retryable():
    assert should_retry(None) is False


@pytest.mark.parametrize(
    ("attempt_number", "expected_delay"),
    [
        (1, 5),
        (2, 10),
        (3, 20),
        (4, 40),
        (5, 80),
        (6, 160),
        (7, 300),
        (8, 300),
        (10, 300),
    ],
)
def test_calculate_retry_delay(attempt_number, expected_delay):
    assert calculate_retry_delay(attempt_number) == expected_delay


def test_retry_delay_rejects_zero_attempt():
    with pytest.raises(ValueError):
        calculate_retry_delay(0)


def test_retry_delay_rejects_negative_attempt():
    with pytest.raises(ValueError):
        calculate_retry_delay(-1)
