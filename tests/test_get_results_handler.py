"""Unit tests for backend.handlers.get_results_handler module.

Tests cover expected use, edge cases, and failure cases for the
GET /results Lambda handler using moto to mock DynamoDB.
Tables use composite keys: Signup_Table (event_id PK, email SK),
Match_Table (event_id PK, match_id SK).
"""

import json

import boto3
import pytest
from moto import mock_aws

from backend.handlers.get_results_handler import handler

EVENT_ID = "evt-test-001"


@pytest.fixture(autouse=True)
def _aws_env(monkeypatch):
    """Set up AWS environment variables for mock DynamoDB."""
    monkeypatch.setenv("SIGNUP_TABLE_NAME", "SignupTable")
    monkeypatch.setenv("MATCH_TABLE_NAME", "MatchTable")
    monkeypatch.setenv("AWS_DEFAULT_REGION", "us-east-1")
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "testing")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "testing")
    monkeypatch.setenv("AWS_SECURITY_TOKEN", "testing")
    monkeypatch.setenv("AWS_SESSION_TOKEN", "testing")
    monkeypatch.setenv("POWERTOOLS_LOG_LEVEL", "DEBUG")


def _create_tables() -> None:
    """Create mock SignupTable and MatchTable with composite keys."""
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


def _insert_attendee(
    event_id: str, email: str, attendee_id: str, name: str, domains: list[str],
) -> None:
    """Insert an attendee record directly into the mock SignupTable."""
    table = boto3.resource("dynamodb", region_name="us-east-1").Table(
        "SignupTable"
    )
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


def _insert_match(
    event_id: str,
    match_id: str,
    attendee_1_id: str,
    attendee_2_id: str,
    shared_domains: list[str],
) -> None:
    """Insert a match record directly into the mock MatchTable."""
    table = boto3.resource("dynamodb", region_name="us-east-1").Table(
        "MatchTable"
    )
    table.put_item(
        Item={
            "event_id": event_id,
            "match_id": match_id,
            "attendee_1_id": attendee_1_id,
            "attendee_2_id": attendee_2_id,
            "shared_domains": shared_domains,
            "created_at": "2024-01-01T00:00:00.000000",
        }
    )


def _make_event(event_id: str | None = EVENT_ID) -> dict:
    """Build an API Gateway proxy event with event_id query param."""
    if event_id is None:
        return {}
    return {"queryStringParameters": {"event_id": event_id}}


# ---------------------------------------------------------------------------
# Expected-use tests
# ---------------------------------------------------------------------------


class TestGetResultsSuccess:
    """Tests for successful GET /results flow."""

    @mock_aws
    def test_returns_200_with_empty_list_when_no_matches(self) -> None:
        """It should return 200 with an empty matches list when no matches exist."""
        _create_tables()

        result = handler(_make_event(), None)

        assert result["statusCode"] == 200
        body = json.loads(result["body"])
        assert body["matches"] == []

    @mock_aws
    def test_returns_anonymized_results_no_name_no_email(self) -> None:
        """It should return results without name or email fields."""
        _create_tables()
        _insert_attendee(
            EVENT_ID, "alice@example.com", "uuid-1", "Alice Smith",
            ["Serverless", "AI/ML"],
        )
        _insert_attendee(
            EVENT_ID, "bob@example.com", "uuid-2", "Bob Jones",
            ["Serverless", "Security"],
        )
        _insert_match(EVENT_ID, "match-1", "uuid-1", "uuid-2", ["Serverless"])

        result = handler(_make_event(), None)

        assert result["statusCode"] == 200
        body = json.loads(result["body"])
        assert len(body["matches"]) == 1

        match = body["matches"][0]
        for key in ("attendee_1", "attendee_2"):
            attendee = match[key]
            assert "name" not in attendee
            assert "email" not in attendee

    @mock_aws
    def test_avatar_data_present_in_results(self) -> None:
        """It should include initials, color, and domains in avatar data."""
        _create_tables()
        _insert_attendee(
            EVENT_ID, "alice@example.com", "uuid-1", "Alice Smith",
            ["Serverless", "AI/ML"],
        )
        _insert_attendee(
            EVENT_ID, "bob@example.com", "uuid-2", "Bob Jones",
            ["Serverless", "Security"],
        )
        _insert_match(EVENT_ID, "match-1", "uuid-1", "uuid-2", ["Serverless"])

        result = handler(_make_event(), None)
        body = json.loads(result["body"])
        match = body["matches"][0]

        a1 = match["attendee_1"]
        assert a1["attendee_id"] == "uuid-1"
        assert a1["initials"] == "AS"
        assert a1["color"].startswith("#")
        assert len(a1["color"]) == 7
        assert a1["domains"] == ["Serverless", "AI/ML"]

        a2 = match["attendee_2"]
        assert a2["attendee_id"] == "uuid-2"
        assert a2["initials"] == "BJ"
        assert a2["color"].startswith("#")
        assert len(a2["color"]) == 7
        assert a2["domains"] == ["Serverless", "Security"]

    @mock_aws
    def test_shared_domains_included_in_response(self) -> None:
        """It should include shared_domains in each match result."""
        _create_tables()
        _insert_attendee(
            EVENT_ID, "alice@example.com", "uuid-1", "Alice",
            ["Serverless", "AI/ML"],
        )
        _insert_attendee(
            EVENT_ID, "bob@example.com", "uuid-2", "Bob",
            ["Serverless", "Security"],
        )
        _insert_match(EVENT_ID, "match-1", "uuid-1", "uuid-2", ["Serverless"])

        result = handler(_make_event(), None)
        body = json.loads(result["body"])

        assert body["matches"][0]["shared_domains"] == ["Serverless"]


