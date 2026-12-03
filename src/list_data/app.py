"""List books from the DynamoDB catalogue."""

import os
from typing import Any

import boto3
from botocore.exceptions import BotoCoreError, ClientError

from common.logging import configure_json_logging
from common.response import build_error, build_response


logger = configure_json_logging()


def _request_id(event: dict[str, Any], context: Any) -> str:
    """Get the API Gateway or Lambda request ID for error reporting."""
    context_id = getattr(context, "aws_request_id", None)
    if context_id:
        return str(context_id)
    return str(event.get("requestContext", {}).get("requestId", "unknown"))


def lambda_handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    """Return all books, following DynamoDB scan pagination."""
    request_id = _request_id(event, context)

    try:
        table = boto3.resource("dynamodb").Table(os.environ["TABLE_NAME"])
        paginator = table.meta.client.get_paginator("scan")
        books = [
            item
            for page in paginator.paginate(TableName=table.name)
            for item in page.get("Items", [])
            if item.get("status") != "deleting"
        ]
        s3: Any | None = None
        for book in books:
            image_key = book.get("imageKey")
            if image_key:
                if s3 is None:
                    s3 = boto3.client("s3")
                original_url = s3.generate_presigned_url(
                    "get_object",
                    Params={"Bucket": os.environ["BUCKET_ORIGINAL"], "Key": image_key},
                    ExpiresIn=900,
                )
                resized_key = book.get("resizedKey")
                if resized_key:
                    book["imageUrl"] = s3.generate_presigned_url(
                        "get_object",
                        Params={"Bucket": os.environ["BUCKET_RESIZED"], "Key": resized_key},
                        ExpiresIn=900,
                    )
                    book["originalImageUrl"] = original_url
                else:
                    book["imageUrl"] = original_url
        return build_response(200, books)
    except (BotoCoreError, ClientError, KeyError) as error:
        logger.exception(
            "Unable to list books",
            extra={
                "requestId": request_id,
                "route": "GET /books",
                "errorType": type(error).__name__,
            },
        )
        return build_error(500, "Internal server error", request_id)
    except Exception as error:
        logger.exception(
            "Unexpected error while listing books",
            extra={
                "requestId": request_id,
                "route": "GET /books",
                "errorType": type(error).__name__,
            },
        )
        return build_error(500, "Internal server error", request_id)
