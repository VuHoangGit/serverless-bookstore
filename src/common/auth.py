"""Authentication helpers for Cognito-protected API routes."""

from typing import Any


class AuthenticationError(Exception):
    """Raised when a protected event does not contain a Cognito subject."""


def cognito_sub(event: dict[str, Any]) -> str:
    """Return the Cognito subject from an API Gateway REST authorizer event."""
    request_context = event.get("requestContext") or {}
    authorizer = request_context.get("authorizer") or {}
    claims = authorizer.get("claims") or {}
    subject = claims.get("sub")
    if not isinstance(subject, str) or not subject:
        raise AuthenticationError
    return subject
