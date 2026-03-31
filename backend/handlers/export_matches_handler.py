"""Lambda handler for GET /export-matches — match results with attendee details.

Requires an ``event_id`` query parameter to scope the lookup.  Queries the
Match_Table and Signup_Table by event_id to build full match records with
attendee names and emails, and fetches the event name from Event_Config_Table
by event_id.  Returns JSON suitable for client-side CSV generation.

Returns:
    200 with event_name and matches array, 400 if event_id missing,
    500 on unexpected errors.
"""

import json
import os
import re
import traceback
from typing import Any

import boto3
from aws_lambda_powertools import Logger
from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError


logger = Logger(service="export_matches_handler")

_CORS_HEADERS: dict[str, str] = {
    "Access-Control-Allow-Origin": "*",
    "Access-Control-Allow-Headers": "Content-Type",
    "Access-Control-Allow-Methods": "OPTIONS,GET",
}

_DEFAULT_EVENT_NAME: str = "Anda's Coffee Chat Matcher"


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


def _get_event_name(event_config_table: Any, event_id: str) -> str:
    """Fetch the event name from Event_Config_Table by event_id.

    Args:
        event_config_table: DynamoDB Table resource for Event_Config_Table.
        event_id: The event UUID to look up.

    Returns:
        str: The configured event name, or the default if not found.
    """
    try:
        response = event_config_table.get_item(
            Key={"event_id": event_id},
        )
        item = response.get("Item")
        if item and item.get("event_name"):
            return item["event_name"]
    except ClientError as exc:
        logger.warning(
            "Failed to read event config for event_id=%s, using default: %s",
            event_id,
            exc.response["Error"]["Message"],
        )
    return _DEFAULT_EVENT_NAME


def _build_attendee_lookup(items: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Build a lookup dict keyed by attendee_id from Signup_Table items.

    Args:
        items: List of DynamoDB item dicts from the Signup_Table query.

    Returns:
        dict: Mapping of attendee_id to the full item dict.
    """
    lookup: dict[str, dict[str, Any]] = {}
    for item in items:
        aid = item.get("attendee_id")
        if aid:
            lookup[aid] = item
    return lookup


def handler(event: dict, context: object) -> dict:
    """Handle GET /export-matches requests.

    Extracts ``event_id`` from query string parameters and queries
    Match_Table and Signup_Table for that event's data.  Fetches the
    event name from Event_Config_Table and returns full match data
    for CSV export.

    Args:
        event: API Gateway proxy event dict.
        context: Lambda context object (unused but required by the runtime).

    Returns:
        dict: API Gateway proxy response with statusCode, headers, and body.
            - 200: Event name and match results with attendee details.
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

        signup_table_name: str = os.environ["SIGNUP_TABLE_NAME"]
        match_table_name: str = os.environ["MATCH_TABLE_NAME"]
        event_config_table_name: str = os.environ["EVENT_CONFIG_TABLE_NAME"]

        dynamodb = boto3.resource("dynamodb")
        signup_table = dynamodb.Table(signup_table_name)
        match_table = dynamodb.Table(match_table_name)
        event_config_table = dynamodb.Table(event_config_table_name)

        # Step 1: Fetch event name by event_id
        event_name = _get_event_name(event_config_table, event_id)
        logger.info("Exporting matches for event_id=%s, event_name=%s", event_id, event_name)

        # Step 2: Query Match_Table by event_id
        logger.info("Querying match table for event_id=%s", event_id)
        try:
            match_response = match_table.query(
                KeyConditionExpression=Key("event_id").eq(event_id),
            )
            match_items = match_response.get("Items", [])
        except ClientError as exc:
            logger.error(
                "DynamoDB Query failed on Match_Table for event_id=%s: %s",
                event_id,
                exc.response["Error"]["Message"],
            )
            return _build_response(500, {"error": "Internal server error"})

        # Step 3: Query Signup_Table by event_id and build attendee lookup
        logger.info("Querying signup table for event_id=%s", event_id)
        try:
            signup_response = signup_table.query(
                KeyConditionExpression=Key("event_id").eq(event_id),
            )
            signup_items = signup_response.get("Items", [])
        except ClientError as exc:
            logger.error(
                "DynamoDB Query failed on Signup_Table for event_id=%s: %s",
                event_id,
                exc.response["Error"]["Message"],
            )
            return _build_response(500, {"error": "Internal server error"})

        attendee_lookup = _build_attendee_lookup(signup_items)

        # Step 4: Build export records
        matches: list[dict[str, Any]] = []
        for match_item in match_items:
            a1_id: str = match_item.get("attendee_1_id", "")
            a2_id: str = match_item.get("attendee_2_id", "")

            a1_record = attendee_lookup.get(a1_id)
            a2_record = attendee_lookup.get(a2_id)

            if a1_record is None:
                logger.warning(
                    "Attendee record missing for id=%s in match=%s",
                    a1_id,
                    match_item.get("match_id", ""),
                )
            if a2_record is None:
                logger.warning(
                    "Attendee record missing for id=%s in match=%s",
                    a2_id,
                    match_item.get("match_id", ""),
                )

            a1_name = a1_record.get("name", "Unknown") if a1_record else "Unknown"
            a1_email = a1_record.get("email", "") if a1_record else ""
            a2_name = a2_record.get("name", "Unknown") if a2_record else "Unknown"
            a2_email = a2_record.get("email", "") if a2_record else ""

            if a1_email:
                logger.debug("Export includes attendee email: %s", _mask_email(a1_email))
            if a2_email:
                logger.debug("Export includes attendee email: %s", _mask_email(a2_email))

            matches.append({
                "match_id": match_item.get("match_id", ""),
                "attendee_1_name": a1_name,
                "attendee_1_email": a1_email,
                "attendee_2_name": a2_name,
                "attendee_2_email": a2_email,
                "shared_domains": match_item.get("shared_domains", []),
            })

        logger.info("Returning %d match export records for event_id=%s", len(matches), event_id)
        return _build_response(200, {
            "event_name": event_name,
            "matches": matches,
        })

    except Exception:
        logger.error(
            "Unhandled exception in export_matches_handler:\n%s",
            traceback.format_exc(),
        )
        return _build_response(500, {"error": "Internal server error"})
