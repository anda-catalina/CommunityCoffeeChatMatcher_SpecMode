"""Lambda handler for GET /results — anonymized match results for an event.

Requires an ``event_id`` query parameter to scope the lookup.  Queries the
Match_Table for match pairs belonging to the event, looks up attendee records
from the Signup_Table to generate avatar data (initials, color, domains),
and returns anonymized results with no names or emails exposed.

Returns:
    200 with anonymized match results, 400 if event_id is missing, 500 on unexpected errors.
"""

import json
import os
import traceback
from typing import Any

import boto3
from aws_lambda_powertools import Logger
from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError

from backend.avatar import get_initials, name_to_color


logger = Logger(service="get_results_handler")

_CORS_HEADERS: dict[str, str] = {
    "Access-Control-Allow-Origin": "*",
    "Access-Control-Allow-Headers": "Content-Type",
    "Access-Control-Allow-Methods": "OPTIONS,GET",
}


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


def _build_attendee_lookup(items: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Build a lookup dict keyed by attendee_id from Signup_Table items.

    Args:
        items: List of DynamoDB item dicts from the Signup_Table scan.

    Returns:
        dict: Mapping of attendee_id to the full item dict.
    """
    lookup: dict[str, dict[str, Any]] = {}
    for item in items:
        aid = item.get("attendee_id")
        if aid:
            lookup[aid] = item
    return lookup


def _build_avatar(attendee_id: str, attendee_record: dict[str, Any] | None) -> dict[str, Any]:
    """Build anonymized avatar data for a single attendee.

    Args:
        attendee_id: The attendee's UUID.
        attendee_record: The full attendee record from Signup_Table,
            or None if not found.

    Returns:
        dict: Avatar data with attendee_id, initials, color, and domains.
    """
    if attendee_record is None:
        return {
            "attendee_id": attendee_id,
            "initials": "?",
            "color": "#888888",
            "domains": [],
        }

    name: str = attendee_record.get("name", "")
    domains: list[str] = attendee_record.get("domains", [])

    try:
        initials = get_initials(name)
    except (ValueError, IndexError):
        initials = "?"

    try:
        color = name_to_color(name)
    except (ValueError, IndexError):
        color = "#888888"

    return {
        "attendee_id": attendee_id,
        "initials": initials,
        "color": color,
        "domains": domains,
    }


def handler(event: dict, context: object) -> dict:
    """Handle GET /results requests.

    Extracts ``event_id`` from query string parameters and queries the
    Match_Table for match pairs belonging to that event.  Builds a lookup
    map from the Signup_Table, generates avatar data for each attendee,
    and returns anonymized results (no names or emails).

    Args:
        event: API Gateway proxy event dict.
        context: Lambda context object (unused but required by the runtime).

    Returns:
        dict: API Gateway proxy response with statusCode, headers, and body.
            - 200: Anonymized match results with avatar data.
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
        dynamodb = boto3.resource("dynamodb")
        signup_table = dynamodb.Table(signup_table_name)
        match_table = dynamodb.Table(match_table_name)

        # Step 1: Query Match_Table for match pairs by event_id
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

        # Step 2: Query Signup_Table by event_id and build attendee lookup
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

        # Step 3: Build anonymized response
        response_matches: list[dict[str, Any]] = []
        for match_item in match_items:
            a1_id: str = match_item.get("attendee_1_id", "")
            a2_id: str = match_item.get("attendee_2_id", "")

            response_matches.append({
                "match_id": match_item.get("match_id", ""),
                "attendee_1": _build_avatar(a1_id, attendee_lookup.get(a1_id)),
                "attendee_2": _build_avatar(a2_id, attendee_lookup.get(a2_id)),
                "shared_domains": match_item.get("shared_domains", []),
            })

        logger.info("Returning %d anonymized match results", len(response_matches))
        return _build_response(200, {"matches": response_matches})

    except Exception:
        logger.error(
            "Unhandled exception in get_results_handler:\n%s",
            traceback.format_exc(),
        )
        return _build_response(500, {"error": "Internal server error"})
