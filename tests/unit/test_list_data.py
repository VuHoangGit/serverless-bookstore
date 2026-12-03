import json
from types import SimpleNamespace
from unittest.mock import Mock

from list_data import app


def test_lambda_handler_returns_empty_list_when_table_is_empty(monkeypatch):
    paginator = Mock()
    paginator.paginate.return_value = [{"Items": []}]
    table = SimpleNamespace(name="books-dev", meta=SimpleNamespace(client=Mock()))
    table.meta.client.get_paginator.return_value = paginator
    dynamodb = Mock()
    dynamodb.Table.return_value = table
    monkeypatch.setattr(app.boto3, "resource", Mock(return_value=dynamodb))
    monkeypatch.setenv("TABLE_NAME", "books-dev")

    response = app.lambda_handler({}, SimpleNamespace(aws_request_id="request-1"))

    assert response["statusCode"] == 200
    assert json.loads(response["body"]) == []
    paginator.paginate.assert_called_once_with(TableName="books-dev")


def test_lambda_handler_combines_all_scan_pages(monkeypatch):
    paginator = Mock()
    paginator.paginate.return_value = [
        {"Items": [{"id": "book-1"}]},
        {"Items": [{"id": "book-2"}]},
    ]
    table = SimpleNamespace(name="books-dev", meta=SimpleNamespace(client=Mock()))
    table.meta.client.get_paginator.return_value = paginator
    dynamodb = Mock()
    dynamodb.Table.return_value = table
    monkeypatch.setattr(app.boto3, "resource", Mock(return_value=dynamodb))
    monkeypatch.setenv("TABLE_NAME", "books-dev")

    response = app.lambda_handler({}, SimpleNamespace(aws_request_id="request-2"))

    assert response["statusCode"] == 200
    assert json.loads(response["body"]) == [{"id": "book-1"}, {"id": "book-2"}]


def test_lambda_handler_returns_traceable_error_on_unexpected_failure(monkeypatch):
    monkeypatch.setattr(app.boto3, "resource", Mock(side_effect=RuntimeError("failure")))
    monkeypatch.setenv("TABLE_NAME", "books-dev")

    response = app.lambda_handler({}, SimpleNamespace(aws_request_id="request-3"))

    assert response["statusCode"] == 500
    assert json.loads(response["body"]) == {
        "error": "Internal server error",
        "requestId": "request-3",
    }
