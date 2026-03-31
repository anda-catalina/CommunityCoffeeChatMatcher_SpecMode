"""Unit tests for email_template support in event_config_handler and match_handler.

Tests cover GET returning default/stored templates, PUT storing/rejecting/preserving
templates, and match_handler passing the template to send_match_emails().
Uses moto to mock DynamoDB and SES.

Validates: Requirements 2.1-2.6, 4.4
"""

import json
from unittest.mock import patch

import boto3
import pytest
from moto import mock_aws

from backend.handlers.event_config_handler import handler as config_handler
from backend.handlers.match_handler import handler as match_handler
from backend.models import DEFAULT_EMAIL_TEMPLATE

_TEST_EVENT_ID = "evt-tmpl-001"

_CUSTOM_TEMPLATE: dict[str, str] = {
    "subject": "Hello from {event_name}",
    "body": "Hi {recipient_name}, meet {partner_name} ({partner_email}). Shared: {shared_domains}.",
}


@pytest.fixture(autouse=True)
def _aws_env(monkeypatch):
    """Set up AWS environment variables for mock services."""
    monkeypatch.setenv("EVENT_CONFIG_TABLE_NAME", "EventConfigTable")
    monkeypatch.setenv("SIGNUP_TABLE_NAME", "SignupTable")
    monkeypatch.setenv("MATCH_TABLE_NAME", "MatchTable")
    monkeypatch.setenv("SENDER_EMAIL", "sender@example.com")
    monkeypatch.setenv("AWS_DEFAULT_REGION", "us-east-1")
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "testing")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "testing")
    monkeypatch.setenv("AWS_SECURITY_TOKEN", "testing")
    monkeypatch.setenv("AWS_SESSION_TOKEN", "testing")
    monkeypatch.setenv("POWERTOOLS_LOG_LEVEL", "DEBUG")


def _create_tables() -> None:
    """Create all mock DynamoDB tables needed for testing."""
    dynamodb = boto3.resource("dynamodb", region_name="us-east-1")
    dynamodb.create_table(
        TableName="EventConfigTable",
        KeySchema=[{"AttributeName": "event_id", "KeyType": "HASH"}],
        AttributeDefinitions=[
            {"AttributeName": "event_id", "AttributeType": "S"},
        ],
        BillingMode="PAY_PER_REQUEST",
    )
    dynamodb.create_table(
        TableName="SignupTable",
        KeySchema=[
            {"AttributeName": "event_id", "KeyType": "HASH"},
            {"AttributeName": "email", "KeyType": "RANGE"},
        ],
        AttributeDefinitions=[
            {"AttributeName": "event_id", "AttributeType": "S"},
            {"AttributeName": "email", "AttributeType": "S"},
        ],
        BillingMode="PAY_PER_REQUEST",
    )
    dynamodb.create_table(
        TableName="MatchTable",
        KeySchema=[
            {"AttributeName": "event_id", "KeyType": "HASH"},
            {"AttributeName": "match_id", "KeyType": "RANGE"},
        ],
        AttributeDefinitions=[
            {"AttributeName": "event_id", "AttributeType": "S"},
            {"AttributeName": "match_id", "AttributeType": "S"},
        ],
        BillingMode="PAY_PER_REQUEST",
    )


def _set_event_config(
    event_id: str,
    event_name: str,
    email_template: dict[str, str] | None = None,
) -> None:
    """Insert an event config record, optionally with an email_template."""
    table = boto3.resource("dynamodb", region_name="us-east-1").Table(
        "EventConfigTable",
    )
    item: dict = {"event_id": event_id, "event_name": event_name, "status": "active"}
    if email_template is not None:
        item["email_template"] = email_template
    table.put_item(Item=item)


def _insert_attendee(
    event_id: str,
    email: str,
    attendee_id: str,
    name: str,
    domains: list[str],
) -> None:
    """Insert an attendee record into the mock SignupTable."""
    table = boto3.resource("dynamodb", region_name="us-east-1").Table(
        "SignupTable",
    )
    table.put_item(
        Item={
            "event_id": event_id,
            "email": email,
            "attendee_id": attendee_id,
            "name": name,
            "domains": domains,
            "created_at": "2024-01-01T00:00:00.000000",
        },
    )


