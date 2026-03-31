"""Lambda handler for POST/GET /events — multi-tenancy event management.

Handles both POST and GET methods via dispatch:
- POST: creates a new event with a generated UUID event_id, stores it in
  Event_Config_Table with status="active" and a created_at timestamp.
- GET: scans Event_Config_Table and returns all events with event_id,
  event_name, status, and created_at.

Returns:
    200 on success, 400 on invalid input, 405 on unsupported method,
    500 on unexpected errors.

Requirements: 7.1, 7.12, 7.13
"""

import json
import os
import re
import traceback
import uuid
from datetime import datetime, timezone
from typing import Any

import boto3
from aws_lambda_powertools import Logger
from botocore.exceptions import ClientError
from pydantic import ValidationError

from backend.models import DomainList, InterestDomain


logger = Logger(service="events_handler")

_CORS_HEADERS: dict[str, str] = {
    "Access-Control-Allow-Origin": "*",
    "Access-Control-Allow-Headers": "Content-Type",
    "Access-Control-Allow-Methods": "OPTIONS,GET,POST,DELETE",
}

_MAX_EVENT_NAME_LENGTH: int = 200


def _mask_email(email: str) -> str:
    """Mask an email address for safe logging.

    Replaces all but the first character of the local part with asterisks,
    e.g. ``alice@example.com`` → ``a****@example.com``.

    Args:
        email: The raw email address to mask.

    Returns:
        str: The masked email address.
    """
    match = re.match(r"^([^@])([^@]*)(@.+)$", email)
    if not match:
        return "***@***"
    return f"{match.group(1)}{'*' * len(match.group(2))}{match.group(3)}"


def _build_response(status_code: int, body: dict) -> dict:
    """Build an API Gateway-compatible HTTP response dict.

    Args:
        status_code: HTTP status code for the response.
        body: Response payload to JSON-serialize.

    Returns:
        dict: API Gateway proxy response with CORS headers.
    """
    return {
        "statusCode": status_code,
        "headers": _CORS_HEADERS,
        "body": json.dumps(body),
    }


def _get_http_method(event: dict) -> str:
    """Extract the HTTP method from an API Gateway proxy event.

    Checks both top-level ``httpMethod`` and the nested
    ``requestContext.httpMethod`` for compatibility with different
    API Gateway event formats.

    Args:
        event: API Gateway proxy event dict.

    Returns:
        str: The HTTP method in uppercase, or empty string if not found.
    """
    method = event.get("httpMethod") or event.get(
        "requestContext", {},
    ).get("httpMethod", "")
    return method.upper() if method else ""


def _handle_post(event_config_table: Any, raw_body: str | None) -> dict:
    """Handle POST /events — create a new event.

    Parses the JSON body, validates the event_name field (non-empty,
    ≤200 characters after trimming), generates a UUID event_id, and
    stores the event in Event_Config_Table with status="active" and
    a created_at ISO timestamp.

    Args:
        event_config_table: DynamoDB Table resource for Event_Config_Table.
        raw_body: The raw request body string from the API Gateway event.

    Returns:
        dict: API Gateway proxy response with 200 on success or 400 on
            validation failure.
    """
    # Parse request body
    try:
        body: dict = json.loads(raw_body or "{}")
    except (json.JSONDecodeError, TypeError):
        logger.warning("Malformed JSON body received")
        return _build_response(400, {"error": "Invalid request body"})

    # Validate event_name
    event_name = body.get("event_name")
    if not isinstance(event_name, str):
        logger.warning("event_name is not a string or is missing")
        return _build_response(
            400,
            {
                "error": "Event name must be a non-empty string "
                "of at most 200 characters",
            },
        )

    event_name = event_name.strip()
    if not event_name or len(event_name) > _MAX_EVENT_NAME_LENGTH:
        logger.warning(
            "event_name validation failed: length=%d after trim",
            len(event_name),
        )
        return _build_response(
            400,
            {
                "error": "Event name must be a non-empty string "
                "of at most 200 characters",
            },
        )

    # Validate optional domains field
    domains_data = body.get("domains")
    validated_domains: list[dict[str, str]] | None = None
    if domains_data is not None:
        try:
            domain_list = DomainList(
                domains=[InterestDomain(**d) for d in domains_data],
            )
            validated_domains = [
                {"name": d.name, "emoji": d.emoji}
                for d in domain_list.domains
            ]
        except (ValidationError, TypeError) as exc:
            logger.warning("Invalid domains in POST /events: %s", exc)
            return _build_response(400, {"error": str(exc)})

    # Generate event_id and timestamp
    event_id: str = str(uuid.uuid4())
    created_at: str = datetime.now(timezone.utc).isoformat()

    # Build DynamoDB item
    item: dict[str, Any] = {
        "event_id": event_id,
        "event_name": event_name,
        "status": "active",
        "created_at": created_at,
    }
    if validated_domains is not None:
        item["domains"] = validated_domains

    # Store in DynamoDB
    try:
        event_config_table.put_item(Item=item)
    except ClientError as exc:
        logger.error(
            "DynamoDB PutItem failed on Event_Config_Table: %s",
            exc.response["Error"]["Message"],
        )
        return _build_response(500, {"error": "Internal server error"})

    logger.info("Created event %s", event_id)
    return _build_response(200, {
        "event_id": event_id,
        "event_name": event_name,
        "status": "active",
        "created_at": created_at,
    })


