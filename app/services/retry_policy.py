
RETRYABLE_STATUS_CODES = {
    408,  # Request Timeout
    429,  # Too Many Requests
    500,  # Internal Server Error
    502,  # Bad Gateway
    503,  # Service Unavailable
    504,  # Gateway Timeout
}

BASE_RETRY_DELAY_SECONDS = 5
MAX_RETRY_DELAY_SECONDS = 300


def should_retry(
    response_status: int | None,
    network_error: bool = False,
) -> bool:
    """
    Decide whether a failed webhook delivery should be retried.

    Network errors are retryable.
    HTTP responses are retried only for explicitly retryable status codes.
    """

    if network_error:
        return True

    if response_status is None:
        return False

    return response_status in RETRYABLE_STATUS_CODES


def calculate_retry_delay(
    failed_attempt_number: int,
) -> int:
    """
    Calculate exponential backoff delay in seconds.

    Attempt 1 -> 5 seconds
    Attempt 2 -> 10 seconds
    Attempt 3 -> 20 seconds
    Attempt 4 -> 40 seconds

    Delay is capped at 300 seconds.
    """

    if failed_attempt_number <= 0:
        raise ValueError("Failed attempt number must be greater than zero.")

    delay = BASE_RETRY_DELAY_SECONDS * (
        2 ** (failed_attempt_number - 1)
    )

    return min(delay, MAX_RETRY_DELAY_SECONDS)
