"""Lambda handler for POST /match — trigger matching and send emails.

Queries the Signup_Table for attendees belonging to a specific event,
runs the matching algorithm, stores results in the Match_Table (scoped
by event_id), triggers email notifications, and returns match results
with attendee details.

Returns:
    200 with match results, 400 if event_id missing or fewer than 2
    attendees, 500 on unexpected errors.
"""

import json
import os
import re
import traceback
from datetime import datetime, timezone

import boto3
from aws_lambda_powertools import Logger
from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError

from backend.avatar import get_initials, name_to_color
from backend.matcher import match_attendees
from backend.models import Attendee, MatchPair


logger = Logger(service="match_handler")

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


def _invoke_email_sender_async(
    matches: list[MatchPair],
    attendees_map: dict[str, Attendee],
    event_name: str,
    email_template: dict[str, str] | None,
) -> None:
    """Invoke the email_sender Lambda asynchronously to send match emails.

    Serializes match and attendee data into a JSON payload and invokes
    the email_sender Lambda with ``InvocationType='Event'`` (fire-and-forget).
    Failures are logged as warnings but do not raise — email delivery is
    best-effort and must not block the match results response.

    Args:
        matches: List of MatchPair objects to include in the payload.
        attendees_map: Mapping of attendee_id to Attendee for the payload.
        event_name: Name of the event for email templates.
        email_template: Optional custom email template dict.
    """
    function_name: str = os.environ.get("EMAIL_SENDER_FUNCTION_NAME", "")
    if not function_name:
        logger.warning("EMAIL_SENDER_FUNCTION_NAME not set, skipping async email invocation")
        return

    payload: dict = {
        "matches": [m.model_dump() for m in matches],
        "attendees_map": {
            aid: att.model_dump() for aid, att in attendees_map.items()
        },
        "event_name": event_name,
        "email_template": email_template,
    }

    try:
        lambda_client = boto3.client("lambda")
        lambda_client.invoke(
            FunctionName=function_name,
            InvocationType="Event",
            Payload=json.dumps(payload),
        )
        logger.info(
            "Async email_sender invoked for %d matches (%d attendees)",
            len(matches),
            len(attendees_map),
        )
    except Exception:
        logger.warning(
            "Failed to invoke email_sender Lambda asynchronously:\n%s",
            traceback.format_exc(),
        )


