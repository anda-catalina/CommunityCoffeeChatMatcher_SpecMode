"""Lambda handler for GET /signups — list registered attendees for an event.

Requires an ``event_id`` query parameter to scope the lookup.  Queries the
Signup_Table using the composite key (event_id PK, email SK) and returns
attendee records with attendee_id, name, and domains.  Email addresses are
excluded from the response to protect attendee privacy on the admin display.

Returns:
    200 with attendee list, 400 if event_id is missing, 500 on unexpected errors.
"""

import json
import os
import re
import traceback

import boto3
from aws_lambda_powertools import Logger
from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError


logger = Logger(service="get_signups_handler")

_CORS_HEADERS: dict[str, str] = {
    "Access-Control-Allow-Origin": "*",
    "Access-Control-Allow-Headers": "Content-Type",
    "Access-Control-Allow-Methods": "OPTIONS,GET",
}


def _mask_email(email: str) -> str:
    """Mask an email address for safe logging.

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
    """Handle GET /signups requests.

    Extracts ``event_id`` from query string parameters and queries the
    Signup_Table for attendees belonging to that event.  Returns
    attendee_id, name, and domains.  Email is deliberately excluded
    to protect privacy on the admin page.

    Args:
        event: API Gateway proxy event dict.
        context: Lambda context object (unused but required by the runtime).

    Returns:
        dict: API Gateway proxy response with statusCode, headers, and body.
            - 200: List of attendees (attendee_id, name, domains).
            - 400: Missing or empty event_id query parameter.
            - 500: Unexpected internal error.
    """
    try:
        # Extract event_id from query parameters
        params = event.get("queryStringParameters") or {}
        event_id: str | None = params.get("event_id")

        if not event_id or not isinstance(event_id, str) or not event_id.strip():
            logger.warning("Missing or empty event_id query parameter")
            return _build_response(400, {"error": "event_id query parameter is required"})

        table_name: str = os.environ["SIGNUP_TABLE_NAME"]
        dynamodb = boto3.resource("dynamodb")
        table = dynamodb.Table(table_name)

        logger.info("Querying signup table for event_id=%s", event_id)

        try:
            response = table.query(
                KeyConditionExpression=Key("event_id").eq(event_id),
            )
            items = response.get("Items", [])
        except ClientError as exc:
            logger.error(
                "DynamoDB Query failed for event_id=%s: %s",
                event_id,
                exc.response["Error"]["Message"],
            )
            return _build_response(500, {"error": "Internal server error"})

        attendees: list[dict] = [
            {
                "attendee_id": item["attendee_id"],
                "name": item["name"],
                "domains": item["domains"],
            }
            for item in items
        ]

        logger.info("Returning %d attendees for event_id=%s", len(attendees), event_id)
        return _build_response(200, {"attendees": attendees})

    except Exception:
        logger.error(
            "Unhandled exception in get_signups_handler:\n%s",
            traceback.format_exc(),
        )
        return _build_response(500, {"error": "Internal server error"})
