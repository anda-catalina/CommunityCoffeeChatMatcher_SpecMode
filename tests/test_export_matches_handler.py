"""Unit tests for backend.handlers.export_matches_handler module.

Tests cover expected use, edge cases (no matches, missing attendee),
failure cases, and multi-tenancy (event_id scoping) for the
GET /export-matches Lambda handler using moto to mock DynamoDB.
"""

import json

import boto3
import pytest
from moto import mock_aws

from backend.handlers.export_matches_handler import handler

EVENT_ID = "evt-test-001"


@pytest.fixture(autouse=True)
def _aws_env(monkeypatch):
    """Set up AWS environment variables for mock DynamoDB."""
    monkeypatch.setenv("SIGNUP_TABLE_NAME", "SignupTable")
    monkeypatch.setenv("MATCH_TABLE_NAME", "MatchTable")
    monkeypatch.setenv("EVENT_CONFIG_TABLE_NAME", "EventConfigTable")
    monkeypatch.setenv("AWS_DEFAULT_REGION", "us-east-1")
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "testing")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "testing")
    monkeypatch.setenv("AWS_SECURITY_TOKEN", "testing")
    monkeypatch.setenv("AWS_SESSION_TOKEN", "testing")
    monkeypatch.setenv("POWERTOOLS_LOG_LEVEL", "DEBUG")


def _create_tables() -> None:
    """Create mock tables with composite key schemas."""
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
    dynamodb.create_table(
        TableName="EventConfigTable",
        KeySchema=[{"AttributeName": "event_id", "KeyType": "HASH"}],
        AttributeDefinitions=[
            {"AttributeName": "event_id", "AttributeType": "S"},
        ],
        BillingMode="PAY_PER_REQUEST",
    )


def _insert_attendee(
    event_id: str, email: str, attendee_id: str, name: str, domains: list[str],
) -> None:
    """Insert an attendee record into the mock SignupTable."""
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


def _insert_match(
    event_id: str,
    match_id: str,
    attendee_1_id: str,
    attendee_2_id: str,
    shared_domains: list[str],
) -> None:
    """Insert a match record into the mock MatchTable."""
    table = boto3.resource("dynamodb", region_name="us-east-1").Table("MatchTable")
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


def _set_event_config(event_id: str, event_name: str) -> None:
    """Set the event name in the mock EventConfigTable."""
    table = boto3.resource("dynamodb", region_name="us-east-1").Table("EventConfigTable")
    table.put_item(
        Item={
            "event_id": event_id,
            "event_name": event_name,
        }
    )


def _make_event(event_id: str | None = EVENT_ID) -> dict:
    """Build an API Gateway proxy event with event_id query param."""
    params = {}
    if event_id is not None:
        params["event_id"] = event_id
    return {"queryStringParameters": params if params else None}


# ---------------------------------------------------------------------------
# Expected-use tests
# ---------------------------------------------------------------------------


class TestExportMatchesSuccess:
    """Tests for successful GET /export-matches flow."""

    @mock_aws
    def test_returns_matches_with_full_attendee_details(self) -> None:
        """It should return match records with attendee names and emails."""
        _create_tables()
        _set_event_config(EVENT_ID, "AWS Summit Paris")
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
        assert body["event_name"] == "AWS Summit Paris"
        assert len(body["matches"]) == 1

        match = body["matches"][0]
        assert match["match_id"] == "match-1"
        assert match["attendee_1_name"] == "Alice Smith"
        assert match["attendee_1_email"] == "alice@example.com"
        assert match["attendee_2_name"] == "Bob Jones"
        assert match["attendee_2_email"] == "bob@example.com"
        assert match["shared_domains"] == ["Serverless"]

    @mock_aws
    def test_returns_multiple_matches(self) -> None:
        """It should return all match records when multiple exist."""
        _create_tables()
        _set_event_config(EVENT_ID, "re:Invent 2025")
        _insert_attendee(EVENT_ID, "a@test.com", "id-1", "Alice", ["Serverless", "AI/ML"])
        _insert_attendee(EVENT_ID, "b@test.com", "id-2", "Bob", ["Serverless", "Security"])
        _insert_attendee(EVENT_ID, "c@test.com", "id-3", "Carol", ["AI/ML", "Security"])
        _insert_match(EVENT_ID, "m-1", "id-1", "id-2", ["Serverless"])
        _insert_match(EVENT_ID, "m-2", "id-1", "id-3", ["AI/ML"])

        result = handler(_make_event(), None)

        assert result["statusCode"] == 200
        body = json.loads(result["body"])
        assert body["event_name"] == "re:Invent 2025"
        assert len(body["matches"]) == 2

    @mock_aws
    def test_response_includes_cors_headers(self) -> None:
        """It should include CORS headers in the response."""
        _create_tables()

        result = handler(_make_event(), None)

        assert result["headers"]["Access-Control-Allow-Origin"] == "*"
        assert result["headers"]["Access-Control-Allow-Headers"] == "Content-Type"
        assert result["headers"]["Access-Control-Allow-Methods"] == "OPTIONS,GET"


