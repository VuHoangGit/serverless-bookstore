import json
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import UUID

import pytest

from botocore.exceptions import ClientError

from write_data import app


def _event(route, payload, owner_sub="test-user"):
    authorizer = {"claims": {"sub": owner_sub}} if owner_sub else {}
    return {
        "resource": route,
        "httpMethod": "POST",
        "body": json.dumps(payload),
        "isBase64Encoded": False,
        "requestContext": {"requestId": "request-write", "authorizer": authorizer},
    }


def test_upload_url_rejects_non_image_content_type(monkeypatch):
    s3_client = Mock()
    monkeypatch.setattr(app.boto3, "client", Mock(return_value=s3_client))

    response = app.lambda_handler(
        _event("/books/upload-url", {"contentType": "application/pdf"}),
        SimpleNamespace(aws_request_id="request-pdf"),
    )

    assert response["statusCode"] == 400
    assert "Only JPG and PNG" in json.loads(response["body"])["error"]
    s3_client.generate_presigned_post.assert_not_called()


def test_upload_url_restricts_image_type_size_and_expiry(monkeypatch):
    s3_client = Mock()
    s3_client.generate_presigned_post.return_value = {
        "url": "https://upload.example",
        "fields": {"key": "original/test.png"},
    }
    monkeypatch.setattr(app.boto3, "client", Mock(return_value=s3_client))
    monkeypatch.setenv("BUCKET_ORIGINAL", "bookstore-original")

    response = app.lambda_handler(
        _event("/books/upload-url", {"contentType": "image/png"}),
        SimpleNamespace(aws_request_id="request-upload"),
    )

    body = json.loads(response["body"])
    args = s3_client.generate_presigned_post.call_args.kwargs
    assert response["statusCode"] == 200
    assert UUID(body["id"])
    assert body["imageKey"] == "original/{}.png".format(body["id"])
    assert body["uploadUrl"] == "https://upload.example"
    assert body["expiresIn"] == 900
    assert ["content-length-range", 1, 5 * 1024 * 1024] in args["Conditions"]
    assert {"Content-Type": "image/png"} in args["Conditions"]


def test_create_book_rejects_invalid_price(monkeypatch):
    s3_client = Mock()
    monkeypatch.setattr(app.boto3, "client", Mock(return_value=s3_client))

    response = app.lambda_handler(
        _event(
            "/books",
            {
                "id": "ac1e4f0e-1740-433b-b297-3bb56b5c3a11",
                "title": "Book",
                "author": "Author",
                "price": "abc",
                "contentType": "image/jpeg",
            },
        ),
        SimpleNamespace(aws_request_id="request-price"),
    )

    assert response["statusCode"] == 400
    assert json.loads(response["body"])["requestId"] == "request-price"
    s3_client.head_object.assert_not_called()


def test_create_book_rejects_when_upload_is_missing(monkeypatch):
    s3_client = Mock()
    s3_client.head_object.side_effect = ClientError(
        {"Error": {"Code": "404", "Message": "Not Found"}},
        "HeadObject",
    )
    monkeypatch.setattr(app.boto3, "client", Mock(return_value=s3_client))
    monkeypatch.setenv("BUCKET_ORIGINAL", "bookstore-original")

    response = app.lambda_handler(
        _event(
            "/books",
            {
                "id": "ac1e4f0e-1740-433b-b297-3bb56b5c3a11",
                "title": "Book",
                "author": "Author",
                "price": "12.50",
                "contentType": "image/jpeg",
            },
        ),
        SimpleNamespace(aws_request_id="request-no-upload"),
    )

    assert response["statusCode"] == 400
    assert "Upload the matching image" in json.loads(response["body"])["error"]


def test_create_book_does_not_hide_s3_access_denied(monkeypatch):
    s3_client = Mock()
    s3_client.head_object.side_effect = ClientError(
        {"Error": {"Code": "403", "Message": "Forbidden"}},
        "HeadObject",
    )
    monkeypatch.setattr(app.boto3, "client", Mock(return_value=s3_client))
    monkeypatch.setenv("BUCKET_ORIGINAL", "bookstore-original")

    response = app.lambda_handler(
        _event(
            "/books",
            {
                "id": "ac1e4f0e-1740-433b-b297-3bb56b5c3a11",
                "title": "Book",
                "author": "Author",
                "price": "12.50",
                "contentType": "image/jpeg",
            },
        ),
        SimpleNamespace(aws_request_id="request-access-denied"),
    )

    assert response["statusCode"] == 500
    assert json.loads(response["body"])["requestId"] == "request-access-denied"