def _handle_get(event_config_table: Any) -> dict:
    """Handle GET /events — list all events.

    Scans Event_Config_Table and returns all events with their
    event_id, event_name, status, and created_at fields.

    Args:
        event_config_table: DynamoDB Table resource for Event_Config_Table.

    Returns:
        dict: API Gateway proxy response with the list of events.
    """
    try:
        response = event_config_table.scan()
        items = response.get("Items", [])
    except ClientError as exc:
        logger.error(
            "DynamoDB Scan failed on Event_Config_Table: %s",
            exc.response["Error"]["Message"],
        )
        return _build_response(500, {"error": "Internal server error"})

    events: list[dict[str, str]] = [
        {
            "event_id": item.get("event_id", ""),
            "event_name": item.get("event_name", ""),
            "status": item.get("status", ""),
            "created_at": item.get("created_at", ""),
        }
        for item in items
    ]

    logger.info("Returning %d events", len(events))
    return _build_response(200, {"events": events})


def _handle_delete(event_config_table: Any, event: dict) -> dict:
    """Handle DELETE /events?event_id=X — delete an event.

    Removes the event record from Event_Config_Table.

    Args:
        event_config_table: DynamoDB Table resource for Event_Config_Table.
        event: API Gateway proxy event dict.

    Returns:
        dict: API Gateway proxy response with 200 on success or 400/500 on error.
    """
    params = event.get("queryStringParameters") or {}
    event_id = params.get("event_id", "").strip()

    if not event_id:
        return _build_response(400, {"error": "event_id query parameter is required"})

    try:
        event_config_table.delete_item(Key={"event_id": event_id})
    except ClientError as exc:
        logger.error(
            "DynamoDB DeleteItem failed on Event_Config_Table: %s",
            exc.response["Error"]["Message"],
        )
        return _build_response(500, {"error": "Internal server error"})

    logger.info("Deleted event %s", event_id)
    return _build_response(200, {"message": "Event deleted", "event_id": event_id})


def handler(event: dict, context: object) -> dict:
    """Handle POST and GET /events requests.

    Dispatches to the appropriate sub-handler based on the HTTP method.
    Returns 405 for unsupported methods.

    Args:
        event: API Gateway proxy event dict.
        context: Lambda context object (unused but required by the runtime).

    Returns:
        dict: API Gateway proxy response with statusCode, headers, and body.
    """
    try:
        event_config_table_name: str = os.environ["EVENT_CONFIG_TABLE_NAME"]

        dynamodb = boto3.resource("dynamodb")
        event_config_table = dynamodb.Table(event_config_table_name)

        method = _get_http_method(event)
        logger.info("Received %s /events request", method)

        if method == "POST":
            return _handle_post(event_config_table, event.get("body"))
        elif method == "GET":
            return _handle_get(event_config_table)
        elif method == "DELETE":
            return _handle_delete(event_config_table, event)
        else:
            logger.warning("Unsupported HTTP method: %s", method)
            return _build_response(405, {"error": "Method not allowed"})

    except Exception:
        logger.error(
            "Unhandled exception in events_handler:\n%s",
            traceback.format_exc(),
        )
        return _build_response(500, {"error": "Internal server error"})