def handler(event: dict, context: object) -> dict:
    """Handle POST /match requests.

    Extracts ``event_id`` from the request body, queries the Signup_Table
    for attendees belonging to that event, validates that at least 2 exist,
    runs the matching algorithm, stores results in the Match_Table (scoped
    by event_id), sends email notifications, and updates the event status
    to "matched" in Event_Config_Table.

    Args:
        event: API Gateway proxy event dict.
        context: Lambda context object (unused but required by the runtime).

    Returns:
        dict: API Gateway proxy response with statusCode, headers, and body.
            - 200: Match results with attendee details.
            - 400: Missing event_id or fewer than 2 attendees registered.
            - 500: Unexpected internal error.
    """
    try:
        # Parse request body and extract event_id
        try:
            body: dict = json.loads(event.get("body") or "{}")
        except (json.JSONDecodeError, TypeError):
            logger.warning("Malformed JSON body received")
            return _build_response(400, {"error": "Invalid request body"})

        event_id: object = body.get("event_id")
        if not event_id or not isinstance(event_id, str):
            logger.warning("Missing or invalid event_id in request body")
            return _build_response(
                400, {"error": "event_id is required and must be a string"},
            )

        signup_table_name: str = os.environ["SIGNUP_TABLE_NAME"]
        match_table_name: str = os.environ["MATCH_TABLE_NAME"]
        event_config_table_name: str = os.environ["EVENT_CONFIG_TABLE_NAME"]
        dynamodb = boto3.resource("dynamodb")
        signup_table = dynamodb.Table(signup_table_name)
        match_table = dynamodb.Table(match_table_name)
        event_config_table = dynamodb.Table(event_config_table_name)

        # Step 1: Query Signup_Table for attendees in this event
        logger.info("Querying signup table for event_id=%s", event_id)
        try:
            query_response = signup_table.query(
                KeyConditionExpression=Key("event_id").eq(event_id),
            )
            items = query_response.get("Items", [])
        except ClientError as exc:
            logger.error(
                "DynamoDB Query failed on Signup_Table for event_id=%s: %s",
                event_id,
                exc.response["Error"]["Message"],
            )
            return _build_response(500, {"error": "Internal server error"})

        # Step 2: Validate minimum attendee count
        if len(items) < 2:
            logger.warning(
                "Not enough attendees to match: found %d", len(items)
            )
            return _build_response(
                400, {"error": "Not enough attendees to match"}
            )

        # Step 3: Create Attendee objects from DynamoDB records
        attendees: list[Attendee] = []
        attendees_map: dict[str, Attendee] = {}
        for item in items:
            attendee = Attendee(
                attendee_id=item["attendee_id"],
                name=item["name"],
                email=item["email"],
                domains=item["domains"],
            )
            attendees.append(attendee)
            attendees_map[attendee.attendee_id] = attendee
            logger.debug(
                "Loaded attendee: id=%s email=%s",
                attendee.attendee_id,
                _mask_email(attendee.email),
            )

        # Step 4: Create organizer attendee for odd-count wildcard
        organizer_name: str = os.environ.get("ORGANIZER_NAME", "Organizer")
        organizer_email: str = os.environ.get(
            "ORGANIZER_EMAIL", "organizer@example.com"
        )
        organizer = Attendee(
            attendee_id="organizer",
            name=organizer_name,
            email=organizer_email,
            domains=[],
        )
        attendees_map[organizer.attendee_id] = organizer

        # Step 5: Run matching algorithm
        logger.info("Running matching algorithm for %d attendees", len(attendees))
        matches: list[MatchPair] = match_attendees(attendees, organizer)
        logger.info("Matching complete: %d pairs generated", len(matches))

        # Step 6: Clear existing matches for this event before storing new ones
        try:
            _clear_match_table(match_table, event_id)
        except ClientError as exc:
            logger.error(
                "DynamoDB delete failed on Match_Table: %s",
                exc.response["Error"]["Message"],
            )
            return _build_response(500, {"error": "Internal server error"})

        # Step 6b: Store match results in Match_Table via BatchWriteItem
        created_at: str = datetime.now(timezone.utc).strftime(
            "%Y-%m-%dT%H:%M:%S.%f"
        )
        try:
            _store_matches(match_table, matches, created_at, event_id)
        except ClientError as exc:
            logger.error(
                "DynamoDB BatchWriteItem failed on Match_Table: %s",
                exc.response["Error"]["Message"],
            )
            return _build_response(500, {"error": "Internal server error"})

        # Step 7: Fetch event name and email template from Event_Config_Table
        event_name: str = "Anda's Coffee Chat Matcher"
        email_template: dict[str, str] | None = None
        try:
            config_resp = event_config_table.get_item(
                Key={"event_id": event_id}
            )
            if "Item" in config_resp:
                event_name = config_resp["Item"].get(
                    "event_name", "Anda's Coffee Chat Matcher"
                )
                raw_template = config_resp["Item"].get("email_template")
                if (
                    raw_template
                    and isinstance(raw_template, dict)
                    and raw_template.get("subject")
                    and raw_template.get("body")
                ):
                    email_template = raw_template
            logger.info("Using event name: %s", event_name)
        except ClientError as exc:
            logger.warning(
                "Failed to read event config, using defaults: %s",
                exc.response["Error"]["Message"],
            )

        # Step 8b: Update event status to "matched" in Event_Config_Table
        try:
            event_config_table.update_item(
                Key={"event_id": event_id},
                UpdateExpression="SET #s = :s",
                ExpressionAttributeNames={"#s": "status"},
                ExpressionAttributeValues={":s": "matched"},
            )
            logger.info("Updated event status to 'matched' for event_id=%s", event_id)
        except ClientError as exc:
            logger.warning(
                "Failed to update event status for event_id=%s: %s",
                event_id,
                exc.response["Error"]["Message"],
            )

        # Step 8c: Invoke email_sender Lambda asynchronously (best-effort)
        _invoke_email_sender_async(
            matches=matches,
            attendees_map=attendees_map,
            event_name=event_name,
            email_template=email_template,
        )

        # Step 9: Build response with attendee details
        response_matches: list[dict] = []
        for match in matches:
            a1 = attendees_map.get(match.attendee_1_id)
            a2 = attendees_map.get(match.attendee_2_id)
            response_matches.append({
                "match_id": match.match_id,
                "attendee_1": {
                    "attendee_id": match.attendee_1_id,
                    "name": a1.name if a1 else "Unknown",
                    "domains": a1.domains if a1 else [],
                },
                "attendee_2": {
                    "attendee_id": match.attendee_2_id,
                    "name": a2.name if a2 else "Unknown",
                    "domains": a2.domains if a2 else [],
                },
                "shared_domains": match.shared_domains,
            })

        return _build_response(200, {"matches": response_matches})

    except Exception:
        logger.error(
            "Unhandled exception in match_handler:\n%s",
            traceback.format_exc(),
        )
        return _build_response(500, {"error": "Internal server error"})


def _clear_match_table(table: object, event_id: str) -> None:
    """Delete existing matches for a specific event from the Match_Table.

    Queries the table by event_id and batch-deletes all matching items
    so that re-running matching does not accumulate stale match records.

    Args:
        table: DynamoDB Table resource for the Match_Table.
        event_id: The event identifier to scope the deletion.

    Raises:
        ClientError: If the DynamoDB query or delete operation fails.
    """
    query_response = table.query(
        KeyConditionExpression=Key("event_id").eq(event_id),
    )
    items = query_response.get("Items", [])
    if not items:
        return
    with table.batch_writer() as batch:
        for item in items:
            batch.delete_item(
                Key={"event_id": event_id, "match_id": item["match_id"]},
            )


def _store_matches(
    table: object,
    matches: list[MatchPair],
    created_at: str,
    event_id: str,
) -> None:
    """Store match results in the Match_Table using BatchWriteItem.

    Writes match pairs in batches of 25 (DynamoDB limit), each scoped
    to the given event_id.

    Args:
        table: DynamoDB Table resource for the Match_Table.
        matches: List of MatchPair objects to store.
        created_at: ISO 8601 timestamp for the created_at field.
        event_id: The event identifier to scope the matches.

    Raises:
        ClientError: If the DynamoDB write operation fails.
    """
    with table.batch_writer() as batch:
        for match in matches:
            batch.put_item(
                Item={
                    "event_id": event_id,
                    "match_id": match.match_id,
                    "attendee_1_id": match.attendee_1_id,
                    "attendee_2_id": match.attendee_2_id,
                    "shared_domains": match.shared_domains,
                    "created_at": created_at,
                }
            )
