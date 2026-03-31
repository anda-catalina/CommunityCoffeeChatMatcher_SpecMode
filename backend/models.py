"""Pydantic data models and constants for Anda's Coffee Chat Matcher.

Defines the core data models used across the application:
- SignupRequest: Validated signup form input
- Attendee: Stored attendee record
- MatchPair: A matched pair of attendees
- AvatarData: Anonymized avatar for public display
- EmailTemplate: Validated email template with subject, body, and body_html
"""

import re
from typing import Optional

from pydantic import BaseModel, EmailStr, ValidationInfo, field_validator

from backend.email_html_template import DEFAULT_EMAIL_HTML_BODY


DEFAULT_DOMAINS: list[dict[str, str]] = [
    {"name": "Serverless", "emoji": "\u26a1"},
    {"name": "Conteneurs", "emoji": "\U0001f4e6"},
    {"name": "AI/ML", "emoji": "\U0001f916"},
    {"name": "S\u00e9curit\u00e9", "emoji": "\U0001f512"},
    {"name": "DevOps & CI/CD", "emoji": "\U0001f504"},
    {"name": "Donn\u00e9es & analytique", "emoji": "\U0001f4ca"},
    {"name": "Community Building", "emoji": "\U0001f91d"},
    {"name": "D\u00e9veloppement de carri\u00e8re", "emoji": "\U0001f680"},
]

# Derived for backward compatibility
VALID_DOMAINS: list[str] = [d["name"] for d in DEFAULT_DOMAINS]

DEFAULT_EMAIL_TEMPLATE: dict[str, str] = {
    "subject": (
        "Anda's Coffee Chat Matcher @{event_name}"
        " \u2014 Votre coffee chat"
    ),
    "body": (
        "Bonjour {recipient_name},\n\n"
        "Suite \u00e0 votre inscription au Anda's Coffee Chat"
        " Matcher @{event_name}, "
        "vous avez \u00e9t\u00e9 mis(e) en relation pour un"
        " coffee chat !\n\n"
        "🤝 Votre partenaire :\n"
        "Nom : {partner_name}\n"
        "Email : {partner_email}\n"
        "Domaines en commun : {shared_domains}\n\n"
        "Pensez \u00e0 prendre contact et profitez"
        " de votre coffee chat ! \u2615\n"
    ),
    "body_html": DEFAULT_EMAIL_HTML_BODY,
}

# Regex to strip HTML tags
_HTML_TAG_RE = re.compile(r"<[^>]+>")


def _inline_sanitize(value: str) -> str:
    """Strip whitespace and remove HTML tags from a string.

    Args:
        value: The raw input string.

    Returns:
        str: The sanitized string with no leading/trailing whitespace
            and no HTML tags.
    """
    value = value.strip()
    value = _HTML_TAG_RE.sub("", value)
    return value.strip()


class InterestDomain(BaseModel):
    """A single interest domain with name and optional emoji.

    Attributes:
        name: Domain name, 1-50 chars after trimming whitespace.
        emoji: Optional emoji character, at most 2 Unicode code points.
    """

    name: str
    emoji: str = ""

    @field_validator("name")
    @classmethod
    def name_must_be_valid(cls, v: str) -> str:
        """Validate and trim the domain name.

        Args:
            v: Raw domain name input.

        Returns:
            str: Trimmed domain name between 1-50 characters.

        Raises:
            ValueError: If name is empty or exceeds 50 characters
                after trimming.
        """
        v = v.strip()
        if not v:
            raise ValueError("Domain name must not be empty")
        if len(v) > 50:
            raise ValueError(
                "Domain name must be at most 50 characters"
            )
        return v

    @field_validator("emoji")
    @classmethod
    def emoji_must_be_valid(cls, v: str) -> str:
        """Validate the emoji field length.

        Args:
            v: Raw emoji input.

        Returns:
            str: The validated emoji string.

        Raises:
            ValueError: If emoji exceeds 2 Unicode code points.
        """
        if len(v) > 2:
            raise ValueError(
                "Emoji must be at most 2 Unicode code points"
            )
        return v