# ---------------------------------------------------------------------------
# Edge-case tests
# ---------------------------------------------------------------------------


class TestExportMatchesEdgeCases:
    """Tests for edge cases in GET /export-matches."""

    @mock_aws
    def test_returns_empty_matches_when_no_matches_exist(self) -> None:
        """It should return 200 with empty matches array when no matches exist."""
        _create_tables()

        result = handler(_make_event(), None)

        assert result["statusCode"] == 200
        body = json.loads(result["body"])
        assert body["matches"] == []
        assert body["event_name"] == "Anda's Coffee Chat Matcher"

    @mock_aws
    def test_uses_default_event_name_when_config_missing(self) -> None:
        """It should use default event name when Event_Config_Table has no entry."""
        _create_tables()
        _insert_attendee(EVENT_ID, "a@test.com", "id-1", "Alice", ["Serverless", "AI/ML"])
        _insert_attendee(EVENT_ID, "b@test.com", "id-2", "Bob", ["Serverless", "Security"])
        _insert_match(EVENT_ID, "m-1", "id-1", "id-2", ["Serverless"])

        result = handler(_make_event(), None)

        assert result["statusCode"] == 200
        body = json.loads(result["body"])
        assert body["event_name"] == "Anda's Coffee Chat Matcher"

    @mock_aws
    def test_handles_missing_attendee_record(self) -> None:
        """It should use 'Unknown' name and empty email for missing attendees."""
        _create_tables()
        _set_event_config(EVENT_ID, "Test Event")
        _insert_attendee(
            EVENT_ID, "alice@example.com", "uuid-1", "Alice Smith",
            ["Serverless", "AI/ML"],
        )
        _insert_match(EVENT_ID, "match-1", "uuid-1", "uuid-missing", ["Serverless"])

        result = handler(_make_event(), None)

        assert result["statusCode"] == 200
        body = json.loads(result["body"])
        assert len(body["matches"]) == 1

        match = body["matches"][0]
        assert match["attendee_1_name"] == "Alice Smith"
        assert match["attendee_1_email"] == "alice@example.com"
        assert match["attendee_2_name"] == "Unknown"
        assert match["attendee_2_email"] == ""

    @mock_aws
    def test_handles_both_attendees_missing(self) -> None:
        """It should use 'Unknown' and empty email when both attendees are missing."""
        _create_tables()
        _insert_match(EVENT_ID, "match-1", "missing-1", "missing-2", ["AI/ML"])

        result = handler(_make_event(), None)

        assert result["statusCode"] == 200
        body = json.loads(result["body"])
        match = body["matches"][0]
        assert match["attendee_1_name"] == "Unknown"
        assert match["attendee_1_email"] == ""
        assert match["attendee_2_name"] == "Unknown"
        assert match["attendee_2_email"] == ""


# ---------------------------------------------------------------------------
# Missing event_id tests
# ---------------------------------------------------------------------------


