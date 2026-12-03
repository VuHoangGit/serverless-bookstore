"""Create a book and issue short-lived S3 upload forms."""

import base64
import json
import os
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from typing import Any
from uuid import UUID, uuid4

import boto3
from botocore.exceptions import BotoCoreError, ClientError

from common.auth import AuthenticationError, cognito_sub
from common.logging import configure_json_logging
from common.response import build_error, build_response


MAX_IMAGE_SIZE_BYTES = 5 * 1024 * 1024
PRESIGNED_POST_EXPIRATION_SECONDS = 900
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
IMAGE_TYPES = {
    "image/jpeg": "jpg",
    "image/png": "png",
}

logger = configure_json_logging()


class RequestValidationError(ValueError):
    """Raised when a client request does not match the books API contract."""


def _request_id(event: dict[str, Any], context: Any) -> str:
    """Get the API Gateway or Lambda request ID for error reporting."""
    context_id = getattr(context, "aws_request_id", None)
    if context_id:
        return str(context_id)
    return str(event.get("requestContext", {}).get("requestId", "unknown"))


def _parse_json_body(event: dict[str, Any]) -> dict[str, Any]:
    """Decode and parse a JSON API Gateway request body."""
    body = event.get("body")
    if not isinstance(body, str) or not body:
        raise RequestValidationError("A JSON request body is required")
    if event.get("isBase64Encoded"):
        try:
            body = base64.b64decode(body, validate=True).decode("utf-8")
        except (ValueError, UnicodeDecodeError) as error:
            raise RequestValidationError("Request body must be valid base64-encoded JSON") from error
    try:
        payload = json.loads(body)
    except json.JSONDecodeError as error:
        raise RequestValidationError("Request body must contain valid JSON") from error
    if not isinstance(payload, dict):
        raise RequestValidationError("Request body must be a JSON object")
    return payload


def _required_text(payload: dict[str, Any], field: str, max_length: int) -> str:
    """Return a trimmed required text field within its character limit."""
    value = payload.get(field)
    if not isinstance(value, str) or not value.strip():
        raise RequestValidationError("{} is required".format(field))
    value = value.strip()
    if len(value) > max_length:
        raise RequestValidationError("{} must be at most {} characters".format(field, max_length))
    return value


def _book_fields(payload: dict[str, Any]) -> dict[str, Any]:
    """Validate metadata fields shared by upload initialization and finalization."""
    title = _required_text(payload, "title", 200)
    author = _required_text(payload, "author", 100)
    description = payload.get("description", "")
    if not isinstance(description, str):
        raise RequestValidationError("description must be text")
    description = description.strip()
    if len(description) > 1000:
        raise RequestValidationError("description must be at most 1000 characters")

    raw_price = payload.get("price")
    if isinstance(raw_price, bool) or raw_price is None:
        raise RequestValidationError("price must be a number greater than or equal to 0")
    try:
        price = Decimal(str(raw_price))
    except (InvalidOperation, ValueError):
        raise RequestValidationError("price must be a number greater than or equal to 0")
    if not price.is_finite() or price < 0:
        raise RequestValidationError("price must be a number greater than or equal to 0")

    return {
        "title": title,
        "author": author,
        "price": price,
        "description": description,
    }


def _image_type(payload: dict[str, Any]) -> tuple[str, str]:
    """Return the validated MIME type and image extension."""
    content_type = payload.get("contentType")
    if not isinstance(content_type, str):
        raise RequestValidationError("contentType must be image/jpeg or image/png")
    content_type = content_type.split(";", 1)[0].strip().lower()
    extension = IMAGE_TYPES.get(content_type)
    if extension is None:
        raise RequestValidationError("Only JPG and PNG images are supported")
    return content_type, extension