@pytest.mark.parametrize(
    ("content_type", "extension", "signature"),
    [
        ("image/jpeg", "jpg", b"\xff\xd8\xff\xe0\x00\x10JF"),
        ("image/png", "png", b"\x89PNG\r\n\x1a\n"),
    ],
)
def test_create_book_verifies_uploaded_image_and_saves_metadata(
    monkeypatch,
    content_type,
    extension,
    signature,
):
    s3_client = Mock()
    s3_client.head_object.return_value = {
        "ContentLength": 1024,
        "ContentType": content_type,
    }
    image_body = Mock()
    image_body.read.return_value = signature
    s3_client.get_object.return_value = {"Body": image_body}
    monkeypatch.setattr(app.boto3, "client", Mock(return_value=s3_client))
    table = Mock()
    dynamodb = Mock()
    dynamodb.Table.return_value = table
    monkeypatch.setattr(app.boto3, "resource", Mock(return_value=dynamodb))
    monkeypatch.setenv("BUCKET_ORIGINAL", "bookstore-original")
    monkeypatch.setenv("TABLE_NAME", "books-dev")
    image_id = "ac1e4f0e-1740-433b-b297-3bb56b5c3a11"

    response = app.lambda_handler(
        _event(
            "/books",
            {
                "id": image_id,
                "title": "  Book  ",
                "author": "Author",
                "price": "12.50",
                "description": "Description",
                "contentType": content_type,
            },
        ),
        SimpleNamespace(aws_request_id="request-create"),
    )

    assert response["statusCode"] == 201
    assert json.loads(response["body"]) == {"id": image_id}
    s3_client.head_object.assert_called_once_with(
        Bucket="bookstore-original",
        Key="original/{}.{}".format(image_id, extension),
    )
    s3_client.get_object.assert_called_once_with(
        Bucket="bookstore-original",
        Key="original/{}.{}".format(image_id, extension),
        Range="bytes=0-7",
    )
    image_body.close.assert_called_once_with()
    item = table.put_item.call_args.kwargs["Item"]
    assert item["id"] == image_id
    assert item["title"] == "Book"
    assert item["price"] == Decimal("12.50")
    assert item["imageKey"] == "original/{}.{}".format(image_id, extension)
    assert item["resizedKey"] == "resized/{}.jpg".format(image_id)
    assert item["ownerSub"] == "test-user"
    assert item["status"] == "active"
    assert item["createdAt"].endswith("Z")


def test_create_book_rejects_missing_cognito_subject(monkeypatch):
    s3_client = Mock()
    monkeypatch.setattr(app.boto3, "client", Mock(return_value=s3_client))
    ddb_resource = Mock()
    monkeypatch.setattr(app.boto3, "resource", ddb_resource)

    response = app.lambda_handler(
        _event("/books", {}, owner_sub=None),
        SimpleNamespace(aws_request_id="request-no-auth"),
    )

    assert response["statusCode"] == 401
    assert json.loads(response["body"])["error"] == "Authentication required"
    s3_client.head_object.assert_not_called()
    ddb_resource.assert_not_called()


def test_create_book_rejects_mime_type_with_non_image_content(monkeypatch):
    s3_client = Mock()
    s3_client.head_object.return_value = {
        "ContentLength": 1024,
        "ContentType": "image/jpeg",
    }
    image_body = Mock()
    image_body.read.return_value = b"not an image"
    s3_client.get_object.return_value = {"Body": image_body}
    monkeypatch.setattr(app.boto3, "client", Mock(return_value=s3_client))
    monkeypatch.setenv("BUCKET_ORIGINAL", "bookstore-original")

    response = app.lambda_handler(
        _event(
            "/books",
            {
                "id": "ac1e4f0e-1740-433b-b297-3bb56b5c3a11",
                "title": "Book",
                "author": "Author",
                "price": "12.50",
                "contentType": "image/jpeg",
            },
        ),
        SimpleNamespace(aws_request_id="request-mime-spoof"),
    )

    assert response["statusCode"] == 400
    assert "does not match" in json.loads(response["body"])["error"]
    image_body.close.assert_called_once_with()