class TestExportMatchesMissingEventId:
    """Tests for missing or invalid event_id parameter."""

    @mock_aws
    def test_returns_400_when_event_id_missing(self) -> None:
        """It should return 400 when no event_id query parameter is provided."""
        _create_tables()

        result = handler({"queryStringParameters": None}, None)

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
    def test_returns_400_when_event_id_whitespace(self) -> None:
        """It should return 400 when event_id is whitespace only."""
        _create_tables()

        result = handler({"queryStringParameters": {"event_id": "   "}}, None)

        assert result["statusCode"] == 400
        body = json.loads(result["body"])
        assert body["error"] == "event_id query parameter is required"

    @mock_aws
    def test_returns_400_when_query_params_absent(self) -> None:
        """It should return 400 when queryStringParameters key is missing."""
        _create_tables()

        result = handler({}, None)

        assert result["statusCode"] == 400
        body = json.loads(result["body"])
        assert body["error"] == "event_id query parameter is required"


# ---------------------------------------------------------------------------
# Event isolation tests
# ---------------------------------------------------------------------------


class TestExportMatchesEventIsolation:
    """Tests verifying data isolation between events."""

    @mock_aws
    def test_only_returns_matches_for_requested_event(self) -> None:
        """It should return matches only for the specified event_id."""
        _create_tables()
        event_a = "evt-aaa"
        event_b = "evt-bbb"

        _set_event_config(event_a, "Event A")
        _set_event_config(event_b, "Event B")
        _insert_attendee(event_a, "a@test.com", "id-a1", "Alice", ["Serverless"])
        _insert_attendee(event_a, "b@test.com", "id-a2", "Bob", ["Serverless"])
        _insert_attendee(event_b, "c@test.com", "id-b1", "Carol", ["AI/ML"])
        _insert_attendee(event_b, "d@test.com", "id-b2", "Dave", ["AI/ML"])
        _insert_match(event_a, "m-a1", "id-a1", "id-a2", ["Serverless"])
        _insert_match(event_b, "m-b1", "id-b1", "id-b2", ["AI/ML"])

        result_a = handler(_make_event(event_a), None)
        result_b = handler(_make_event(event_b), None)

        body_a = json.loads(result_a["body"])
        body_b = json.loads(result_b["body"])

        assert body_a["event_name"] == "Event A"
        assert len(body_a["matches"]) == 1
        assert body_a["matches"][0]["match_id"] == "m-a1"

        assert body_b["event_name"] == "Event B"
        assert len(body_b["matches"]) == 1
        assert body_b["matches"][0]["match_id"] == "m-b1"


# ---------------------------------------------------------------------------
# Failure tests
# ---------------------------------------------------------------------------


class TestExportMatchesFailure:
    """Tests for error handling in GET /export-matches."""

    @mock_aws
    def test_returns_500_when_match_table_missing(self) -> None:
        """It should return 500 when the Match_Table does not exist."""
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
            KeySchema=[{"AttributeName": "event_id", "KeyType": "HASH"}],
            AttributeDefinitions=[
                {"AttributeName": "event_id", "AttributeType": "S"},
            ],
            BillingMode="PAY_PER_REQUEST",
        )

        result = handler(_make_event(), None)

        assert result["statusCode"] == 500
        body = json.loads(result["body"])
        assert body["error"] == "Internal server error"

    @mock_aws
    def test_returns_500_when_signup_table_missing(self) -> None:
        """It should return 500 when the Signup_Table does not exist."""
        dynamodb = boto3.resource("dynamodb", region_name="us-east-1")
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
        dynamodb.create_table(
            TableName="EventConfigTable",
            KeySchema=[{"AttributeName": "event_id", "KeyType": "HASH"}],
            AttributeDefinitions=[
                {"AttributeName": "event_id", "AttributeType": "S"},
            ],
            BillingMode="PAY_PER_REQUEST",
        )
        # Insert a match so the handler proceeds past match query to signup query
        table = dynamodb.Table("MatchTable")
        table.put_item(
            Item={
                "event_id": EVENT_ID,
                "match_id": "m-1",
                "attendee_1_id": "id-1",
                "attendee_2_id": "id-2",
                "shared_domains": ["Serverless"],
            }
        )

        result = handler(_make_event(), None)

        assert result["statusCode"] == 500
        body = json.loads(result["body"])
        assert body["error"] == "Internal server error"
