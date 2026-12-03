from io import BytesIO
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from PIL import Image

from resize_image import app


IMAGE_ID = "ac1e4f0e-1740-433b-b297-3bb56b5c3a11"


def _image_bytes(image_format="PNG", size=(800, 200), color="red"):
    image = Image.new("RGB", size, color)
    output = BytesIO()
    image.save(output, format=image_format)
    return output.getvalue()


def _s3_event(key):
    return {
        "Records": [
            {
                "eventSource": "aws:s3",
                "s3": {
                    "bucket": {"name": "original-bucket"},
                    "object": {"key": key},
                },
            }
        ]
    }


def test_resize_jpeg_caps_width_and_preserves_aspect_ratio():
    thumbnail = app._resize_jpeg(_image_bytes(size=(800, 200)), "PNG")

    with Image.open(BytesIO(thumbnail)) as resized:
        assert resized.format == "JPEG"
        assert resized.size == (400, 100)


def test_resize_flattens_palette_transparency_onto_white():
    image = Image.new("P", (8, 8), color=0)
    image.putpalette([255, 0, 0, 0, 0, 255] + [0] * 762)
    image.info["transparency"] = 0
    source = BytesIO()
    image.save(source, format="PNG")

    thumbnail = app._resize_jpeg(source.getvalue(), "PNG")

    with Image.open(BytesIO(thumbnail)) as resized:
        red, green, blue = resized.getpixel((4, 4))
        assert red > 240 and green > 240 and blue > 240


def test_resize_rejects_extension_content_mismatch():
    with pytest.raises(ValueError, match="does not match"):
        app._resize_jpeg(_image_bytes(image_format="JPEG"), "PNG")


def test_s3_handler_writes_thumbnail_for_finalized_book(monkeypatch):
    image_bytes = _image_bytes()
    body = Mock()
    body.read.return_value = image_bytes
    s3 = Mock()
    s3.head_object.return_value = {"ContentLength": len(image_bytes)}
    s3.get_object.return_value = {"Body": body}
    monkeypatch.setattr(app.boto3, "client", Mock(return_value=s3))
    table = Mock()
    table.get_item.side_effect = [
        {"Item": {"id": IMAGE_ID, "status": "active"}},
        {"Item": {"id": IMAGE_ID, "status": "active"}},
    ]
    dynamodb = Mock()
    dynamodb.Table.return_value = table
    monkeypatch.setattr(app.boto3, "resource", Mock(return_value=dynamodb))
    monkeypatch.setenv("TABLE_NAME", "books-dev")
    monkeypatch.setenv("BUCKET_RESIZED", "resized-bucket")

    result = app.lambda_handler(
        _s3_event("original%2F{}.png".format(IMAGE_ID)),
        SimpleNamespace(aws_request_id="resize-request"),
    )

    assert result == {"processed": 1}
    s3.put_object.assert_called_once()
    args = s3.put_object.call_args.kwargs
    assert args["Bucket"] == "resized-bucket"
    assert args["Key"] == "resized/{}.jpg".format(IMAGE_ID)
    assert args["ContentType"] == "image/jpeg"
    body.close.assert_called_once_with()


def test_resize_retries_when_book_metadata_is_not_finalized(monkeypatch):
    image_bytes = _image_bytes()
    body = Mock()
    body.read.return_value = image_bytes
    s3 = Mock()
    s3.head_object.return_value = {"ContentLength": len(image_bytes)}
    s3.get_object.return_value = {"Body": body}
    monkeypatch.setattr(app.boto3, "client", Mock(return_value=s3))
    table = Mock()
    table.get_item.return_value = {}
    dynamodb = Mock()
    dynamodb.Table.return_value = table
    monkeypatch.setattr(app.boto3, "resource", Mock(return_value=dynamodb))
    monkeypatch.setenv("TABLE_NAME", "books-dev")
    monkeypatch.setenv("BUCKET_RESIZED", "resized-bucket")

    with pytest.raises(RuntimeError, match="not finalized"):
        app.lambda_handler(
            _s3_event("original/{}.png".format(IMAGE_ID)),
            SimpleNamespace(aws_request_id="resize-request"),
        )

    s3.put_object.assert_not_called()


def test_resize_discards_thumbnail_when_book_is_being_deleted(monkeypatch):
    image_bytes = _image_bytes()
    body = Mock()
    body.read.return_value = image_bytes
    s3 = Mock()
    s3.head_object.return_value = {"ContentLength": len(image_bytes)}
    s3.get_object.return_value = {"Body": body}
    monkeypatch.setattr(app.boto3, "client", Mock(return_value=s3))
    table = Mock()
    table.get_item.side_effect = [
        {"Item": {"id": IMAGE_ID, "status": "active"}},
        {"Item": {"id": IMAGE_ID, "status": "deleting"}},
    ]
    dynamodb = Mock()
    dynamodb.Table.return_value = table
    monkeypatch.setattr(app.boto3, "resource", Mock(return_value=dynamodb))
    monkeypatch.setenv("TABLE_NAME", "books-dev")
    monkeypatch.setenv("BUCKET_RESIZED", "resized-bucket")

    result = app.lambda_handler(
        _s3_event("original/{}.png".format(IMAGE_ID)),
        SimpleNamespace(aws_request_id="resize-request"),
    )

    assert result == {"processed": 1}
    s3.put_object.assert_called_once()
    s3.delete_object.assert_called_once_with(
        Bucket="resized-bucket",
        Key="resized/{}.jpg".format(IMAGE_ID),
    )


def test_resize_rejects_objects_above_limit(monkeypatch):
    s3 = Mock()
    s3.head_object.return_value = {"ContentLength": app.MAX_IMAGE_SIZE_BYTES + 1}
    monkeypatch.setattr(app.boto3, "client", Mock(return_value=s3))
    table = Mock()
    table.get_item.return_value = {"Item": {"id": IMAGE_ID, "status": "active"}}
    dynamodb = Mock()
    dynamodb.Table.return_value = table
    monkeypatch.setattr(app.boto3, "resource", Mock(return_value=dynamodb))
    monkeypatch.setenv("TABLE_NAME", "books-dev")
    monkeypatch.setenv("BUCKET_RESIZED", "resized-bucket")

    with pytest.raises(ValueError, match="size range"):
        app.lambda_handler(
            _s3_event("original/{}.png".format(IMAGE_ID)),
            SimpleNamespace(aws_request_id="resize-request"),
        )

    s3.get_object.assert_not_called()
