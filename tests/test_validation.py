"""Unit tests for backend.validation module.

Tests cover expected use, edge cases, and failure cases for
``sanitize_string`` and ``validate_signup``.
"""

import pytest
from pydantic import ValidationError

from backend.models import VALID_DOMAINS
from backend.validation import sanitize_string, validate_signup


# ---------------------------------------------------------------------------
# sanitize_string tests
# ---------------------------------------------------------------------------


class TestSanitizeString:
    """Tests for the sanitize_string function."""

    def test_strips_leading_and_trailing_whitespace(self) -> None:
        """It should remove leading and trailing whitespace."""
        assert sanitize_string("  hello  ") == "hello"

    def test_removes_html_tags(self) -> None:
        """It should remove HTML tags from the string."""
        assert sanitize_string("<b>bold</b>") == "bold"

    def test_removes_nested_html_tags(self) -> None:
        """It should remove nested/multiple HTML tags."""
        assert sanitize_string("<div><span>text</span></div>") == "text"

    def test_idempotent(self) -> None:
        """It should produce the same result when applied twice."""
        raw = "  <b>Hello</b>  World  "
        once = sanitize_string(raw)
        twice = sanitize_string(once)
        assert once == twice

    def test_empty_string(self) -> None:
        """It should return empty string for empty input."""
        assert sanitize_string("") == ""

    def test_whitespace_only(self) -> None:
        """It should return empty string for whitespace-only input."""
        assert sanitize_string("   \t\n  ") == ""

    def test_no_tags_no_whitespace_unchanged(self) -> None:
        """It should leave clean strings unchanged."""
        assert sanitize_string("clean") == "clean"

    def test_preserves_internal_whitespace(self) -> None:
        """It should preserve whitespace between words."""
        assert sanitize_string("  hello   world  ") == "hello   world"

    def test_self_closing_html_tags(self) -> None:
        """It should remove self-closing HTML tags."""
        assert sanitize_string("before<br/>after") == "beforeafter"

    def test_html_attributes_stripped(self) -> None:
        """It should remove tags with attributes."""
        result = sanitize_string('<a href="http://x.com">link</a>')
        assert result == "link"


# ---------------------------------------------------------------------------
# validate_signup tests
# ---------------------------------------------------------------------------


class TestValidateSignup:
    """Tests for the validate_signup function."""

    def test_valid_signup_returns_signup_request(self) -> None:
        """It should return a SignupRequest for valid input."""
        data = {
            "name": "Alice Smith",
            "email": "alice@example.com",
            "domains": ["Serverless", "AI/ML"],
        }
        result = validate_signup(data)
        assert result.name == "Alice Smith"
        assert result.email == "alice@example.com"
        assert result.domains == ["Serverless", "AI/ML"]

    def test_sanitizes_name_whitespace(self) -> None:
        """It should strip whitespace from name via model validation."""
        data = {
            "name": "  Bob  ",
            "email": "bob@example.com",
            "domains": ["Sécurité", "Conteneurs"],
        }
        result = validate_signup(data)
        assert result.name == "Bob"

    def test_sanitizes_name_html(self) -> None:
        """It should remove HTML tags from name via model validation."""
        data = {
            "name": "<script>alert('x')</script>Carol",
            "email": "carol@example.com",
            "domains": ["Serverless", "AI/ML"],
        }
        result = validate_signup(data)
        assert "<" not in result.name
        assert "Carol" in result.name

    def test_accepts_max_length_name(self) -> None:
        """It should accept a name of exactly 100 characters."""
        data = {
            "name": "A" * 100,
            "email": "test@example.com",
            "domains": ["Serverless", "AI/ML"],
        }
        result = validate_signup(data)
        assert len(result.name) == 100

    def test_accepts_all_eight_domains(self) -> None:
        """It should accept all 8 valid domains."""
        data = {
            "name": "Test",
            "email": "test@example.com",
            "domains": list(VALID_DOMAINS),
        }
        result = validate_signup(data)
        assert len(result.domains) == 8

    def test_rejects_empty_name(self) -> None:
        """It should raise ValidationError for empty name."""
        with pytest.raises(ValidationError, match="Name must not be empty"):
            validate_signup(
                {
                    "name": "",
                    "email": "test@example.com",
                    "domains": ["Serverless", "AI/ML"],
                }
            )

    def test_rejects_name_over_100_chars(self) -> None:
        """It should raise ValidationError for name exceeding 100 chars."""
        with pytest.raises(
            ValidationError, match="Name must be at most 100 characters"
        ):
            validate_signup(
                {
                    "name": "A" * 101,
                    "email": "test@example.com",
                    "domains": ["Serverless", "AI/ML"],
                }
            )

    def test_rejects_invalid_email(self) -> None:
        """It should raise ValidationError for invalid email format."""
        with pytest.raises(ValidationError):
            validate_signup(
                {
                    "name": "Test",
                    "email": "not-an-email",
                    "domains": ["Serverless", "AI/ML"],
                }
            )

    def test_rejects_fewer_than_2_domains(self) -> None:
        """It should raise ValidationError for fewer than 2 domains."""
        with pytest.raises(
            ValidationError, match="At least 2 domains required"
        ):
            validate_signup(
                {
                    "name": "Test",
                    "email": "test@example.com",
                    "domains": ["Serverless"],
                }
            )

    def test_rejects_invalid_domain(self) -> None:
        """It should raise ValidationError for invalid domain names."""
        with pytest.raises(ValidationError, match="Invalid domain"):
            validate_signup(
                {
                    "name": "Test",
                    "email": "test@example.com",
                    "domains": ["Serverless", "NotADomain"],
                }
            )

    def test_rejects_missing_fields(self) -> None:
        """It should raise ValidationError when required fields are missing."""
        with pytest.raises(ValidationError):
            validate_signup({"name": "Test"})

    def test_rejects_empty_dict(self) -> None:
        """It should raise ValidationError for empty input."""
        with pytest.raises(ValidationError):
            validate_signup({})
