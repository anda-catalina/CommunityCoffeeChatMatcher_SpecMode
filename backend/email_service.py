"""Email service module for Anda's Coffee Chat Matcher.

Sends match notification emails via Amazon SES to each attendee in every
matched pair. Failures are logged with masked email addresses and attendee
identifiers; individual send failures do not raise exceptions.
"""

import logging
import os
import re

import boto3
from botocore.exceptions import ClientError

from backend.models import Attendee, MatchPair, DEFAULT_EMAIL_TEMPLATE


logger = logging.getLogger(__name__)


def _mask_email(email: str) -> str:
    """Mask an email address for safe logging.

    Replaces all but the first character of the local part with asterisks,
    e.g. "alice@example.com" → "a****@example.com".

    Args:
        email: The raw email address to mask.

    Returns:
        str: The masked email address.
    """
    match = re.match(r"^([^@])([^@]*)(@.+)$", email)
    if not match:
        return "***@***"
    return f"{match.group(1)}{'*' * len(match.group(2))}{match.group(3)}"


class _SafeFormatDict(dict):
    """Dict subclass that returns '{key}' for missing keys in format_map.

    Used by render_template() to leave unknown placeholders unchanged
    instead of raising a KeyError.
    """

    def __missing__(self, key: str) -> str:
        """Return the placeholder literal for unknown keys.

        Args:
            key: The missing dictionary key.

        Returns:
            str: The key wrapped in curly braces, e.g. '{key}'.
        """
        return "{" + key + "}"


def render_template(
    subject_template: str,
    body_template: str,
    recipient_name: str,
    partner_name: str,
    partner_email: str,
    shared_domains: list[str],
    event_name: str,
    body_html_template: str | None = None,
) -> tuple[str, str, str | None]:
    """Render an email template by substituting placeholder variables.

    Supported placeholders: {recipient_name}, {partner_name},
    {partner_email}, {shared_domains}, {event_name}.
    Unknown placeholders are left unchanged.

    Args:
        subject_template: Email subject with placeholders.
        body_template: Plain-text email body with placeholders.
        recipient_name: Name of the email recipient.
        partner_name: Name of the matched partner.
        partner_email: Email of the matched partner.
        shared_domains: List of shared interest domains.
        event_name: Name of the event.
        body_html_template: Optional HTML email body with placeholders.

    Returns:
        tuple[str, str, str | None]: Rendered (subject, body, body_html).
    """
    domains_str = ", ".join(shared_domains) if shared_domains else "Aucun"
    values = _SafeFormatDict(
        recipient_name=recipient_name,
        partner_name=partner_name,
        partner_email=partner_email,
        shared_domains=domains_str,
        event_name=event_name,
    )
    rendered_html: str | None = None
    if body_html_template:
        rendered_html = body_html_template.format_map(values)
    return (
        subject_template.format_map(values),
        body_template.format_map(values),
        rendered_html,
    )


def _build_email_body(
    recipient_name: str,
    partner_name: str,
    partner_email: str,
    shared_domains: list[str],
    event_name: str = "Anda's Coffee Chat Matcher",
) -> str:
    """Build the plain-text email body for a match notification in French.

    Delegates to render_template() using the DEFAULT_EMAIL_TEMPLATE.
    Kept for backward compatibility.

    Args:
        recipient_name: Name of the attendee receiving the email.
        partner_name: Name of the matched partner.
        partner_email: Email address of the matched partner.
        shared_domains: List of shared interest domains.
        event_name: Name of the current event to display in the email.

    Returns:
        str: The formatted email body in French.
    """
    _, body, _ = render_template(
        subject_template=DEFAULT_EMAIL_TEMPLATE["subject"],
        body_template=DEFAULT_EMAIL_TEMPLATE["body"],
        recipient_name=recipient_name,
        partner_name=partner_name,
        partner_email=partner_email,
        shared_domains=shared_domains,
        event_name=event_name,
    )
    return body


def send_match_emails(
    matches: list[MatchPair],
    attendees_map: dict[str, Attendee],
    event_name: str = "Anda's Coffee Chat Matcher",
    email_template: dict[str, str] | None = None,
) -> list[dict]:
    """Send notification emails to all matched pairs via Amazon SES.

    For each MatchPair, sends one email to each attendee containing their
    partner's name, email address, and shared interest domains. Failures
    are logged with the attendee identifier and masked email; they do not
    raise exceptions.

    Args:
        matches: List of MatchPair objects produced by the matcher.
        attendees_map: Mapping of attendee_id to Attendee for lookup.
        event_name: Name of the current event to use in email subject
            and body.
        email_template: Optional dict with 'subject' and 'body' keys
            containing template strings. Falls back to
            DEFAULT_EMAIL_TEMPLATE when None.

    Returns:
        list[dict]: One result dict per attempted send, each containing:
            - ``attendee_id`` (str): The recipient's identifier.
            - ``success`` (bool): Whether the send succeeded.
            - ``error`` (str | None): Error message on failure, else None.
    """
    sender_email: str = os.environ["SENDER_EMAIL"]
    ses_client = boto3.client("ses")
    results: list[dict] = []
    template = email_template or DEFAULT_EMAIL_TEMPLATE

    for match in matches:
        attendee_1 = attendees_map.get(match.attendee_1_id)
        attendee_2 = attendees_map.get(match.attendee_2_id)

        for recipient, partner in (
            (attendee_1, attendee_2),
            (attendee_2, attendee_1),
        ):
            if recipient is None or partner is None:
                logger.warning(
                    "Skipping email for match %s: attendee not found in map "
                    "(attendee_1_id=%s, attendee_2_id=%s)",
                    match.match_id,
                    match.attendee_1_id,
                    match.attendee_2_id,
                )
                if recipient is None:
                    results.append(
                        {
                            "attendee_id": match.attendee_1_id
                            if attendee_1 is None
                            else match.attendee_2_id,
                            "success": False,
                            "error": "Attendee not found in attendees_map",
                        }
                    )
                continue

            subject, body, body_html = render_template(
                subject_template=template["subject"],
                body_template=template["body"],
                recipient_name=recipient.name,
                partner_name=partner.name,
                partner_email=partner.email,
                shared_domains=match.shared_domains,
                event_name=event_name,
                body_html_template=template.get("body_html"),
            )

            ses_body: dict = {
                "Text": {
                    "Data": body,
                    "Charset": "UTF-8",
                },
            }
            if body_html:
                ses_body["Html"] = {
                    "Data": body_html,
                    "Charset": "UTF-8",
                }

            try:
                ses_client.send_email(
                    Source=sender_email,
                    Destination={"ToAddresses": [recipient.email]},
                    Message={
                        "Subject": {
                            "Data": subject,
                            "Charset": "UTF-8",
                        },
                        "Body": ses_body,
                    },
                )
                results.append(
                    {
                        "attendee_id": recipient.attendee_id,
                        "success": True,
                        "error": None,
                    }
                )
            except ClientError as exc:
                error_msg = str(exc)
                logger.error(
                    "Failed to send email to attendee_id=%s (%s): %s",
                    recipient.attendee_id,
                    _mask_email(recipient.email),
                    error_msg,
                )
                results.append(
                    {
                        "attendee_id": recipient.attendee_id,
                        "success": False,
                        "error": error_msg,
                    }
                )

    return results
