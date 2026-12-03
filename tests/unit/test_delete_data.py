import json
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from botocore.exceptions import ClientError

from delete_data import app


BOOK_ID = "ac1e4f0e-1740-433b-b297-3bb56b5c3a11"


def _event(book_id=BOOK_ID, owner_sub=None):
    authorizer = {"claims": {"sub": owner_sub}} if owner_sub else {}
    return {
        "pathParameters": {"id": book_id},
        "requestContext": {
            "requestId": "request-delete",
            "authorizer": authorizer,
        },
    }


def _mocks(monkeypatch, item):
    table = Mock()
    table.get_item.return_value = {"Item": item}
    conditional_error = type("ConditionalCheckFailedException", (Exception,), {})
    table.meta.client.exceptions.ConditionalCheckFailedException = conditional_error
    dynamodb = Mock()
    dynamodb.Table.return_value = table
    s3 = Mock()
    monkeypatch.setattr(app.boto3, "resource", Mock(return_value=dynamodb))
    monkeypatch.setattr(app.boto3, "client", Mock(return_value=s3))
    monkeypatch.setenv("TABLE_NAME", "books-dev")
    monkeypatch.setenv("BUCKET_ORIGINAL", "original-bucket")
    monkeypatch.setenv("BUCKET_RESIZED", "resized-bucket")
    return table, s3


def test_delete_removes_objects_and_record(monkeypatch):
    table, s3 = _mocks(
        monkeypatch,
        {
            "id": BOOK_ID,
            "ownerSub": "book-owner",
            "imageKey": "original/{}.png".format(BOOK_ID),
            "resizedKey": "resized/{}.jpg".format(BOOK_ID),
        },
    )

    response = app.lambda_handler(
        _event(owner_sub="book-owner"),
        SimpleNamespace(aws_request_id="lambda-delete"),
    )

    assert response["statusCode"] == 200
    assert json.loads(response["body"]) == {"id": BOOK_ID, "deleted": True}
    table.get_item.assert_called_once_with(Key={"id": BOOK_ID}, ConsistentRead=True)
    table.update_item.assert_called_once()
    assert s3.delete_object.call_count == 2
    s3.delete_object.assert_any_call(
        Bucket="original-bucket",
        Key="original/{}.png".format(BOOK_ID),
    )
    s3.delete_object.assert_any_call(
        Bucket="resized-bucket",
        Key="resized/{}.jpg".format(BOOK_ID),
    )
    table.delete_item.assert_called_once()


def test_delete_returns_404_for_missing_book(monkeypatch):
    table, s3 = _mocks(monkeypatch, None)

    response = app.lambda_handler(
        _event(owner_sub="book-owner"),
        SimpleNamespace(aws_request_id="lambda-delete"),
    )

    assert response["statusCode"] == 404
    assert json.loads(response["body"])["requestId"] == "lambda-delete"
    table.update_item.assert_not_called()
    table.delete_item.assert_not_called()
    s3.delete_object.assert_not_called()


def test_delete_returns_403_for_another_owner(monkeypatch):
    table, s3 = _mocks(
        monkeypatch,
        {"id": BOOK_ID, "ownerSub": "book-owner", "imageKey": "original/{}.jpg".format(BOOK_ID)},
    )

    response = app.lambda_handler(
        _event(owner_sub="different-user"),
        SimpleNamespace(aws_request_id="lambda-delete"),
    )

    assert response["statusCode"] == 403
    table.update_item.assert_not_called()
    table.delete_item.assert_not_called()
    s3.delete_object.assert_not_called()


def test_delete_keeps_record_when_s3_cleanup_fails(monkeypatch):
    table, s3 = _mocks(
        monkeypatch,
        {"id": BOOK_ID, "ownerSub": "book-owner", "imageKey": "original/{}.jpg".format(BOOK_ID)},
    )
    s3.delete_object.side_effect = ClientError(
        {"Error": {"Code": "AccessDenied", "Message": "Forbidden"}},
        "DeleteObject",
    )

    response = app.lambda_handler(
        _event(owner_sub="book-owner"),
        SimpleNamespace(aws_request_id="lambda-delete"),
    )

    assert response["statusCode"] == 500
    assert json.loads(response["body"])["requestId"] == "lambda-delete"
    table.update_item.assert_called_once()
    table.delete_item.assert_not_called()


def test_delete_rejects_missing_cognito_subject(monkeypatch):
    table, s3 = _mocks(monkeypatch, None)

    response = app.lambda_handler(_event(), SimpleNamespace(aws_request_id="lambda-delete"))

    assert response["statusCode"] == 401
    table.get_item.assert_not_called()
    s3.delete_object.assert_not_called()


@pytest.mark.parametrize("book_id", ["", "not-a-uuid"])
def test_delete_rejects_invalid_book_id(monkeypatch, book_id):
    table, s3 = _mocks(monkeypatch, None)

    response = app.lambda_handler(
        _event(book_id),
        SimpleNamespace(aws_request_id="lambda-delete"),
    )

    assert response["statusCode"] == 400
    table.get_item.assert_not_called()
    s3.delete_object.assert_not_called()
