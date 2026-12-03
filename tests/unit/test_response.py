import json
from decimal import Decimal

from common.response import build_error, build_response


def test_build_response_includes_cors_and_serializes_decimal():
    response = build_response(200, [{"price": Decimal("12.50")}])

    assert response["statusCode"] == 200
    assert response["headers"]["Access-Control-Allow-Origin"] == "*"
    assert "DELETE" in response["headers"]["Access-Control-Allow-Methods"]
    assert json.loads(response["body"]) == [{"price": 12.5}]


def test_build_error_includes_request_id():
    response = build_error(500, "Internal server error", "request-123")

    assert json.loads(response["body"]) == {
        "error": "Internal server error",
        "requestId": "request-123",
    }