class DomainList(BaseModel):
    """Validated list of interest domains for an event.

    Attributes:
        domains: List of 2-20 InterestDomain objects with unique names.
    """

    domains: list[InterestDomain]

    @field_validator("domains")
    @classmethod
    def domains_must_be_valid(
        cls, v: list[InterestDomain]
    ) -> list[InterestDomain]:
        """Validate the domain list constraints.

        Args:
            v: List of InterestDomain objects.

        Returns:
            list[InterestDomain]: The validated domains list.

        Raises:
            ValueError: If fewer than 2 or more than 20 domains,
                or if domain names are not unique.
        """
        if len(v) < 2:
            raise ValueError("At least 2 domains required")
        if len(v) > 20:
            raise ValueError("At most 20 domains allowed")
        names = [d.name for d in v]
        if len(names) != len(set(names)):
            raise ValueError("Domain names must be unique")
        return v


class EmailTemplate(BaseModel):
    """Validated email template with subject, body, and optional HTML body.

    Attributes:
        subject: Email subject line, non-empty, <=200 chars after trim.
        body: Plain-text email body, non-empty, <=5000 chars after trim.
        body_html: Optional HTML email body, <=20000 chars after trim.
    """

    subject: str
    body: str
    body_html: Optional[str] = None

    @field_validator("subject")
    @classmethod
    def subject_must_be_valid(cls, v: str) -> str:
        """Validate and trim the subject field.

        Args:
            v: Raw subject input.

        Returns:
            str: Trimmed subject between 1-200 characters.

        Raises:
            ValueError: If subject is empty or exceeds 200 characters
                after trimming.
        """
        v = v.strip()
        if not v:
            raise ValueError("Subject must not be empty")
        if len(v) > 200:
            raise ValueError("Subject must be at most 200 characters")
        return v

    @field_validator("body")
    @classmethod
    def body_must_be_valid(cls, v: str) -> str:
        """Validate and trim the body field.

        Args:
            v: Raw body input.

        Returns:
            str: Trimmed body between 1-5000 characters.

        Raises:
            ValueError: If body is empty or exceeds 5000 characters
                after trimming.
        """
        v = v.strip()
        if not v:
            raise ValueError("Body must not be empty")
        if len(v) > 5000:
            raise ValueError("Body must be at most 5000 characters")
        return v

    @field_validator("body_html")
    @classmethod
    def body_html_must_be_valid(cls, v: Optional[str]) -> Optional[str]:
        """Validate and trim the optional HTML body field.

        Args:
            v: Raw HTML body input, or None.

        Returns:
            Optional[str]: Trimmed HTML body <=20000 chars, or None.

        Raises:
            ValueError: If HTML body exceeds 20000 characters after
                trimming.
        """
        if v is None:
            return v
        v = v.strip()
        if not v:
            return None
        if len(v) > 20000:
            raise ValueError(
                "HTML body must be at most 20000 characters"
            )
        return v


class SignupRequest(BaseModel):
    """Validated signup form input.

    Attributes:
        name: Attendee name, 1-100 chars after sanitization.
        email: Valid email address, max 254 chars.
        domains: 2-8 interest domains from VALID_DOMAINS.
    """

    name: str
    email: EmailStr
    domains: list[str]

    @field_validator("name")
    @classmethod
    def name_must_be_valid(cls, v: str) -> str:
        """Validate and sanitize the name field.

        Args:
            v: Raw name input.

        Returns:
            str: Sanitized name between 1-100 characters.

        Raises:
            ValueError: If name is empty or exceeds 100 characters
                after sanitization.
        """
        v = _inline_sanitize(v)
        if not v:
            raise ValueError("Name must not be empty")
        if len(v) > 100:
            raise ValueError("Name must be at most 100 characters")
        return v

    @field_validator("email")
    @classmethod
    def email_must_be_valid(cls, v: str) -> str:
        """Validate email length constraint.

        Args:
            v: Email string (already validated as EmailStr by pydantic).

        Returns:
            str: The validated email.

        Raises:
            ValueError: If email exceeds 254 characters.
        """
        if len(v) > 254:
            raise ValueError("Email must be at most 254 characters")
        return v

    @field_validator("domains")
    @classmethod
    def domains_must_be_valid(
        cls, v: list[str], info: ValidationInfo
    ) -> list[str]:
        """Validate interest domains selection.

        Checks submitted domains against an allowed list. When
        ``info.context`` contains a ``valid_domains`` key (set via
        ``model_validate(..., context={"valid_domains": [...]})``),
        that list is used. Otherwise falls back to the module-level
        ``VALID_DOMAINS`` constant.

        Args:
            v: List of selected domain strings.
            info: Pydantic validation info carrying optional context.

        Returns:
            list[str]: The validated domains list.

        Raises:
            ValueError: If fewer than 2 or more than 8 domains selected,
                or if any domain is not in the allowed list.
        """
        if len(v) < 2:
            raise ValueError("At least 2 domains required")
        if len(v) > 8:
            raise ValueError("At most 8 domains allowed")
        allowed = (info.context or {}).get(
            "valid_domains", VALID_DOMAINS
        )
        invalid = [d for d in v if d not in allowed]
        if invalid:
            raise ValueError(
                f"Invalid domain(s): {', '.join(invalid)}"
            )
        return v


