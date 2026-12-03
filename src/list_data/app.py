"""List books from the DynamoDB catalogue."""

import json
import logging
import os
from typing import Any

import boto3
from botocore.exceptions import BotoCoreError, ClientError

from common.response import build_error, build_response


logger = logging.getLogger()
logger.setLevel(logging.INFO)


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
        ]
        return build_response(200, books)
    except (BotoCoreError, ClientError, KeyError) as error:
        logger.exception(
            json.dumps(
                {
                    "level": "ERROR",
                    "message": "Unable to list books",
                    "requestId": request_id,
                    "route": "GET /books",
                    "errorType": type(error).__name__,
                }
            )
        )
        return build_error(500, "Internal server error", request_id)
    except Exception as error:
        logger.exception(
            json.dumps(
                {
                    "level": "ERROR",
                    "message": "Unexpected error while listing books",
                    "requestId": request_id,
                    "route": "GET /books",
                    "errorType": type(error).__name__,
                }
            )
        )
        return build_error(500, "Internal server error", request_id)
