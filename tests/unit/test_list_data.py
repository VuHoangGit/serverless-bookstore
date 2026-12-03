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
    monkeypatch.setattr(app.boto3, "client", Mock(return_value=Mock()))
    monkeypatch.setenv("TABLE_NAME", "books-dev")
    monkeypatch.setenv("BUCKET_ORIGINAL", "bookstore-original")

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
    monkeypatch.setattr(app.boto3, "client", Mock(return_value=Mock()))
    monkeypatch.setenv("TABLE_NAME", "books-dev")
    monkeypatch.setenv("BUCKET_ORIGINAL", "bookstore-original")

    response = app.lambda_handler({}, SimpleNamespace(aws_request_id="request-2"))

    assert response["statusCode"] == 200
    assert json.loads(response["body"]) == [{"id": "book-1"}, {"id": "book-2"}]


def test_lambda_handler_adds_presigned_url_for_private_image(monkeypatch):
    paginator = Mock()
    paginator.paginate.return_value = [{"Items": [{"id": "book-1", "imageKey": "original/book-1.jpg"}]}]
    table = SimpleNamespace(name="books-dev", meta=SimpleNamespace(client=Mock()))
    table.meta.client.get_paginator.return_value = paginator
    dynamodb = Mock()
    dynamodb.Table.return_value = table
    s3 = Mock()
    s3.generate_presigned_url.return_value = "https://signed.example/image"
    monkeypatch.setattr(app.boto3, "resource", Mock(return_value=dynamodb))
    monkeypatch.setattr(app.boto3, "client", Mock(return_value=s3))
    monkeypatch.setenv("TABLE_NAME", "books-dev")
    monkeypatch.setenv("BUCKET_ORIGINAL", "bookstore-original")

    response = app.lambda_handler({}, SimpleNamespace(aws_request_id="request-image"))

    assert response["statusCode"] == 200
    assert json.loads(response["body"]) == [
        {
            "id": "book-1",
            "imageKey": "original/book-1.jpg",
            "imageUrl": "https://signed.example/image",
        }
    ]
    s3.generate_presigned_url.assert_called_once_with(
        "get_object",
        Params={"Bucket": "bookstore-original", "Key": "original/book-1.jpg"},
        ExpiresIn=900,
    )


def test_lambda_handler_prefers_thumbnail_and_returns_original_fallback(monkeypatch):
    paginator = Mock()
    paginator.paginate.return_value = [
        {
            "Items": [
                {
                    "id": "book-1",
                    "imageKey": "original/book-1.png",
                    "resizedKey": "resized/book-1.jpg",
                }
            ]
        }
    ]
    table = SimpleNamespace(name="books-dev", meta=SimpleNamespace(client=Mock()))
    table.meta.client.get_paginator.return_value = paginator
    dynamodb = Mock()
    dynamodb.Table.return_value = table
    s3 = Mock()
    s3.generate_presigned_url.side_effect = [
        "https://signed.example/original",
        "https://signed.example/resized",
    ]
    monkeypatch.setattr(app.boto3, "resource", Mock(return_value=dynamodb))
    monkeypatch.setattr(app.boto3, "client", Mock(return_value=s3))
    monkeypatch.setenv("TABLE_NAME", "books-dev")
    monkeypatch.setenv("BUCKET_ORIGINAL", "bookstore-original")
    monkeypatch.setenv("BUCKET_RESIZED", "bookstore-resized")

    response = app.lambda_handler({}, SimpleNamespace(aws_request_id="request-resized"))

    assert json.loads(response["body"]) == [
        {
            "id": "book-1",
            "imageKey": "original/book-1.png",
            "resizedKey": "resized/book-1.jpg",
            "imageUrl": "https://signed.example/resized",
            "originalImageUrl": "https://signed.example/original",
        }
    ]
    assert s3.generate_presigned_url.call_args_list[0].kwargs["Params"]["Bucket"] == "bookstore-original"
    assert s3.generate_presigned_url.call_args_list[1].kwargs["Params"]["Bucket"] == "bookstore-resized"


def test_lambda_handler_hides_books_marked_for_deletion(monkeypatch):
    paginator = Mock()
    paginator.paginate.return_value = [
        {"Items": [{"id": "book-1", "status": "deleting"}]}
    ]
    table = SimpleNamespace(name="books-dev", meta=SimpleNamespace(client=Mock()))
    table.meta.client.get_paginator.return_value = paginator
    dynamodb = Mock()
    dynamodb.Table.return_value = table
    monkeypatch.setattr(app.boto3, "resource", Mock(return_value=dynamodb))
    monkeypatch.setenv("TABLE_NAME", "books-dev")

    response = app.lambda_handler({}, SimpleNamespace(aws_request_id="request-hidden"))

    assert json.loads(response["body"]) == []


def test_lambda_handler_returns_traceable_error_on_unexpected_failure(monkeypatch):
    monkeypatch.setattr(app.boto3, "resource", Mock(side_effect=RuntimeError("failure")))
    monkeypatch.setenv("TABLE_NAME", "books-dev")

    response = app.lambda_handler({}, SimpleNamespace(aws_request_id="request-3"))

    assert response["statusCode"] == 500
    assert json.loads(response["body"]) == {
        "error": "Internal server error",
        "requestId": "request-3",
    }