def _verify_ses() -> None:
    """Verify sender email identity in mock SES."""
    ses = boto3.client("ses", region_name="us-east-1")
    ses.verify_email_identity(EmailAddress="sender@example.com")


def _make_get_event(event_id: str) -> dict:
    """Build a minimal API Gateway GET event."""
    return {
        "httpMethod": "GET",
        "queryStringParameters": {"event_id": event_id},
    }


def _make_put_event(body: dict) -> dict:
    """Build a minimal API Gateway PUT event."""
    return {"httpMethod": "PUT", "body": json.dumps(body)}


def _make_match_event(event_id: str) -> dict:
    """Build an API Gateway POST /match event."""
    return {"body": json.dumps({"event_id": event_id})}


# ---------------------------------------------------------------------------
# GET /event-config — email_template tests (Req 2.1, 2.2)
# ---------------------------------------------------------------------------


class TestGetEmailTemplate:
    """Tests for GET /event-config returning email_template."""

    @mock_aws
    def test_get_returns_default_template_when_none_stored(self) -> None:
        """It should return DEFAULT_EMAIL_TEMPLATE when no custom template exists."""
        _create_tables()
        _set_event_config(_TEST_EVENT_ID, "Test Event")

        result = config_handler(_make_get_event(_TEST_EVENT_ID), None)

        assert result["statusCode"] == 200
        body = json.loads(result["body"])
        assert body["email_template"] == DEFAULT_EMAIL_TEMPLATE

    @mock_aws
    def test_get_returns_default_template_when_no_item_exists(self) -> None:
        """It should return DEFAULT_EMAIL_TEMPLATE when no config item exists at all."""
        _create_tables()

        result = config_handler(_make_get_event(_TEST_EVENT_ID), None)

        assert result["statusCode"] == 200
        body = json.loads(result["body"])
        assert body["email_template"] == DEFAULT_EMAIL_TEMPLATE

    @mock_aws
    def test_get_returns_stored_custom_template(self) -> None:
        """It should return the stored email_template when one is configured."""
        _create_tables()
        _set_event_config(_TEST_EVENT_ID, "Test Event", _CUSTOM_TEMPLATE)

        result = config_handler(_make_get_event(_TEST_EVENT_ID), None)

        assert result["statusCode"] == 200
        body = json.loads(result["body"])
        assert body["email_template"] == _CUSTOM_TEMPLATE

    @mock_aws
    def test_get_returns_default_when_template_missing_subject(self) -> None:
        """It should fall back to default when stored template has no subject."""
        _create_tables()
        _set_event_config(
            _TEST_EVENT_ID,
            "Test Event",
            {"body": "Some body"},
        )

        result = config_handler(_make_get_event(_TEST_EVENT_ID), None)

        assert result["statusCode"] == 200
        body = json.loads(result["body"])
        assert body["email_template"] == DEFAULT_EMAIL_TEMPLATE

    @mock_aws
    def test_get_returns_default_when_template_missing_body(self) -> None:
        """It should fall back to default when stored template has no body."""
        _create_tables()
        _set_event_config(
            _TEST_EVENT_ID,
            "Test Event",
            {"subject": "Some subject"},
        )

        result = config_handler(_make_get_event(_TEST_EVENT_ID), None)

        assert result["statusCode"] == 200
        body = json.loads(result["body"])
        assert body["email_template"] == DEFAULT_EMAIL_TEMPLATE

    @mock_aws
    def test_get_response_includes_template_subject_and_body_keys(self) -> None:
        """It should return email_template with both subject and body keys."""
        _create_tables()
        _set_event_config(_TEST_EVENT_ID, "Test Event", _CUSTOM_TEMPLATE)

        result = config_handler(_make_get_event(_TEST_EVENT_ID), None)

        body = json.loads(result["body"])
        template = body["email_template"]
        assert "subject" in template
        assert "body" in template


# ---------------------------------------------------------------------------
# PUT /event-config — email_template tests (Req 2.3, 2.4, 2.5, 2.6)
# ---------------------------------------------------------------------------


