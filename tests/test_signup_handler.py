"""Unit tests for backend.handlers.signup_handler module.

Tests cover expected use, edge cases, and failure cases for the
POST /signup Lambda handler using moto to mock DynamoDB.
The Signup_Table uses a composite key: event_id (PK) + email (SK).
"""

import json
import os

import boto3
import pytest
from moto import mock_aws

from backend.handlers.signup_handler import handler


TEST_EVENT_ID: str = "evt-00000000-0000-0000-0000-000000000001"


@pytest.fixture(autouse=True)
def _aws_env(monkeypatch):
    """Set up AWS environment variables and mock DynamoDB table."""
    monkeypatch.setenv("SIGNUP_TABLE_NAME", "SignupTable")
    monkeypatch.setenv("EVENT_CONFIG_TABLE_NAME", "EventConfigTable")
    monkeypatch.setenv("AWS_DEFAULT_REGION", "us-east-1")
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "testing")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "testing")
    monkeypatch.setenv("AWS_SECURITY_TOKEN", "testing")
    monkeypatch.setenv("AWS_SESSION_TOKEN", "testing")
    monkeypatch.setenv("POWERTOOLS_LOG_LEVEL", "DEBUG")


def _create_table() -> None:
    """Create the mock SignupTable and EventConfigTable."""
    dynamodb = boto3.resource("dynamodb", region_name="us-east-1")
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
        TableName="EventConfigTable",
        KeySchema=[
            {"AttributeName": "event_id", "KeyType": "HASH"},
        ],
        AttributeDefinitions=[
            {"AttributeName": "event_id", "AttributeType": "S"},
        ],
        BillingMode="PAY_PER_REQUEST",
    )


def _make_event(body: dict | str | None = None) -> dict:
    """Build a minimal API Gateway proxy event.

    Args:
        body: Request body — dict is JSON-serialized, str/None passed as-is.

    Returns:
        dict: API Gateway proxy event.
    """
    if isinstance(body, dict):
        body = json.dumps(body)
    return {"body": body}


VALID_SIGNUP: dict = {
    "event_id": TEST_EVENT_ID,
    "name": "Alice Smith",
    "email": "alice@example.com",
    "domains": ["Serverless", "AI/ML"],
}


# ---------------------------------------------------------------------------
# Expected-use tests
# ---------------------------------------------------------------------------


class TestSignupHandlerSuccess:
    """Tests for successful signup flow."""

    @mock_aws
    def test_valid_signup_returns_201(self) -> None:
        """It should return 201 with attendee_id for valid signup."""
        _create_table()
        event = _make_event(VALID_SIGNUP)

        result = handler(event, None)

        assert result["statusCode"] == 201
        body = json.loads(result["body"])
        assert body["message"] == "Signup successful"
        assert "attendee_id" in body

    @mock_aws
    def test_valid_signup_stores_record_in_dynamodb(self) -> None:
        """It should persist the attendee record with event_id in the SignupTable."""
        _create_table()
        event = _make_event(VALID_SIGNUP)

        handler(event, None)

        table = boto3.resource("dynamodb", region_name="us-east-1").Table(
            "SignupTable"
        )
        resp = table.get_item(
            Key={"event_id": TEST_EVENT_ID, "email": "alice@example.com"},
        )
        item = resp["Item"]
        assert item["event_id"] == TEST_EVENT_ID
        assert item["name"] == "Alice Smith"
        assert item["domains"] == ["Serverless", "AI/ML"]
        assert "attendee_id" in item
        assert "created_at" in item

    @mock_aws
    def test_response_includes_cors_headers(self) -> None:
        """It should include CORS headers in the response."""
        _create_table()
        event = _make_event(VALID_SIGNUP)

        result = handler(event, None)

        assert result["headers"]["Access-Control-Allow-Origin"] == "*"
        assert result["headers"]["Access-Control-Allow-Headers"] == "Content-Type"
        assert result["headers"]["Access-Control-Allow-Methods"] == "OPTIONS,POST"

    @mock_aws
    def test_same_email_different_events_both_succeed(self) -> None:
        """It should allow the same email to sign up for different events."""
        _create_table()
        event_1 = _make_event(VALID_SIGNUP)
        result_1 = handler(event_1, None)
        assert result_1["statusCode"] == 201

        other_event_signup = {
            **VALID_SIGNUP,
            "event_id": "evt-00000000-0000-0000-0000-000000000002",
        }
        event_2 = _make_event(other_event_signup)
        result_2 = handler(event_2, None)
        assert result_2["statusCode"] == 201