def _create_upload_form(payload: dict[str, Any]) -> dict[str, Any]:
    """Create a presigned S3 POST restricted to one image key and size."""
    content_type, extension = _image_type(payload)
    image_id = str(uuid4())
    image_key = "original/{}.{}".format(image_id, extension)
    s3 = boto3.client("s3")
    upload = s3.generate_presigned_post(
        Bucket=os.environ["BUCKET_ORIGINAL"],
        Key=image_key,
        Fields={"Content-Type": content_type},
        Conditions=[
            {"Content-Type": content_type},
            ["content-length-range", 1, MAX_IMAGE_SIZE_BYTES],
        ],
        ExpiresIn=PRESIGNED_POST_EXPIRATION_SECONDS,
    )
    return {
        "id": image_id,
        "imageKey": image_key,
        "uploadUrl": upload["url"],
        "fields": upload["fields"],
        "expiresIn": PRESIGNED_POST_EXPIRATION_SECONDS,
    }


def _create_book(payload: dict[str, Any], owner_sub: str) -> dict[str, Any]:
    """Verify the uploaded image, then persist its book metadata."""
    fields = _book_fields(payload)
    try:
        image_id = str(UUID(str(payload.get("id", ""))))
    except (ValueError, AttributeError) as error:
        raise RequestValidationError("id must be a valid upload ID") from error

    content_type, extension = _image_type(payload)
    image_key = "original/{}.{}".format(image_id, extension)
    s3 = boto3.client("s3")
    try:
        image = s3.head_object(Bucket=os.environ["BUCKET_ORIGINAL"], Key=image_key)
    except ClientError as error:
        error_code = error.response.get("Error", {}).get("Code", "")
        if error_code in {"404", "NoSuchKey", "NotFound"}:
            raise RequestValidationError("Upload the matching image before creating the book") from error
        raise

    if image.get("ContentType") != content_type:
        raise RequestValidationError("Uploaded image type does not match contentType")
    if not 1 <= image.get("ContentLength", 0) <= MAX_IMAGE_SIZE_BYTES:
        raise RequestValidationError("Uploaded image must be no larger than 5 MB")

    response = s3.get_object(
        Bucket=os.environ["BUCKET_ORIGINAL"],
        Key=image_key,
        Range="bytes=0-7",
    )
    body = response["Body"]
    try:
        signature = body.read(8)
    finally:
        body.close()
    valid_signature = (
        signature.startswith(b"\xff\xd8\xff")
        if content_type == "image/jpeg"
        else signature == PNG_SIGNATURE
    )
    if not valid_signature:
        raise RequestValidationError("Uploaded file content does not match its image type")

    item = {
        "id": image_id,
        **fields,
        "imageKey": image_key,
        "resizedKey": "resized/{}.jpg".format(image_id),
        "ownerSub": owner_sub,
        "status": "active",
        "createdAt": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
    }
    table = boto3.resource("dynamodb").Table(os.environ["TABLE_NAME"])
    table.put_item(Item=item)
    return {"id": image_id}


def lambda_handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    """Handle upload-form creation and book finalization routes."""
    request_id = _request_id(event, context)
    route = event.get("resource") or event.get("path", "")

    if route not in {"/books/upload-url", "/books"}:
        return build_error(404, "Not found", request_id)

    try:
        owner_sub = cognito_sub(event)
        payload = _parse_json_body(event)
        if route == "/books/upload-url":
            response_body = _create_upload_form(payload)
            return build_response(200, response_body)
        if route == "/books":
            response_body = _create_book(payload, owner_sub)
            return build_response(201, response_body)
        return build_error(404, "Not found", request_id)
    except AuthenticationError:
        return build_error(401, "Authentication required", request_id)
    except RequestValidationError as error:
        return build_error(400, str(error), request_id)
    except (BotoCoreError, ClientError, KeyError) as error:
        logger.exception(
            "Unable to create book or upload form",
            extra={
                "requestId": request_id,
                "route": route,
                "errorType": type(error).__name__,
            },
        )
        return build_error(500, "Internal server error", request_id)
    except Exception as error:
        logger.exception(
            "Unexpected error while creating book",
            extra={
                "requestId": request_id,
                "route": route,
                "errorType": type(error).__name__,
            },
        )
        return build_error(500, "Internal server error", request_id)