class TestPutEmailTemplate:
    """Tests for PUT /event-config storing/rejecting/preserving email_template."""

    @mock_aws
    def test_put_stores_valid_template_and_get_returns_it(self) -> None:
        """It should store a valid email_template on PUT and return it on GET."""
        _create_tables()

        put_result = config_handler(
            _make_put_event({
                "event_id": _TEST_EVENT_ID,
                "event_name": "Template Event",
                "email_template": _CUSTOM_TEMPLATE,
            }),
            None,
        )
        assert put_result["statusCode"] == 200

        get_result = config_handler(_make_get_event(_TEST_EVENT_ID), None)
        body = json.loads(get_result["body"])
        assert body["email_template"] == _CUSTOM_TEMPLATE

    @mock_aws
    def test_put_without_template_preserves_existing(self) -> None:
        """It should preserve existing email_template when PUT omits the field."""
        _create_tables()
        _set_event_config(_TEST_EVENT_ID, "Original", _CUSTOM_TEMPLATE)

        put_result = config_handler(
            _make_put_event({
                "event_id": _TEST_EVENT_ID,
                "event_name": "Updated Name",
            }),
            None,
        )
        assert put_result["statusCode"] == 200

        get_result = config_handler(_make_get_event(_TEST_EVENT_ID), None)
        body = json.loads(get_result["body"])
        assert body["event_name"] == "Updated Name"
        assert body["email_template"] == _CUSTOM_TEMPLATE

    @mock_aws
    def test_put_rejects_empty_subject(self) -> None:
        """It should return 400 when email_template subject is empty."""
        _create_tables()

        result = config_handler(
            _make_put_event({
                "event_id": _TEST_EVENT_ID,
                "event_name": "Test",
                "email_template": {"subject": "", "body": "Valid body"},
            }),
            None,
        )

        assert result["statusCode"] == 400
        body = json.loads(result["body"])
        assert "error" in body

    @mock_aws
    def test_put_rejects_empty_body(self) -> None:
        """It should return 400 when email_template body is empty."""
        _create_tables()

        result = config_handler(
            _make_put_event({
                "event_id": _TEST_EVENT_ID,
                "event_name": "Test",
                "email_template": {"subject": "Valid subject", "body": ""},
            }),
            None,
        )

        assert result["statusCode"] == 400
        body = json.loads(result["body"])
        assert "error" in body

    @mock_aws
    def test_put_rejects_subject_over_200_chars(self) -> None:
        """It should return 400 when email_template subject exceeds 200 chars."""
        _create_tables()

        result = config_handler(
            _make_put_event({
                "event_id": _TEST_EVENT_ID,
                "event_name": "Test",
                "email_template": {
                    "subject": "X" * 201,
                    "body": "Valid body",
                },
            }),
            None,
        )

        assert result["statusCode"] == 400
        body = json.loads(result["body"])
        assert "error" in body

    @mock_aws
    def test_put_rejects_body_over_5000_chars(self) -> None:
        """It should return 400 when email_template body exceeds 5000 chars."""
        _create_tables()

        result = config_handler(
            _make_put_event({
                "event_id": _TEST_EVENT_ID,
                "event_name": "Test",
                "email_template": {
                    "subject": "Valid subject",
                    "body": "Y" * 5001,
                },
            }),
            None,
        )

        assert result["statusCode"] == 400
        body = json.loads(result["body"])
        assert "error" in body

    @mock_aws
    def test_put_rejects_whitespace_only_subject(self) -> None:
        """It should return 400 when email_template subject is whitespace only."""
        _create_tables()

        result = config_handler(
            _make_put_event({
                "event_id": _TEST_EVENT_ID,
                "event_name": "Test",
                "email_template": {"subject": "   ", "body": "Valid body"},
            }),
            None,
        )

        assert result["statusCode"] == 400

    @mock_aws
    def test_put_accepts_subject_exactly_200_chars(self) -> None:
        """It should accept an email_template subject of exactly 200 characters."""
        _create_tables()

        result = config_handler(
            _make_put_event({
                "event_id": _TEST_EVENT_ID,
                "event_name": "Test",
                "email_template": {
                    "subject": "S" * 200,
                    "body": "Valid body",
                },
            }),
            None,
        )

        assert result["statusCode"] == 200

    @mock_aws
    def test_put_template_trims_whitespace(self) -> None:
        """It should trim whitespace from subject and body before storing."""
        _create_tables()

        config_handler(
            _make_put_event({
                "event_id": _TEST_EVENT_ID,
                "event_name": "Test",
                "email_template": {
                    "subject": "  Trimmed Subject  ",
                    "body": "  Trimmed Body  ",
                },
            }),
            None,
        )

        get_result = config_handler(_make_get_event(_TEST_EVENT_ID), None)
        body = json.loads(get_result["body"])
        assert body["email_template"]["subject"] == "Trimmed Subject"
        assert body["email_template"]["body"] == "Trimmed Body"

    @mock_aws
    def test_put_with_template_then_put_without_preserves(self) -> None:
        """It should preserve template across a PUT-with then PUT-without sequence."""
        _create_tables()

        # First PUT: set template
        config_handler(
            _make_put_event({
                "event_id": _TEST_EVENT_ID,
                "event_name": "V1",
                "email_template": _CUSTOM_TEMPLATE,
            }),
            None,
        )

        # Second PUT: update name only
        config_handler(
            _make_put_event({
                "event_id": _TEST_EVENT_ID,
                "event_name": "V2",
            }),
            None,
        )

        get_result = config_handler(_make_get_event(_TEST_EVENT_ID), None)
        body = json.loads(get_result["body"])
        assert body["event_name"] == "V2"
        assert body["email_template"] == _CUSTOM_TEMPLATE