class Attendee(BaseModel):
    """Stored attendee record.

    Attributes:
        attendee_id: UUID identifier for the attendee.
        name: Sanitized attendee name.
        email: Attendee email address.
        domains: List of selected interest domains.
    """

    attendee_id: str
    name: str
    email: str
    domains: list[str]


class MatchPair(BaseModel):
    """A matched pair of attendees.

    Attributes:
        match_id: UUID identifier for the match.
        attendee_1_id: First attendee's UUID.
        attendee_2_id: Second attendee's UUID.
        shared_domains: List of shared interest domains.
    """

    match_id: str
    attendee_1_id: str
    attendee_2_id: str
    shared_domains: list[str]


class AvatarData(BaseModel):
    """Anonymized avatar for public display.

    Attributes:
        attendee_id: UUID identifier for the attendee.
        initials: 1-2 uppercase characters derived from the name.
        color: Hex color string (e.g. "#A3C4F3").
        domains: List of selected interest domains.
    """

    attendee_id: str
    initials: str
    color: str
    domains: list[str]


class EventConfig(BaseModel):
    """Event configuration record.

    Attributes:
        config_key: Fixed key identifier (e.g. "current_event").
        event_name: Configurable event name, 1-200 chars after trimming.
    """

    config_key: str
    event_name: str

    @field_validator("event_name")
    @classmethod
    def event_name_must_be_valid(cls, v: str) -> str:
        """Validate and sanitize the event name field.

        Args:
            v: Raw event name input.

        Returns:
            str: Trimmed event name between 1-200 characters.

        Raises:
            ValueError: If event name is empty or exceeds 200 characters
                after trimming whitespace.
        """
        v = v.strip()
        if not v:
            raise ValueError("Event name must not be empty")
        if len(v) > 200:
            raise ValueError(
                "Event name must be at most 200 characters"
            )
        return v


class MatchHistoryRecord(BaseModel):
    """Archived match record for history.

    Attributes:
        event_name: Event name at time of archival.
        timestamp: ISO 8601 timestamp of the archive operation.
        match_id: Original match pair UUID.
        attendee_1_name: First attendee's name.
        attendee_1_email: First attendee's email.
        attendee_2_name: Second attendee's name.
        attendee_2_email: Second attendee's email.
        shared_domains: List of shared interest domains.
    """

    event_name: str
    timestamp: str
    match_id: str
    attendee_1_name: str
    attendee_1_email: str
    attendee_2_name: str
    attendee_2_email: str
    shared_domains: list[str]


class ExportMatchRecord(BaseModel):
    """Match record with full attendee details for CSV export.

    Attributes:
        match_id: Match pair UUID.
        attendee_1_name: First attendee's name.
        attendee_1_email: First attendee's email.
        attendee_2_name: Second attendee's name.
        attendee_2_email: Second attendee's email.
        shared_domains: List of shared interest domains.
    """

    match_id: str
    attendee_1_name: str
    attendee_1_email: str
    attendee_2_name: str
    attendee_2_email: str
    shared_domains: list[str]
