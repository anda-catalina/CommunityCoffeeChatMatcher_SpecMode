"""Lambda handler for POST /reset — archive matches and clear event data.

Requires an ``event_id`` in the request body to scope the reset to a
specific event.  Archives current match results (with full attendee
details) to the Match_History_Table, then batch-deletes all items from
the Signup_Table and Match_Table for that event.

Returns:
    200 on success with archived/deleted counts, 400 if event_id missing,
    500 on failure.
"""

import json
import os
import re
import traceback
from datetime import datetime, timezone
from typing import Any

import boto3
from aws_lambda_powertools import Logger
from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError


logger = Logger(service="reset_handler")

_CORS_HEADERS: dict[str, str] = {
    "Access-Control-Allow-Origin": "*",
    "Access-Control-Allow-Headers": "Content-Type",
    "Access-Control-Allow-Methods": "OPTIONS,POST",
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


def _archive_matches(
    history_table: Any,
    match_items: list[dict[str, Any]],
    attendee_lookup: dict[str, dict[str, Any]],
    event_name: str,
    timestamp: str,
) -> int:
    """Archive match records to Match_History_Table.

    Writes one history record per match with full attendee details.
    Sort key format: ``timestamp#match_id``.

    Args:
        history_table: DynamoDB Table resource for Match_History_Table.
        match_items: List of match item dicts from Match_Table query.
        attendee_lookup: Mapping of attendee_id to attendee item dict.
        event_name: Current event name for the archive partition key.
        timestamp: ISO 8601 timestamp for the archive.

    Returns:
        int: Number of records archived.

    Raises:
        ClientError: If the DynamoDB write operation fails.
    """
    archived = 0
    with history_table.batch_writer() as batch:
        for match_item in match_items:
            match_id: str = match_item.get("match_id", "")
            a1_id: str = match_item.get("attendee_1_id", "")
            a2_id: str = match_item.get("attendee_2_id", "")

            a1_record = attendee_lookup.get(a1_id)
            a2_record = attendee_lookup.get(a2_id)

            a1_name = a1_record.get("name", "Unknown") if a1_record else "Unknown"
            a1_email = a1_record.get("email", "") if a1_record else ""
            a2_name = a2_record.get("name", "Unknown") if a2_record else "Unknown"
            a2_email = a2_record.get("email", "") if a2_record else ""

            sort_key = f"{timestamp}#{match_id}"

            batch.put_item(
                Item={
                    "event_name": event_name,
                    "timestamp": sort_key,
                    "match_id": match_id,
                    "attendee_1_name": a1_name,
                    "attendee_1_email": a1_email,
                    "attendee_2_name": a2_name,
                    "attendee_2_email": a2_email,
                    "shared_domains": match_item.get("shared_domains", []),
                }
            )
            archived += 1

            if a1_email:
                logger.debug("Archived match with attendee: %s", _mask_email(a1_email))
            if a2_email:
                logger.debug("Archived match with attendee: %s", _mask_email(a2_email))

    return archived


def _query_all_items(table: Any, event_id: str) -> list[dict[str, Any]]:
    """Query all items for an event_id, handling DynamoDB pagination.

    Loops over pages using ``LastEvaluatedKey`` to ensure all items are
    returned even when the result set exceeds a single 1 MB page.

    Args:
        table: DynamoDB Table resource to query.
        event_id: The event UUID to query by (partition key).

    Returns:
        list[dict[str, Any]]: All items across all pages.

    Raises:
        ClientError: If the DynamoDB query operation fails.
    """
    items: list[dict[str, Any]] = []
    query_kwargs: dict[str, Any] = {
        "KeyConditionExpression": Key("event_id").eq(event_id),
    }
    while True:
        response = table.query(**query_kwargs)
        items.extend(response.get("Items", []))
        last_key = response.get("LastEvaluatedKey")
        if not last_key:
            break
        query_kwargs["ExclusiveStartKey"] = last_key
    return items


def _batch_delete_items(
    table: Any,
    items: list[dict[str, Any]],
    key_attrs: dict[str, str],
    event_id: str,
) -> int:
    """Batch-delete a list of items from a DynamoDB table using composite keys.

    Args:
        table: DynamoDB Table resource to delete from.
        items: List of DynamoDB item dicts to delete.
        key_attrs: Mapping of key attribute names to the item field names,
            e.g. ``{"event_id": "event_id", "email": "email"}``.
        event_id: The event_id value for the partition key.

    Returns:
        int: Number of items deleted.

    Raises:
        ClientError: If the DynamoDB delete operation fails.
    """
    deleted = 0
    with table.batch_writer() as batch:
        for item in items:
            key = {}
            for key_name, item_field in key_attrs.items():
                if key_name == "event_id":
                    key[key_name] = event_id
                else:
                    key[key_name] = item[item_field]
            batch.delete_item(Key=key)
            deleted += 1
    return deleted


def handler(event: dict, context: object) -> dict:
    """Handle POST /reset requests.

    Extracts ``event_id`` from the request body and scopes the reset to
    that event.  Archives current matches to Match_History_Table with
    full attendee details, then batch-deletes all items from Signup_Table
    and Match_Table for the specified event.  Returns counts of archived
    and deleted records.

    Args:
        event: API Gateway proxy event dict.
        context: Lambda context object (unused but required by the runtime).

    Returns:
        dict: API Gateway proxy response with statusCode, headers, and body.
            - 200: Reset successful with archived/deleted counts.
            - 400: Missing or invalid event_id.
            - 500: Archive or deletion failure.
    """
    try:
        # Parse request body
        try:
            body: dict = json.loads(event.get("body") or "{}")
        except (json.JSONDecodeError, TypeError):
            body = {}

        # Extract and validate event_id
        event_id: object = body.get("event_id")
        if not event_id or not isinstance(event_id, str):
            logger.warning("Missing or invalid event_id in request body")
            return _build_response(
                400, {"error": "event_id is required and must be a string"},
            )

        should_archive: bool = body.get("archive", True)

        signup_table_name: str = os.environ["SIGNUP_TABLE_NAME"]
        match_table_name: str = os.environ["MATCH_TABLE_NAME"]
        match_history_table_name: str = os.environ["MATCH_HISTORY_TABLE_NAME"]
        event_config_table_name: str = os.environ["EVENT_CONFIG_TABLE_NAME"]

        dynamodb = boto3.resource("dynamodb")
        signup_table = dynamodb.Table(signup_table_name)
        match_table = dynamodb.Table(match_table_name)
        match_history_table = dynamodb.Table(match_history_table_name)
        event_config_table = dynamodb.Table(event_config_table_name)

        # Step 1: Read event name by event_id
        event_name = _get_event_name(event_config_table, event_id)
        logger.info(
            "Starting reset for event_id=%s, event_name=%s (archive=%s)",
            event_id,
            event_name,
            should_archive,
        )

        archived_count = 0

        if should_archive:
            # Step 2: Query Match_Table by event_id (paginated)
            logger.info("Querying match table for event_id=%s", event_id)
            try:
                match_items = _query_all_items(match_table, event_id)
            except ClientError as exc:
                logger.error(
                    "DynamoDB Query failed on Match_Table for event_id=%s: %s",
                    event_id,
                    exc.response["Error"]["Message"],
                )
                return _build_response(
                    500, {"error": "Reset failed: unable to read matches"},
                )

            # Step 2b: Query Signup_Table by event_id for attendee lookup (paginated)
            logger.info("Querying signup table for event_id=%s", event_id)
            try:
                signup_items = _query_all_items(signup_table, event_id)
            except ClientError as exc:
                logger.error(
                    "DynamoDB Query failed on Signup_Table for event_id=%s: %s",
                    event_id,
                    exc.response["Error"]["Message"],
                )
                return _build_response(
                    500, {"error": "Reset failed: unable to read signups"},
                )

            attendee_lookup = _build_attendee_lookup(signup_items)

            # Step 3: Archive matches to Match_History_Table
            timestamp: str = datetime.now(timezone.utc).strftime(
                "%Y-%m-%dT%H:%M:%S.%f"
            )
            try:
                archived_count = _archive_matches(
                    match_history_table,
                    match_items,
                    attendee_lookup,
                    event_name,
                    timestamp,
                )
                logger.info("Archived %d match records", archived_count)
            except ClientError as exc:
                logger.error(
                    "DynamoDB write failed on Match_History_Table: %s",
                    exc.response["Error"]["Message"],
                )
                return _build_response(
                    500,
                    {"error": "Reset failed: unable to archive matches"},
                )
        else:
            logger.info("Skipping archive step (archive=false)")
            # Still need to query items for deletion (paginated)
            try:
                signup_items = _query_all_items(signup_table, event_id)
            except ClientError as exc:
                logger.error(
                    "DynamoDB Query failed on Signup_Table for event_id=%s: %s",
                    event_id,
                    exc.response["Error"]["Message"],
                )
                return _build_response(
                    500, {"error": "Reset failed: unable to read signups"},
                )
            try:
                match_items = _query_all_items(match_table, event_id)
            except ClientError as exc:
                logger.error(
                    "DynamoDB Query failed on Match_Table for event_id=%s: %s",
                    event_id,
                    exc.response["Error"]["Message"],
                )
                return _build_response(
                    500, {"error": "Reset failed: unable to read matches"},
                )

        # Step 4: Batch-delete signups for this event
        try:
            deleted_signups = _batch_delete_items(
                signup_table,
                signup_items,
                {"event_id": "event_id", "email": "email"},
                event_id,
            )
            logger.info("Deleted %d signup records", deleted_signups)
        except ClientError as exc:
            logger.error(
                "DynamoDB delete failed on Signup_Table: %s",
                exc.response["Error"]["Message"],
            )
            return _build_response(
                500,
                {"error": "Reset failed: unable to clear tables"},
            )

        # Step 5: Batch-delete matches for this event
        try:
            deleted_matches = _batch_delete_items(
                match_table,
                match_items,
                {"event_id": "event_id", "match_id": "match_id"},
                event_id,
            )
            logger.info("Deleted %d match records", deleted_matches)
        except ClientError as exc:
            logger.error(
                "DynamoDB delete failed on Match_Table: %s",
                exc.response["Error"]["Message"],
            )
            return _build_response(
                500,
                {"error": "Reset failed: unable to clear tables"},
            )

        logger.info(
            "Reset complete for event_id=%s: archived=%d, deleted_signups=%d, deleted_matches=%d",
            event_id,
            archived_count,
            deleted_signups,
            deleted_matches,
        )
        return _build_response(200, {
            "message": "Reset complete",
            "archived_matches": archived_count,
            "deleted_signups": deleted_signups,
            "deleted_matches": deleted_matches,
        })

    except Exception:
        logger.error(
            "Unhandled exception in reset_handler:\n%s",
            traceback.format_exc(),
        )
        return _build_response(500, {"error": "Internal server error"})