# ---------------------------------------------------------------------------
# event_id validation tests (400)
# ---------------------------------------------------------------------------


class TestSignupHandlerEventIdValidation:
    """Tests for event_id validation returning 400."""

    @mock_aws
    def test_missing_event_id_returns_400(self) -> None:
        """It should return 400 when event_id is missing from body."""
        _create_table()
        data = {
            "name": "Alice Smith",
            "email": "alice@example.com",
            "domains": ["Serverless", "AI/ML"],
        }
        event = _make_event(data)

        result = handler(event, None)

        assert result["statusCode"] == 400
        body = json.loads(result["body"])
        assert "event_id" in body["error"]

    @mock_aws
    def test_non_string_event_id_returns_400(self) -> None:
        """It should return 400 when event_id is not a string."""
        _create_table()
        data = {**VALID_SIGNUP, "event_id": 12345}
        event = _make_event(data)

        result = handler(event, None)

        assert result["statusCode"] == 400
        body = json.loads(result["body"])
        assert "event_id" in body["error"]

    @mock_aws
    def test_empty_string_event_id_returns_400(self) -> None:
        """It should return 400 when event_id is an empty string."""
        _create_table()
        data = {**VALID_SIGNUP, "event_id": ""}
        event = _make_event(data)

        result = handler(event, None)

        assert result["statusCode"] == 400
        body = json.loads(result["body"])
        assert "event_id" in body["error"]


# ---------------------------------------------------------------------------
# Validation error tests (400)
# ---------------------------------------------------------------------------


class TestSignupHandlerValidation:
    """Tests for input validation returning 400."""

    @mock_aws
    def test_empty_body_returns_400(self) -> None:
        """It should return 400 for an empty JSON body (missing event_id)."""
        _create_table()
        event = _make_event({})

        result = handler(event, None)

        assert result["statusCode"] == 400

    @mock_aws
    def test_malformed_json_returns_400(self) -> None:
        """It should return 400 for non-JSON body."""
        _create_table()
        event = _make_event("not-json{{{")

        result = handler(event, None)

        assert result["statusCode"] == 400
        body = json.loads(result["body"])
        assert body["error"] == "Invalid request body"

    @mock_aws
    def test_null_body_returns_400(self) -> None:
        """It should return 400 when body is None."""
        _create_table()
        event = _make_event(None)

        result = handler(event, None)

        assert result["statusCode"] == 400

    @mock_aws
    def test_empty_name_returns_400(self) -> None:
        """It should return 400 when name is empty."""
        _create_table()
        data = {**VALID_SIGNUP, "name": ""}
        event = _make_event(data)

        result = handler(event, None)

        assert result["statusCode"] == 400

    @mock_aws
    def test_invalid_email_returns_400(self) -> None:
        """It should return 400 for invalid email format."""
        _create_table()
        data = {**VALID_SIGNUP, "email": "not-an-email"}
        event = _make_event(data)

        result = handler(event, None)

        assert result["statusCode"] == 400

    @mock_aws
    def test_fewer_than_2_domains_returns_400(self) -> None:
        """It should return 400 when fewer than 2 domains selected."""
        _create_table()
        data = {**VALID_SIGNUP, "domains": ["Serverless"]}
        event = _make_event(data)

        result = handler(event, None)

        assert result["statusCode"] == 400


# ---------------------------------------------------------------------------
# Duplicate email tests (409)
# ---------------------------------------------------------------------------


