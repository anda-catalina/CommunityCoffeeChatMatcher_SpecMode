"""Lambda handler for async email sending — invoked by match_handler.

Receives match data and attendee details via asynchronous Lambda
invocation (InvocationType='Event'), reconstructs Pydantic models,
and delegates to send_match_emails() for SES delivery.

This handler runs independently of the API Gateway request lifecycle,
with a 5-minute timeout to accommodate large attendee counts.
"""

import re
import traceback
from typing import Any

from aws_lambda_powertools import Logger
from botocore.exceptions import ClientError
from pydantic import ValidationError

from backend.email_service import send_match_emails
from backend.models import Attendee, MatchPair


logger = Logger(service="email_sender_handler")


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


def handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    """Handle async email sending invocation from match_handler.

    Deserializes the payload into MatchPair and Attendee Pydantic
    objects, then calls send_match_emails() to deliver notifications
    via SES.

    Args:
        event: Lambda invocation payload containing:
            - matches: List of match pair dicts.
            - attendees_map: Dict mapping attendee_id to attendee dicts.
            - event_name: Name of the event.
            - email_template: Optional email template dict.
        context: Lambda context object (unused but required by runtime).

    Returns:
        dict: Result summary with statusCode and body.
    """
    try:
        # Validate required keys in payload
        if not isinstance(event, dict):
            logger.error("Payload is not a dict, got %s", type(event).__name__)
            return {"statusCode": 400, "body": "Invalid payload format"}

        raw_matches = event.get("matches")
        raw_attendees_map = event.get("attendees_map")
        event_name = event.get("event_name", "Anda's Coffee Chat Matcher")
        email_template = event.get("email_template")

        if raw_matches is None or raw_attendees_map is None:
            logger.error(
                "Missing required keys in payload: matches=%s, attendees_map=%s",
                raw_matches is not None,
                raw_attendees_map is not None,
            )
            return {"statusCode": 400, "body": "Missing matches or attendees_map"}

        if not isinstance(raw_matches, list) or not isinstance(raw_attendees_map, dict):
            logger.error(
                "Invalid payload types: matches=%s, attendees_map=%s",
                type(raw_matches).__name__,
                type(raw_attendees_map).__name__,
            )
            return {"statusCode": 400, "body": "Invalid payload types"}

        # Deserialize match dicts into MatchPair objects
        matches: list[MatchPair] = []
        for raw_match in raw_matches:
            try:
                matches.append(MatchPair(**raw_match))
            except (ValidationError, TypeError) as exc:
                logger.error("Failed to deserialize MatchPair: %s", exc)
                return {"statusCode": 400, "body": "Invalid match data"}

        # Deserialize attendee dicts into Attendee objects
        attendees_map: dict[str, Attendee] = {}
        for attendee_id, raw_attendee in raw_attendees_map.items():
            try:
                attendee = Attendee(**raw_attendee)
                attendees_map[attendee_id] = attendee
            except (ValidationError, TypeError) as exc:
                logger.error(
                    "Failed to deserialize Attendee id=%s: %s",
                    attendee_id,
                    exc,
                )
                return {"statusCode": 400, "body": "Invalid attendee data"}

        logger.info(
            "Processing %d matches for %d attendees, event=%s",
            len(matches),
            len(attendees_map),
            event_name,
        )

        # Call existing email service
        results = send_match_emails(
            matches=matches,
            attendees_map=attendees_map,
            event_name=event_name,
            email_template=email_template,
        )

        success_count = sum(1 for r in results if r["success"])
        failure_count = len(results) - success_count

        logger.info(
            "Email sending complete: %d/%d successful, %d failed",
            success_count,
            len(results),
            failure_count,
        )

        return {
            "statusCode": 200,
            "body": {
                "emails_sent": success_count,
                "emails_failed": failure_count,
            },
        }

    except ClientError as exc:
        logger.error(
            "AWS ClientError during email sending: %s",
            exc.response["Error"]["Message"],
        )
        return {"statusCode": 500, "body": "Email sending failed"}

    except Exception:
        logger.error(
            "Unhandled exception in email_sender_handler:\n%s",
            traceback.format_exc(),
        )
        return {"statusCode": 500, "body": "Internal error"}
