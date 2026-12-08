
import hashlib
import json
from typing import Any


def generate_request_hash(
    event_type: str,
    payload: dict[str, Any],
) -> str:
    request_data = {
        "event_type": event_type,
        "payload": payload,
    }

    canonical_data = json.dumps(
        request_data,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    )

    return hashlib.sha256(
        canonical_data.encode("utf-8")
    ).hexdigest()
