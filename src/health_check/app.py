"""Return a lightweight application health response."""

import os
from typing import Any

from common.response import build_response


def lambda_handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    """Report that the API process is reachable without probing dependencies."""
    return build_response(
        200,
        {"status": "ok", "version": os.environ.get("APP_VERSION", "1.0.0")},
    )
