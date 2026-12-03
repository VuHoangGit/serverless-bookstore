"""Structured JSON logging for Lambda handlers."""

import json
import logging
import sys
from typing import Any


class JsonFormatter(logging.Formatter):
    """Format each application log as one JSON object."""

    def format(self, record: logging.LogRecord) -> str:
        entry: dict[str, Any] = {
            "level": record.levelname,
            "message": record.getMessage(),
            "requestId": getattr(record, "requestId", "unknown"),
            "route": getattr(record, "route", "unknown"),
        }
        error_type = getattr(record, "errorType", None)
        if error_type:
            entry["errorType"] = error_type
        duration_ms = getattr(record, "durationMs", None)
        if duration_ms is not None:
            entry["durationMs"] = duration_ms
        return json.dumps(entry, separators=(",", ":"))


def configure_json_logging() -> logging.Logger:
    """Configure the Lambda root logger to emit structured JSON."""
    root_logger = logging.getLogger()
    root_logger.setLevel(logging.INFO)
    if not root_logger.handlers:
        root_logger.addHandler(logging.StreamHandler(sys.stdout))
    for handler in root_logger.handlers:
        handler.setFormatter(JsonFormatter())
    return root_logger