class TestSignupHandlerDuplicate:
    """Tests for duplicate email within the same event returning 409."""

    @mock_aws
    def test_duplicate_email_returns_409(self) -> None:
        """It should return 409 when email already exists for this event."""
        _create_table()
        event = _make_event(VALID_SIGNUP)

        first = handler(event, None)
        assert first["statusCode"] == 201

        second = handler(event, None)
        assert second["statusCode"] == 409
        body = json.loads(second["body"])
        assert body["error"] == "Email already registered"

    @mock_aws
    def test_duplicate_does_not_overwrite_original(self) -> None:
        """It should not overwrite the original record on duplicate."""
        _create_table()
        event = _make_event(VALID_SIGNUP)

        first_result = handler(event, None)
        first_id = json.loads(first_result["body"])["attendee_id"]

        handler(event, None)

        table = boto3.resource("dynamodb", region_name="us-east-1").Table(
            "SignupTable"
        )
        resp = table.get_item(
            Key={"event_id": TEST_EVENT_ID, "email": "alice@example.com"},
        )
        assert resp["Item"]["attendee_id"] == first_id


# ---------------------------------------------------------------------------
# Event-specific domain validation tests
# ---------------------------------------------------------------------------


def _store_event_config(event_id: str, domains: list[dict[str, str]]) -> None:
    """Store a domain configuration in the mock EventConfigTable.

    Args:
        event_id: The event identifier.
        domains: List of domain dicts with ``name`` and ``emoji`` keys.
    """
    table = boto3.resource("dynamodb", region_name="us-east-1").Table(
        "EventConfigTable"
    )
    table.put_item(Item={"event_id": event_id, "domains": domains})


class TestSignupHandlerEventDomains:
    """Tests for signup validation against event-specific domains."""

    @mock_aws
    def test_signup_with_custom_event_domains_succeeds(self) -> None:
        """It should return 201 when domains match the event's custom list."""
        _create_table()
        custom_domains = [
            {"name": "TopicA", "emoji": "🎯"},
            {"name": "TopicB", "emoji": "🔥"},
            {"name": "TopicC", "emoji": ""},
        ]
        _store_event_config(TEST_EVENT_ID, custom_domains)

        data = {
            "event_id": TEST_EVENT_ID,
            "name": "Bob Jones",
            "email": "bob@example.com",
            "domains": ["TopicA", "TopicB"],
        }
        result = handler(_make_event(data), None)

        assert result["statusCode"] == 201

    @mock_aws
    def test_signup_with_invalid_domain_for_event_returns_400(self) -> None:
        """It should return 400 when a submitted domain is not in the event's list."""
        _create_table()
        custom_domains = [
            {"name": "TopicA", "emoji": "🎯"},
            {"name": "TopicB", "emoji": "🔥"},
        ]
        _store_event_config(TEST_EVENT_ID, custom_domains)

        data = {
            "event_id": TEST_EVENT_ID,
            "name": "Bob Jones",
            "email": "bob@example.com",
            "domains": ["TopicA", "Serverless"],
        }
        result = handler(_make_event(data), None)

        assert result["statusCode"] == 400
        body = json.loads(result["body"])
        assert "Serverless" in body["error"]

    @mock_aws
    def test_signup_falls_back_to_defaults_when_no_custom_domains(self) -> None:
        """It should use default domains when event has no custom domains configured."""
        _create_table()
        # Store event config without domains attribute
        table = boto3.resource("dynamodb", region_name="us-east-1").Table(
            "EventConfigTable"
        )
        table.put_item(Item={"event_id": TEST_EVENT_ID, "event_name": "Test Event"})

        # Use default domains — should succeed
        result = handler(_make_event(VALID_SIGNUP), None)

        assert result["statusCode"] == 201

    @mock_aws
    def test_signup_falls_back_to_defaults_when_event_not_found(self) -> None:
        """It should use default domains when event_id is not in config table."""
        _create_table()
        # Don't store any config for this event

        result = handler(_make_event(VALID_SIGNUP), None)

        assert result["statusCode"] == 201
