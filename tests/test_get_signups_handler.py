"""Unit tests for backend.handlers.get_signups_handler module.

Tests cover expected use, edge cases, and failure cases for the
GET /signups Lambda handler using moto to mock DynamoDB.
The Signup_Table uses a composite key: event_id (PK) + email (SK).
"""

import json

import boto3
import pytest
from moto import mock_aws

from backend.handlers.get_signups_handler import handler


@pytest.fixture(autouse=True)
def _aws_env(monkeypatch):
    """Set up AWS environment variables for mock DynamoDB."""
    monkeypatch.setenv("SIGNUP_TABLE_NAME", "SignupTable")
    monkeypatch.setenv("AWS_DEFAULT_REGION", "us-east-1")
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "testing")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "testing")
    monkeypatch.setenv("AWS_SECURITY_TOKEN", "testing")
    monkeypatch.setenv("AWS_SESSION_TOKEN", "testing")
    monkeypatch.setenv("POWERTOOLS_LOG_LEVEL", "DEBUG")


def _create_table() -> None:
    """Create the mock SignupTable with composite key (event_id PK, email SK)."""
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


def _insert_attendee(
    event_id: str, email: str, attendee_id: str, name: str, domains: list[str],
) -> None:
    """Insert an attendee record directly into the mock table."""
    table = boto3.resource("dynamodb", region_name="us-east-1").Table("SignupTable")
    table.put_item(
        Item={
            "event_id": event_id,
            "email": email,
            "attendee_id": attendee_id,
            "name": name,
            "domains": domains,
            "created_at": "2024-01-01T00:00:00.000000",
        }
    )


def _make_event(event_id: str | None = None) -> dict:
    """Build an API Gateway proxy event with optional event_id query param."""
    if event_id is None:
        return {}
    return {"queryStringParameters": {"event_id": event_id}}


# ---------------------------------------------------------------------------
# Expected-use tests
# ---------------------------------------------------------------------------


class TestGetSignupsSuccess:
    """Tests for successful GET /signups flow."""

    @mock_aws
    def test_empty_table_returns_200_with_empty_list(self) -> None:
        """It should return 200 with an empty attendees list when no signups exist for the event."""
        _create_table()

        result = handler(_make_event("evt-1"), None)

        assert result["statusCode"] == 200
        body = json.loads(result["body"])
        assert body["attendees"] == []

    @mock_aws
    def test_returns_attendees_without_email(self) -> None:
        """It should return attendee records excluding the email field."""
        _create_table()
        _insert_attendee(
            event_id="evt-1",
            email="alice@example.com",
            attendee_id="uuid-1",
            name="Alice Smith",
            domains=["Serverless", "AI/ML"],
        )

        result = handler(_make_event("evt-1"), None)

        assert result["statusCode"] == 200
        body = json.loads(result["body"])
        attendees = body["attendees"]
        assert len(attendees) == 1
        attendee = attendees[0]
        assert attendee["attendee_id"] == "uuid-1"
        assert attendee["name"] == "Alice Smith"
        assert attendee["domains"] == ["Serverless", "AI/ML"]
        assert "email" not in attendee

    @mock_aws
    def test_returns_multiple_attendees(self) -> None:
        """It should return all attendees for the given event."""
        _create_table()
        _insert_attendee("evt-1", "a@example.com", "uuid-1", "Alice", ["Serverless", "AI/ML"])
        _insert_attendee("evt-1", "b@example.com", "uuid-2", "Bob", ["Security", "DevOps/CI-CD"])

        result = handler(_make_event("evt-1"), None)

        assert result["statusCode"] == 200
        body = json.loads(result["body"])
        assert len(body["attendees"]) == 2
        ids = {a["attendee_id"] for a in body["attendees"]}
        assert ids == {"uuid-1", "uuid-2"}

    @mock_aws
    def test_response_includes_cors_headers(self) -> None:
        """It should include CORS headers in the response."""
        _create_table()

        result = handler(_make_event("evt-1"), None)

        assert result["headers"]["Access-Control-Allow-Origin"] == "*"
        assert result["headers"]["Access-Control-Allow-Headers"] == "Content-Type"
        assert result["headers"]["Access-Control-Allow-Methods"] == "OPTIONS,GET"


# ---------------------------------------------------------------------------
# Missing event_id tests
# ---------------------------------------------------------------------------


class TestGetSignupsMissingEventId:
    """Tests for missing or empty event_id query parameter."""

    @mock_aws
    def test_missing_query_params_returns_400(self) -> None:
        """It should return 400 when queryStringParameters is absent."""
        _create_table()

        result = handler({}, None)

        assert result["statusCode"] == 400
        body = json.loads(result["body"])
        assert "event_id" in body["error"]

    @mock_aws
    def test_null_query_params_returns_400(self) -> None:
        """It should return 400 when queryStringParameters is None."""
        _create_table()

        result = handler({"queryStringParameters": None}, None)

        assert result["statusCode"] == 400
        body = json.loads(result["body"])
        assert "event_id" in body["error"]

    @mock_aws
    def test_empty_event_id_returns_400(self) -> None:
        """It should return 400 when event_id is an empty string."""
        _create_table()

        result = handler(_make_event(""), None)

        assert result["statusCode"] == 400
        body = json.loads(result["body"])
        assert "event_id" in body["error"]

    @mock_aws
    def test_whitespace_event_id_returns_400(self) -> None:
        """It should return 400 when event_id is whitespace only."""
        _create_table()

        result = handler(_make_event("   "), None)

        assert result["statusCode"] == 400
        body = json.loads(result["body"])
        assert "event_id" in body["error"]


# ---------------------------------------------------------------------------
# Event isolation tests
# ---------------------------------------------------------------------------


class TestGetSignupsEventIsolation:
    """Tests verifying that signups from different events are isolated."""

    @mock_aws
    def test_only_returns_signups_for_requested_event(self) -> None:
        """It should return only attendees belonging to the requested event_id."""
        _create_table()
        _insert_attendee("evt-1", "a@example.com", "uuid-1", "Alice", ["Serverless"])
        _insert_attendee("evt-2", "b@example.com", "uuid-2", "Bob", ["Security"])
        _insert_attendee("evt-1", "c@example.com", "uuid-3", "Carol", ["AI/ML"])

        result = handler(_make_event("evt-1"), None)

        assert result["statusCode"] == 200
        body = json.loads(result["body"])
        assert len(body["attendees"]) == 2
        ids = {a["attendee_id"] for a in body["attendees"]}
        assert ids == {"uuid-1", "uuid-3"}

    @mock_aws
    def test_other_event_returns_its_own_signups(self) -> None:
        """It should return only the single attendee for evt-2."""
        _create_table()
        _insert_attendee("evt-1", "a@example.com", "uuid-1", "Alice", ["Serverless"])
        _insert_attendee("evt-2", "b@example.com", "uuid-2", "Bob", ["Security"])

        result = handler(_make_event("evt-2"), None)

        assert result["statusCode"] == 200
        body = json.loads(result["body"])
        assert len(body["attendees"]) == 1
        assert body["attendees"][0]["attendee_id"] == "uuid-2"


# ---------------------------------------------------------------------------
# Failure tests
# ---------------------------------------------------------------------------


class TestGetSignupsFailure:
    """Tests for error handling in GET /signups."""

    @mock_aws
    def test_missing_table_returns_500(self) -> None:
        """It should return 500 when the DynamoDB table does not exist."""
        # Do NOT create the table — query should fail
        result = handler(_make_event("evt-1"), None)

        assert result["statusCode"] == 500
        body = json.loads(result["body"])
        assert body["error"] == "Internal server error"
