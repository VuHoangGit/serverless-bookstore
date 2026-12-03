import json
from types import SimpleNamespace

from health_check import app


def test_health_check_returns_version(monkeypatch):
    monkeypatch.setenv("APP_VERSION", "1.2.3")

    response = app.lambda_handler({}, SimpleNamespace())

    assert response["statusCode"] == 200
    assert json.loads(response["body"]) == {"status": "ok", "version": "1.2.3"}
