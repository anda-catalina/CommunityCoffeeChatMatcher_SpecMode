"""Lambda handler for GET /history — list past events from Match_History_Table.

Scans the Match_History_Table and groups records by (event_name, timestamp
prefix) to produce a summary of past events with match counts.

Returns:
    200 with events list, 500 on unexpected errors.
"""

import json
import os
import traceback
from collections import defaultdict
from typing import Any

import boto3
from aws_lambda_powertools import Logger
from botocore.exceptions import ClientError


logger = Logger(service="history_handler")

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


def handler(event: dict, context: object) -> dict:
    """Handle GET /history requests.

    Supports two modes:
    - No query params: returns summary list of all archived events.
    - With event_name + timestamp query params: returns full match
      records for a specific archived event.

    Args:
        event: API Gateway proxy event dict.
        context: Lambda context object (unused but required by the runtime).

    Returns:
        dict: API Gateway proxy response with statusCode, headers, and body.
            - 200: Event summaries or detailed match records.
            - 400: Missing required query parameters for detail mode.
            - 500: Unexpected internal error.
    """
    try:
        match_history_table_name: str = os.environ["MATCH_HISTORY_TABLE_NAME"]

        dynamodb = boto3.resource("dynamodb")
        match_history_table = dynamodb.Table(match_history_table_name)

        # Check for detail query params
        params = event.get("queryStringParameters") or {}
        event_name_param = params.get("event_name")
        timestamp_param = params.get("timestamp")

        if event_name_param and timestamp_param:
            return _handle_detail(match_history_table, event_name_param, timestamp_param)

        return _handle_list(match_history_table)

    except Exception:
        logger.error(
            "Unhandled exception in history_handler:\n%s",
            traceback.format_exc(),
        )
        return _build_response(500, {"error": "Internal server error"})


def _handle_list(match_history_table: Any) -> dict:
    """Return summary list of all archived events.

    Args:
        match_history_table: DynamoDB Table resource.

    Returns:
        dict: API Gateway response with events list.
    """
    logger.info("Scanning match history table for event summaries")
    try:
        response = match_history_table.scan()
        items: list[dict[str, Any]] = response.get("Items", [])
    except ClientError as exc:
        logger.error(
            "DynamoDB Scan failed on Match_History_Table: %s",
            exc.response["Error"]["Message"],
        )
        return _build_response(500, {"error": "Internal server error"})

    counts: dict[tuple[str, str], int] = defaultdict(int)
    for item in items:
        event_name: str = item.get("event_name", "")
        raw_timestamp: str = item.get("timestamp", "")
        timestamp_prefix = raw_timestamp.split("#")[0] if "#" in raw_timestamp else raw_timestamp
        counts[(event_name, timestamp_prefix)] += 1

    events: list[dict[str, Any]] = [
        {
            "event_name": key[0],
            "timestamp": key[1],
            "match_count": count,
        }
        for key, count in counts.items()
    ]

    logger.info("Returning %d event summaries", len(events))
    return _build_response(200, {"events": events})


def _handle_detail(
    match_history_table: Any,
    event_name: str,
    timestamp: str,
) -> dict:
    """Return full match records for a specific archived event.

    Queries by event_name (PK) with sort key beginning with the
    timestamp prefix to retrieve all match records for that event.

    Args:
        match_history_table: DynamoDB Table resource.
        event_name: The archived event name (partition key).
        timestamp: The archive timestamp prefix (sort key prefix).

    Returns:
        dict: API Gateway response with event_name and matches array.
    """
    from boto3.dynamodb.conditions import Key

    logger.info(
        "Fetching history detail for event=%s timestamp=%s",
        event_name,
        timestamp,
    )
    try:
        response = match_history_table.query(
            KeyConditionExpression=Key("event_name").eq(event_name)
            & Key("timestamp").begins_with(timestamp),
        )
        items: list[dict[str, Any]] = response.get("Items", [])
    except ClientError as exc:
        logger.error(
            "DynamoDB Query failed on Match_History_Table: %s",
            exc.response["Error"]["Message"],
        )
        return _build_response(500, {"error": "Internal server error"})

    matches: list[dict[str, Any]] = []
    for item in items:
        matches.append({
            "match_id": item.get("match_id", ""),
            "attendee_1_name": item.get("attendee_1_name", "Unknown"),
            "attendee_1_email": item.get("attendee_1_email", ""),
            "attendee_2_name": item.get("attendee_2_name", "Unknown"),
            "attendee_2_email": item.get("attendee_2_email", ""),
            "shared_domains": item.get("shared_domains", []),
        })

    logger.info("Returning %d match records for archived event", len(matches))
    return _build_response(200, {
        "event_name": event_name,
        "timestamp": timestamp,
        "matches": matches,
    })