# ---------------------------------------------------------------------------
# Event isolation tests
# ---------------------------------------------------------------------------


class TestGetResultsEventIsolation:
    """Tests for event_id scoping and isolation."""

    @mock_aws
    def test_returns_only_matches_for_requested_event(self) -> None:
        """It should return matches only for the requested event_id."""
        _create_tables()
        # Event A data
        _insert_attendee("evt-A", "a@example.com", "uuid-a1", "Alice A", ["AI/ML"])
        _insert_attendee("evt-A", "b@example.com", "uuid-a2", "Bob A", ["AI/ML"])
        _insert_match("evt-A", "match-a1", "uuid-a1", "uuid-a2", ["AI/ML"])

        # Event B data
        _insert_attendee("evt-B", "c@example.com", "uuid-b1", "Carol B", ["Security"])
        _insert_attendee("evt-B", "d@example.com", "uuid-b2", "Dave B", ["Security"])
        _insert_match("evt-B", "match-b1", "uuid-b1", "uuid-b2", ["Security"])

        # Query event A only
        result = handler(_make_event("evt-A"), None)
        assert result["statusCode"] == 200
        body = json.loads(result["body"])
        assert len(body["matches"]) == 1
        assert body["matches"][0]["match_id"] == "match-a1"

        # Query event B only
        result_b = handler(_make_event("evt-B"), None)
        body_b = json.loads(result_b["body"])
        assert len(body_b["matches"]) == 1
        assert body_b["matches"][0]["match_id"] == "match-b1"


# ---------------------------------------------------------------------------
# Missing event_id tests
# ---------------------------------------------------------------------------


class TestGetResultsMissingEventId:
    """Tests for missing or invalid event_id parameter."""

    @mock_aws
    def test_returns_400_when_event_id_missing(self) -> None:
        """It should return 400 when no event_id query parameter is provided."""
        _create_tables()

        result = handler({}, None)

        assert result["statusCode"] == 400
        body = json.loads(result["body"])
        assert body["error"] == "event_id query parameter is required"

    @mock_aws
    def test_returns_400_when_event_id_empty(self) -> None:
        """It should return 400 when event_id is an empty string."""
        _create_tables()

        result = handler({"queryStringParameters": {"event_id": ""}}, None)

        assert result["statusCode"] == 400
        body = json.loads(result["body"])
        assert body["error"] == "event_id query parameter is required"

    @mock_aws
    def test_returns_400_when_query_params_none(self) -> None:
        """It should return 400 when queryStringParameters is None."""
        _create_tables()

        result = handler({"queryStringParameters": None}, None)

        assert result["statusCode"] == 400
        body = json.loads(result["body"])
        assert body["error"] == "event_id query parameter is required"

    @mock_aws
    def test_returns_400_when_event_id_whitespace_only(self) -> None:
        """It should return 400 when event_id is whitespace only."""
        _create_tables()

        result = handler({"queryStringParameters": {"event_id": "   "}}, None)

        assert result["statusCode"] == 400
        body = json.loads(result["body"])
        assert body["error"] == "event_id query parameter is required"


# ---------------------------------------------------------------------------
# CORS tests
# ---------------------------------------------------------------------------


class TestGetResultsCors:
    """Tests for CORS headers in GET /results."""

    @mock_aws
    def test_response_includes_cors_headers(self) -> None:
        """It should include CORS headers in the response."""
        _create_tables()

        result = handler(_make_event(), None)

        assert result["headers"]["Access-Control-Allow-Origin"] == "*"
        assert result["headers"]["Access-Control-Allow-Headers"] == "Content-Type"
        assert result["headers"]["Access-Control-Allow-Methods"] == "OPTIONS,GET"


# ---------------------------------------------------------------------------
# Failure tests
# ---------------------------------------------------------------------------


class TestGetResultsFailure:
    """Tests for error handling in GET /results."""

    @mock_aws
    def test_returns_500_on_dynamodb_error(self) -> None:
        """It should return 500 when the DynamoDB table does not exist."""
        # Do NOT create tables — query should fail
        result = handler(_make_event(), None)

        assert result["statusCode"] == 500
        body = json.loads(result["body"])
        assert body["error"] == "Internal server error"