# ---------------------------------------------------------------------------
# match_handler — email_template passthrough tests (Req 4.4)
# ---------------------------------------------------------------------------


class TestMatchHandlerEmailTemplate:
    """Tests for match_handler fetching and passing email_template."""

    @mock_aws
    def test_match_handler_passes_custom_template_to_send_emails(self) -> None:
        """It should pass the stored email_template to send_match_emails()."""
        _create_tables()
        _verify_ses()
        _set_event_config(_TEST_EVENT_ID, "Template Event", _CUSTOM_TEMPLATE)
        _insert_attendee(
            _TEST_EVENT_ID, "alice@example.com", "uuid-1", "Alice",
            ["Serverless"],
        )
        _insert_attendee(
            _TEST_EVENT_ID, "bob@example.com", "uuid-2", "Bob",
            ["Serverless"],
        )

        with patch(
            "backend.handlers.match_handler._invoke_email_sender_async",
        ) as mock_invoke:
            result = match_handler(_make_match_event(_TEST_EVENT_ID), None)

            assert result["statusCode"] == 200
            mock_invoke.assert_called_once()
            call_kwargs = mock_invoke.call_args
            assert call_kwargs.kwargs.get("email_template") == _CUSTOM_TEMPLATE

    @mock_aws
    def test_match_handler_passes_none_when_no_template_stored(self) -> None:
        """It should pass None as email_template when no custom template is stored."""
        _create_tables()
        _verify_ses()
        _set_event_config(_TEST_EVENT_ID, "No Template Event")
        _insert_attendee(
            _TEST_EVENT_ID, "alice@example.com", "uuid-1", "Alice",
            ["Serverless"],
        )
        _insert_attendee(
            _TEST_EVENT_ID, "bob@example.com", "uuid-2", "Bob",
            ["Serverless"],
        )

        with patch(
            "backend.handlers.match_handler._invoke_email_sender_async",
        ) as mock_invoke:
            result = match_handler(_make_match_event(_TEST_EVENT_ID), None)

            assert result["statusCode"] == 200
            mock_invoke.assert_called_once()
            call_kwargs = mock_invoke.call_args
            assert call_kwargs.kwargs.get("email_template") is None

    @mock_aws
    def test_match_handler_uses_defaults_when_config_fetch_fails(self) -> None:
        """It should use defaults when Event_Config_Table read fails gracefully."""
        _create_tables()
        _verify_ses()
        # No event config inserted — config fetch returns no Item
        _insert_attendee(
            _TEST_EVENT_ID, "alice@example.com", "uuid-1", "Alice",
            ["Serverless"],
        )
        _insert_attendee(
            _TEST_EVENT_ID, "bob@example.com", "uuid-2", "Bob",
            ["Serverless"],
        )

        with patch(
            "backend.handlers.match_handler._invoke_email_sender_async",
        ) as mock_invoke:
            result = match_handler(_make_match_event(_TEST_EVENT_ID), None)

            assert result["statusCode"] == 200
            mock_invoke.assert_called_once()
            call_kwargs = mock_invoke.call_args
            # No config item → email_template should be None (falls back in email_service)
            assert call_kwargs.kwargs.get("email_template") is None
