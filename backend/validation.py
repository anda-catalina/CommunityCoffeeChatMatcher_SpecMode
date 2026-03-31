"""Centralized input validation and sanitization for Anda's Coffee Chat Matcher.

Provides canonical sanitization and validation functions used by Lambda
handlers and other backend modules. The ``sanitize_string`` function is
the single source of truth for string cleaning; ``validate_signup``
delegates to the ``SignupRequest`` pydantic model for full input
validation.
"""

import re

from backend.models import SignupRequest


# Regex to strip HTML tags – matches anything between < and >.
_HTML_TAG_RE = re.compile(r"<[^>]+>")


def sanitize_string(value: str) -> str:
    """Strip whitespace and remove HTML tags from a string.

    This function is idempotent: applying it twice yields the same
    result as applying it once.

    Args:
        value: The raw input string.

    Returns:
        The sanitized string with no leading/trailing whitespace
        and no HTML tags.
    """
    value = value.strip()
    value = _HTML_TAG_RE.sub("", value)
    return value.strip()


def validate_signup(
    data: dict,
    valid_domains: list[str] | None = None,
) -> SignupRequest:
    """Validate and sanitize signup input using pydantic.

    Parses the incoming dictionary through the ``SignupRequest`` model,
    which applies field-level validators (name length, email format,
    domain membership) and sanitization (whitespace/HTML stripping).

    Args:
        data: Raw signup payload, expected to contain ``name``,
            ``email``, and ``domains`` keys.
        valid_domains: Optional list of valid domain names for this
            event. When provided, the validator checks submitted
            domains against this list instead of the global
            ``VALID_DOMAINS`` constant. When ``None``, the default
            ``VALID_DOMAINS`` list is used.

    Returns:
        A validated ``SignupRequest`` instance with sanitized fields.

    Raises:
        pydantic.ValidationError: If any field fails validation, with
            descriptive per-field error messages.
    """
    if valid_domains is not None:
        return SignupRequest.model_validate(
            data, context={"valid_domains": valid_domains}
        )
    return SignupRequest(**data)
