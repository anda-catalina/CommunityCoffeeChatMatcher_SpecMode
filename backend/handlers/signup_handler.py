"""Lambda handler for POST /signup — attendee registration.

Validates and sanitizes the incoming signup payload, checks for duplicate
email addresses within an event in the Signup_Table (composite key:
event_id + email), and stores the new attendee record.

Returns:
    201 on success, 400 on validation error, 409 on duplicate email,
    500 on unexpected errors.
"""

import json
import os
import re
import traceback
from datetime import datetime, timezone
from uuid import uuid4

import boto3
from aws_lambda_powertools import Logger
from botocore.exceptions import ClientError
from pydantic import ValidationError

from backend.validation import validate_signup


logger = Logger(service="signup_handler")

_CORS_HEADERS: dict[str, str] = {
    "Access-Control-Allow-Origin": "*",
    "Access-Control-Allow-Headers": "Content-Type",
    "Access-Control-Allow-Methods": "OPTIONS,POST",
}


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


def handler(event: dict, context: object) -> dict:
    """Handle POST /signup requests.

    Parses the JSON request body, validates input via ``validate_signup``,
    checks for a duplicate email within the event in DynamoDB (composite
    key: event_id + email), and stores the new attendee record.

    Args:
        event: API Gateway proxy event dict containing the request body.
        context: Lambda context object (unused but required by the runtime).

    Returns:
        dict: API Gateway proxy response with statusCode, headers, and body.
            - 201: Signup successful, includes ``attendee_id``.
            - 400: Validation error, malformed JSON body, or missing event_id.
            - 409: Email already registered for this event.
            - 500: Unexpected internal error.
    """
    try:
        # Parse request body
        try:
            body: dict = json.loads(event.get("body") or "{}")
        except (json.JSONDecodeError, TypeError):
            logger.warning("Malformed JSON body received")
            return _build_response(400, {"error": "Invalid request body"})

        # Extract and validate event_id
        event_id: object = body.get("event_id")
        if not event_id or not isinstance(event_id, str):
            logger.warning("Missing or invalid event_id in request body")
            return _build_response(400, {"error": "event_id is required and must be a string"})

        dynamodb = boto3.resource("dynamodb")

        # Fetch event-specific domain list from Event_Config_Table
        valid_domains: list[str] | None = None
        event_config_table_name: str = os.environ["EVENT_CONFIG_TABLE_NAME"]
        event_config_table = dynamodb.Table(event_config_table_name)
        try:
            config_response: dict = event_config_table.get_item(
                Key={"event_id": event_id},
            )
            config_item: dict | None = config_response.get("Item")
            if config_item and config_item.get("domains"):
                valid_domains = [d["name"] for d in config_item["domains"]]
        except ClientError as exc:
            logger.error(
                "DynamoDB GetItem on Event_Config_Table failed for event_id=%s: %s",
                event_id,
                exc.response["Error"]["Message"],
            )
            return _build_response(500, {"error": "Internal server error"})

        # Validate and sanitize input
        try:
            signup = validate_signup(body, valid_domains=valid_domains)
        except ValidationError as exc:
            errors = exc.errors()
            first_msg = errors[0]["msg"] if errors else "Validation failed"
            logger.warning("Signup validation failed: %s", first_msg)
            return _build_response(400, {"error": first_msg})

        table_name: str = os.environ["SIGNUP_TABLE_NAME"]
        table = dynamodb.Table(table_name)

        masked = _mask_email(signup.email)
        logger.info("Processing signup for event_id=%s email=%s", event_id, masked)

        # Check for duplicate email within this event
        try:
            get_response = table.get_item(
                Key={"event_id": event_id, "email": signup.email},
            )
        except ClientError as exc:
            logger.error(
                "DynamoDB GetItem failed for event_id=%s email=%s: %s",
                event_id,
                masked,
                exc.response["Error"]["Message"],
            )
            return _build_response(500, {"error": "Internal server error"})

        if "Item" in get_response:
            logger.info("Duplicate signup attempt for event_id=%s email=%s", event_id, masked)
            return _build_response(409, {"error": "Email already registered"})

        # Store new attendee record
        attendee_id: str = str(uuid4())
        created_at: str = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")

        item: dict = {
            "event_id": event_id,
            "email": signup.email,
            "attendee_id": attendee_id,
            "name": signup.name,
            "domains": signup.domains,
            "created_at": created_at,
        }

        try:
            table.put_item(Item=item)
        except ClientError as exc:
            logger.error(
                "DynamoDB PutItem failed for event_id=%s email=%s: %s",
                event_id,
                masked,
                exc.response["Error"]["Message"],
            )
            return _build_response(500, {"error": "Internal server error"})

        logger.info(
            "Signup successful: attendee_id=%s event_id=%s email=%s",
            attendee_id,
            event_id,
            masked,
        )
        return _build_response(
            201,
            {
                "message": "Signup successful",
                "attendee_id": attendee_id,
            },
        )

    except Exception:
        logger.error("Unhandled exception in signup_handler:\n%s", traceback.format_exc())
        return _build_response(500, {"error": "Internal server error"})
