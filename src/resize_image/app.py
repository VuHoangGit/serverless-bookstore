"""Resize uploaded book covers into private JPEG thumbnails."""

import json
import logging
import os
import re
import time
import warnings
from io import BytesIO
from typing import Any
from urllib.parse import unquote_plus
from uuid import UUID

import boto3
from PIL import Image, ImageOps

from common.logging import configure_json_logging


MAX_IMAGE_SIZE_BYTES = 5 * 1024 * 1024
MAX_IMAGE_PIXELS = 40_000_000
MAX_WIDTH = 400
BOOK_LOOKUP_ATTEMPTS = 6
BOOK_LOOKUP_DELAY_SECONDS = 0.2
IMAGE_KEY_PATTERN = re.compile(r"^original/([0-9a-f-]{36})\.(jpg|png)$")

logger = configure_json_logging()


def _request_id(context: Any) -> str:
    """Return the Lambda invocation ID."""
    return str(getattr(context, "aws_request_id", "unknown"))


def _get_book(table: Any, image_id: str) -> dict[str, Any]:
    """Wait briefly for the upload-finalization request to persist book metadata."""
    for attempt in range(BOOK_LOOKUP_ATTEMPTS):
        item = table.get_item(
            Key={"id": image_id},
            ConsistentRead=True,
        ).get("Item")
        if item is not None:
            return item
        if attempt + 1 < BOOK_LOOKUP_ATTEMPTS:
            time.sleep(BOOK_LOOKUP_DELAY_SECONDS)
    raise RuntimeError("Book metadata is not finalized yet")


def _resize_jpeg(image_bytes: bytes, expected_format: str) -> bytes:
    """Decode a supported image and encode a width-capped JPEG thumbnail."""
    with warnings.catch_warnings():
        warnings.simplefilter("error", Image.DecompressionBombWarning)
        with Image.open(BytesIO(image_bytes)) as source:
            if source.format != expected_format:
                raise ValueError("Image content does not match its file extension")
            if source.width * source.height > MAX_IMAGE_PIXELS:
                raise ValueError("Image dimensions exceed the supported limit")
            source.load()
            image = ImageOps.exif_transpose(source)

            if image.width > MAX_WIDTH:
                height = max(1, round(image.height * MAX_WIDTH / image.width))
                image = image.resize(
                    (MAX_WIDTH, height),
                    Image.Resampling.LANCZOS,
                )

            if "A" in image.getbands() or "transparency" in image.info:
                rgba = image.convert("RGBA")
                background = Image.new("RGB", rgba.size, "white")
                background.paste(rgba, mask=rgba.getchannel("A"))
                image = background
            else:
                image = image.convert("RGB")

            output = BytesIO()
            image.save(output, format="JPEG", quality=85, optimize=True)
            return output.getvalue()


def _process_record(
    record: dict[str, Any],
    s3: Any,
    table: Any,
    request_id: str,
) -> float:
    """Download, validate, resize, and store one S3 object."""
    started_at = time.perf_counter()
    bucket = record["s3"]["bucket"]["name"]
    key = unquote_plus(record["s3"]["object"]["key"])
    match = IMAGE_KEY_PATTERN.fullmatch(key)
    if match is None:
        raise ValueError("Unexpected source image key")

    image_id, extension = match.groups()
    if str(UUID(image_id)) != image_id:
        raise ValueError("Source image key does not contain a canonical UUID")

    item = _get_book(table, image_id)
    if item.get("status") == "deleting":
        logger.info(
            "Skipped image for book being deleted",
            extra={"requestId": request_id, "route": "S3 ObjectCreated"},
        )
        return 0

    metadata = s3.head_object(Bucket=bucket, Key=key)
    content_length = metadata.get("ContentLength", 0)
    if not 1 <= content_length <= MAX_IMAGE_SIZE_BYTES:
        raise ValueError("Uploaded image is outside the supported size range")

    response = s3.get_object(Bucket=bucket, Key=key)
    body = response["Body"]
    try:
        image_bytes = body.read(MAX_IMAGE_SIZE_BYTES + 1)
    finally:
        body.close()
    if len(image_bytes) != content_length:
        raise ValueError("Uploaded image could not be read completely")

    expected_format = "JPEG" if extension == "jpg" else "PNG"
    thumbnail = _resize_jpeg(image_bytes, expected_format)
    resized_key = "resized/{}.jpg".format(image_id)
    s3.put_object(
        Bucket=os.environ["BUCKET_RESIZED"],
        Key=resized_key,
        Body=thumbnail,
        ContentType="image/jpeg",
    )
    latest = table.get_item(Key={"id": image_id}, ConsistentRead=True).get("Item")
    if latest is None or latest.get("status") == "deleting":
        s3.delete_object(
            Bucket=os.environ["BUCKET_RESIZED"],
            Key=resized_key,
        )
        logger.info(
            "Discarded thumbnail for deleted book",
            extra={"requestId": request_id, "route": "S3 ObjectCreated"},
        )
        return 0

    duration_ms = round((time.perf_counter() - started_at) * 1000, 2)
    logger.info(
        "Resized book cover",
        extra={
            "requestId": request_id,
            "route": "S3 ObjectCreated",
            "durationMs": duration_ms,
        },
    )
    return duration_ms


def lambda_handler(event: dict[str, Any], context: Any) -> dict[str, int]:
    """Process S3 object-created records; failures propagate for retry/DLQ."""
    request_id = _request_id(context)
    records = event.get("Records")
    if not isinstance(records, list) or not records:
        raise ValueError("S3 event must contain at least one record")

    s3 = boto3.client("s3")
    table = boto3.resource("dynamodb").Table(os.environ["TABLE_NAME"])
    processed = 0
    for record in records:
        try:
            _process_record(record, s3, table, request_id)
            processed += 1
        except Exception as error:
            logger.exception(
                "Unable to resize uploaded image",
                extra={
                    "requestId": request_id,
                    "route": "S3 ObjectCreated",
                    "errorType": type(error).__name__,
                },
            )
            raise

    return {"processed": processed}
