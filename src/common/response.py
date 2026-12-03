"""Shared API Gateway response helpers."""

import json
from decimal import Decimal
from typing import Any


_CORS_HEADERS = {
    "Access-Control-Allow-Origin": "*",
    "Access-Control-Allow-Headers": "Content-Type,Authorization",
    "Access-Control-Allow-Methods": "GET,POST,DELETE,OPTIONS",
    "Content-Type": "application/json",
}


def _json_default(value: Any) -> int | float:
    """Convert DynamoDB Decimal values to JSON-compatible numbers."""
    if isinstance(value, Decimal):
        if value == value.to_integral_value():
            return int(value)
        return float(value)
    raise TypeError("Object of type {} is not JSON serializable".format(type(value).__name__))


def build_response(status: int, body: Any) -> dict[str, Any]:
    """Build a JSON response with the API's standard CORS headers."""
    return {
        "statusCode": status,
        "headers": dict(_CORS_HEADERS),
        "body": json.dumps(body, default=_json_default),
    }


def build_error(status: int, message: str, request_id: str) -> dict[str, Any]:
    """Build a standard API error response with a traceable request ID."""
    return build_response(status, {"error": message, "requestId": request_id})
