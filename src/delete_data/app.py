"""Delete a book and its private image objects."""

import os
from typing import Any
from uuid import UUID

import boto3
from boto3.dynamodb.conditions import Attr
from botocore.exceptions import BotoCoreError, ClientError

from common.auth import AuthenticationError, cognito_sub
from common.logging import configure_json_logging
from common.response import build_error, build_response


logger = configure_json_logging()


class RequestValidationError(ValueError):
    """Raised when a delete request has an invalid book ID."""


class BookNotFoundError(Exception):
    """Raised when the requested book does not exist."""


class BookOwnershipError(Exception):
    """Raised when the caller does not own the requested book."""


def _request_id(event: dict[str, Any], context: Any) -> str:
    """Get the API Gateway or Lambda request ID."""
    context_id = getattr(context, "aws_request_id", None)
    if context_id:
        return str(context_id)
    return str(event.get("requestContext", {}).get("requestId", "unknown"))


def _delete_book(book_id: str, owner_sub: str) -> None:
    """Delete an owned record and its known image keys."""
    table = boto3.resource("dynamodb").Table(os.environ["TABLE_NAME"])
    item = table.get_item(Key={"id": book_id}, ConsistentRead=True).get("Item")
    if item is None:
        raise BookNotFoundError
    if item.get("ownerSub") != owner_sub:
        raise BookOwnershipError

    image_key = item.get("imageKey")
    expected_image_keys = {
        "original/{}.jpg".format(book_id),
        "original/{}.png".format(book_id),
    }
    if image_key and image_key not in expected_image_keys:
        raise ValueError("Book record contains an invalid original image key")
    expected_resized_key = "resized/{}.jpg".format(book_id)
    resized_key = item.get("resizedKey")
    if resized_key and resized_key != expected_resized_key:
        raise ValueError("Book record contains an invalid resized image key")
    if image_key and not resized_key:
        resized_key = expected_resized_key

    conditional_error = table.meta.client.exceptions.ConditionalCheckFailedException
    try:
        table.update_item(
            Key={"id": book_id},
            UpdateExpression="SET #status = :deleting",
            ExpressionAttributeNames={"#status": "status"},
            ExpressionAttributeValues={":deleting": "deleting"},
            ConditionExpression=Attr("ownerSub").eq(owner_sub),
        )
    except conditional_error as error:
        raise BookOwnershipError from error

    s3 = boto3.client("s3")
    if image_key:
        s3.delete_object(Bucket=os.environ["BUCKET_ORIGINAL"], Key=image_key)
    if resized_key:
        s3.delete_object(Bucket=os.environ["BUCKET_RESIZED"], Key=resized_key)

    try:
        table.delete_item(
            Key={"id": book_id},
            ConditionExpression=Attr("ownerSub").eq(owner_sub) & Attr("status").eq("deleting"),
        )
    except conditional_error as error:
        raise BookOwnershipError from error


def lambda_handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    """Handle DELETE /books/{id} and return standardized JSON responses."""
    request_id = _request_id(event, context)
    route = "DELETE /books/{id}"

    try:
        path_parameters = event.get("pathParameters") or {}
        raw_id = path_parameters.get("id", "")
        try:
            book_id = str(UUID(str(raw_id)))
        except (ValueError, AttributeError) as error:
            raise RequestValidationError("id must be a valid UUID") from error

        _delete_book(book_id, cognito_sub(event))
        return build_response(200, {"id": book_id, "deleted": True})
    except AuthenticationError:
        return build_error(401, "Authentication required", request_id)
    except RequestValidationError as error:
        return build_error(400, str(error), request_id)
    except BookNotFoundError:
        return build_error(404, "Book not found", request_id)
    except BookOwnershipError:
        return build_error(403, "You cannot delete this book", request_id)
    except (BotoCoreError, ClientError, ValueError) as error:
        logger.exception(
            "Unable to delete book",
            extra={
                "requestId": request_id,
                "route": route,
                "errorType": type(error).__name__,
            },
        )
        return build_error(500, "Internal server error", request_id)
    except Exception as error:
        logger.exception(
            "Unexpected error while deleting book",
            extra={
                "requestId": request_id,
                "route": route,
                "errorType": type(error).__name__,
            },
        )
        return build_error(500, "Internal server error", request_id)
