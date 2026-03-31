"""Unit tests for backend.handlers.reset_handler module.

Tests cover expected use (successful reset with matches and signups),
edge cases (empty tables, missing event_id), and failure cases (archive
failure returns 500 and leaves data intact) using moto to mock DynamoDB.
All tables use composite key schemas (event_id scoping).
"""

import json

import boto3
import pytest
from moto import mock_aws

from backend.handlers.reset_handler import handler

TEST_EVENT_ID = "evt-test-001"
OTHER_EVENT_ID = "evt-other-002"


@pytest.fixture(autouse=True)
def _aws_env(monkeypatch):
    """Set up AWS environment variables for mock DynamoDB."""
    monkeypatch.setenv("SIGNUP_TABLE_NAME", "SignupTable")
    monkeypatch.setenv("MATCH_TABLE_NAME", "MatchTable")
    monkeypatch.setenv("MATCH_HISTORY_TABLE_NAME", "MatchHistoryTable")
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
        TableName="MatchHistoryTable",
        KeySchema=[
            {"AttributeName": "event_name", "KeyType": "HASH"},
            {"AttributeName": "timestamp", "KeyType": "RANGE"},
        ],
        AttributeDefinitions=[
            {"AttributeName": "event_name", "AttributeType": "S"},
            {"AttributeName": "timestamp", "AttributeType": "S"},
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
            "status": "active",
        }
    )


def _scan_table(table_name: str) -> list[dict]:
    """Scan a mock DynamoDB table and return all items."""
    table = boto3.resource("dynamodb", region_name="us-east-1").Table(table_name)
    return table.scan().get("Items", [])


def _build_event(event_id: str, archive: bool = True) -> dict:
    """Build an API Gateway proxy event with event_id in the body."""
    body: dict = {"event_id": event_id}
    if not archive:
        body["archive"] = False
    return {"body": json.dumps(body)}


# ---------------------------------------------------------------------------
# Expected-use tests
# ---------------------------------------------------------------------------


class TestResetSuccess:
    """Tests for successful POST /reset flow."""

    @mock_aws
    def test_successful_reset_with_matches_and_signups(self) -> None:
        """It should archive matches, clear tables, and return counts."""
        _create_tables()
        _set_event_config(TEST_EVENT_ID, "AWS Summit Paris")
        _insert_attendee(
            TEST_EVENT_ID, "alice@example.com", "uuid-1", "Alice Smith",
            ["Serverless", "AI/ML"],
        )
        _insert_attendee(
            TEST_EVENT_ID, "bob@example.com", "uuid-2", "Bob Jones",
            ["Serverless", "Security"],
        )
        _insert_match(TEST_EVENT_ID, "match-1", "uuid-1", "uuid-2", ["Serverless"])

        result = handler(_build_event(TEST_EVENT_ID), None)

        assert result["statusCode"] == 200
        body = json.loads(result["body"])
        assert body["message"] == "Reset complete"
        assert body["archived_matches"] == 1
        assert body["deleted_signups"] == 2
        assert body["deleted_matches"] == 1

        # Verify tables are cleared for this event
        signups = [s for s in _scan_table("SignupTable") if s["event_id"] == TEST_EVENT_ID]
        matches = [m for m in _scan_table("MatchTable") if m["event_id"] == TEST_EVENT_ID]
        assert signups == []
        assert matches == []

        # Verify archive contains the match with attendee details
        history_items = _scan_table("MatchHistoryTable")
        assert len(history_items) == 1
        record = history_items[0]
        assert record["event_name"] == "AWS Summit Paris"
        assert record["match_id"] == "match-1"
        assert record["attendee_1_name"] == "Alice Smith"
        assert record["attendee_1_email"] == "alice@example.com"
        assert record["attendee_2_name"] == "Bob Jones"
        assert record["attendee_2_email"] == "bob@example.com"
        assert record["shared_domains"] == ["Serverless"]
        # Sort key should be timestamp#match_id
        assert "#match-1" in record["timestamp"]

    @mock_aws
    def test_reset_with_multiple_matches(self) -> None:
        """It should archive all matches and clear all records for the event."""
        _create_tables()
        _set_event_config(TEST_EVENT_ID, "re:Invent 2025")
        _insert_attendee(TEST_EVENT_ID, "a@test.com", "id-1", "Alice", ["Serverless", "AI/ML"])
        _insert_attendee(TEST_EVENT_ID, "b@test.com", "id-2", "Bob", ["Serverless", "Security"])
        _insert_attendee(TEST_EVENT_ID, "c@test.com", "id-3", "Carol", ["AI/ML", "Security"])
        _insert_match(TEST_EVENT_ID, "m-1", "id-1", "id-2", ["Serverless"])
        _insert_match(TEST_EVENT_ID, "m-2", "id-1", "id-3", ["AI/ML"])

        result = handler(_build_event(TEST_EVENT_ID), None)

        assert result["statusCode"] == 200
        body = json.loads(result["body"])
        assert body["archived_matches"] == 2
        assert body["deleted_signups"] == 3
        assert body["deleted_matches"] == 2

        signups = [s for s in _scan_table("SignupTable") if s["event_id"] == TEST_EVENT_ID]
        matches = [m for m in _scan_table("MatchTable") if m["event_id"] == TEST_EVENT_ID]
        assert signups == []
        assert matches == []
        assert len(_scan_table("MatchHistoryTable")) == 2

    @mock_aws
    def test_response_includes_cors_headers(self) -> None:
        """It should include CORS headers in the response."""
        _create_tables()

        result = handler(_build_event(TEST_EVENT_ID), None)

        assert result["headers"]["Access-Control-Allow-Origin"] == "*"
        assert result["headers"]["Access-Control-Allow-Headers"] == "Content-Type"
        assert result["headers"]["Access-Control-Allow-Methods"] == "OPTIONS,POST"

    @mock_aws
    def test_uses_default_event_name_when_config_missing(self) -> None:
        """It should use default event name when Event_Config_Table has no entry."""
        _create_tables()
        _insert_attendee(TEST_EVENT_ID, "a@test.com", "id-1", "Alice", ["Serverless", "AI/ML"])
        _insert_attendee(TEST_EVENT_ID, "b@test.com", "id-2", "Bob", ["Serverless", "Security"])
        _insert_match(TEST_EVENT_ID, "m-1", "id-1", "id-2", ["Serverless"])

        result = handler(_build_event(TEST_EVENT_ID), None)

        assert result["statusCode"] == 200
        history_items = _scan_table("MatchHistoryTable")
        assert len(history_items) == 1
        assert history_items[0]["event_name"] == "Anda's Coffee Chat Matcher"



# ---------------------------------------------------------------------------
# Edge-case tests
# ---------------------------------------------------------------------------


class TestResetEdgeCases:
    """Tests for edge cases in POST /reset."""

    @mock_aws
    def test_reset_with_empty_tables(self) -> None:
        """It should return 200 with zero counts when no data exists for the event."""
        _create_tables()

        result = handler(_build_event(TEST_EVENT_ID), None)

        assert result["statusCode"] == 200
        body = json.loads(result["body"])
        assert body["message"] == "Reset complete"
        assert body["archived_matches"] == 0
        assert body["deleted_signups"] == 0
        assert body["deleted_matches"] == 0
        assert _scan_table("MatchHistoryTable") == []

    @mock_aws
    def test_reset_with_signups_but_no_matches(self) -> None:
        """It should delete signups and archive nothing when no matches exist."""
        _create_tables()
        _insert_attendee(TEST_EVENT_ID, "a@test.com", "id-1", "Alice", ["Serverless", "AI/ML"])
        _insert_attendee(TEST_EVENT_ID, "b@test.com", "id-2", "Bob", ["Security", "DevOps/CI-CD"])

        result = handler(_build_event(TEST_EVENT_ID), None)

        assert result["statusCode"] == 200
        body = json.loads(result["body"])
        assert body["archived_matches"] == 0
        assert body["deleted_signups"] == 2
        assert body["deleted_matches"] == 0
        signups = [s for s in _scan_table("SignupTable") if s["event_id"] == TEST_EVENT_ID]
        assert signups == []

    @mock_aws
    def test_reset_handles_missing_attendee_in_archive(self) -> None:
        """It should use 'Unknown' for missing attendees during archival."""
        _create_tables()
        _set_event_config(TEST_EVENT_ID, "Test Event")
        _insert_attendee(
            TEST_EVENT_ID, "alice@example.com", "uuid-1", "Alice Smith",
            ["Serverless", "AI/ML"],
        )
        # Match references uuid-missing which has no signup record
        _insert_match(TEST_EVENT_ID, "match-1", "uuid-1", "uuid-missing", ["Serverless"])

        result = handler(_build_event(TEST_EVENT_ID), None)

        assert result["statusCode"] == 200
        history_items = _scan_table("MatchHistoryTable")
        assert len(history_items) == 1
        record = history_items[0]
        assert record["attendee_1_name"] == "Alice Smith"
        assert record["attendee_2_name"] == "Unknown"
        assert record["attendee_2_email"] == ""


# ---------------------------------------------------------------------------
# Event isolation tests
# ---------------------------------------------------------------------------


class TestResetEventIsolation:
    """Tests verifying reset only affects the specified event."""

    @mock_aws
    def test_reset_only_clears_target_event_data(self) -> None:
        """It should only delete signups and matches for the specified event_id."""
        _create_tables()
        _set_event_config(TEST_EVENT_ID, "Event A")
        _set_event_config(OTHER_EVENT_ID, "Event B")

        # Insert data for both events
        _insert_attendee(TEST_EVENT_ID, "a@test.com", "id-1", "Alice", ["Serverless"])
        _insert_attendee(TEST_EVENT_ID, "b@test.com", "id-2", "Bob", ["Security"])
        _insert_match(TEST_EVENT_ID, "m-1", "id-1", "id-2", ["Serverless"])

        _insert_attendee(OTHER_EVENT_ID, "c@test.com", "id-3", "Carol", ["AI/ML"])
        _insert_attendee(OTHER_EVENT_ID, "d@test.com", "id-4", "Dave", ["DevOps/CI-CD"])
        _insert_match(OTHER_EVENT_ID, "m-2", "id-3", "id-4", ["AI/ML"])

        # Reset only the target event
        result = handler(_build_event(TEST_EVENT_ID), None)

        assert result["statusCode"] == 200
        body = json.loads(result["body"])
        assert body["deleted_signups"] == 2
        assert body["deleted_matches"] == 1

        # Target event data should be gone
        all_signups = _scan_table("SignupTable")
        all_matches = _scan_table("MatchTable")
        target_signups = [s for s in all_signups if s["event_id"] == TEST_EVENT_ID]
        target_matches = [m for m in all_matches if m["event_id"] == TEST_EVENT_ID]
        assert target_signups == []
        assert target_matches == []

        # Other event data should remain intact
        other_signups = [s for s in all_signups if s["event_id"] == OTHER_EVENT_ID]
        other_matches = [m for m in all_matches if m["event_id"] == OTHER_EVENT_ID]
        assert len(other_signups) == 2
        assert len(other_matches) == 1


# ---------------------------------------------------------------------------
# Missing event_id tests
# ---------------------------------------------------------------------------


class TestResetMissingEventId:
    """Tests for missing or invalid event_id in request body."""

    @mock_aws
    def test_returns_400_when_event_id_missing(self) -> None:
        """It should return 400 when event_id is not in the request body."""
        _create_tables()

        result = handler({"body": json.dumps({})}, None)

        assert result["statusCode"] == 400
        body = json.loads(result["body"])
        assert "event_id" in body["error"]

    @mock_aws
    def test_returns_400_when_event_id_is_not_string(self) -> None:
        """It should return 400 when event_id is not a string."""
        _create_tables()

        result = handler({"body": json.dumps({"event_id": 123})}, None)

        assert result["statusCode"] == 400
        body = json.loads(result["body"])
        assert "event_id" in body["error"]

    @mock_aws
    def test_returns_400_when_body_is_empty(self) -> None:
        """It should return 400 when the request body is empty."""
        _create_tables()

        result = handler({"body": ""}, None)

        assert result["statusCode"] == 400
        body = json.loads(result["body"])
        assert "event_id" in body["error"]

    @mock_aws
    def test_returns_400_when_body_is_none(self) -> None:
        """It should return 400 when the request body is None."""
        _create_tables()

        result = handler({"body": None}, None)

        assert result["statusCode"] == 400
        body = json.loads(result["body"])
        assert "event_id" in body["error"]


# ---------------------------------------------------------------------------
# Failure tests
# ---------------------------------------------------------------------------


class TestResetFailure:
    """Tests for error handling in POST /reset."""

    @mock_aws
    def test_archive_failure_returns_500_and_leaves_data_intact(self) -> None:
        """It should return 500 and not delete data if archive fails."""
        # Create all tables EXCEPT MatchHistoryTable so archive write fails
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

        _insert_attendee(TEST_EVENT_ID, "a@test.com", "id-1", "Alice", ["Serverless", "AI/ML"])
        _insert_attendee(TEST_EVENT_ID, "b@test.com", "id-2", "Bob", ["Serverless", "Security"])
        _insert_match(TEST_EVENT_ID, "m-1", "id-1", "id-2", ["Serverless"])

        result = handler(_build_event(TEST_EVENT_ID), None)

        assert result["statusCode"] == 500
        body = json.loads(result["body"])
        assert "error" in body

        # Data should remain intact
        assert len(_scan_table("SignupTable")) == 2
        assert len(_scan_table("MatchTable")) == 1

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
        dynamodb.create_table(
            TableName="MatchHistoryTable",
            KeySchema=[
                {"AttributeName": "event_name", "KeyType": "HASH"},
                {"AttributeName": "timestamp", "KeyType": "RANGE"},
            ],
            AttributeDefinitions=[
                {"AttributeName": "event_name", "AttributeType": "S"},
                {"AttributeName": "timestamp", "AttributeType": "S"},
            ],
            BillingMode="PAY_PER_REQUEST",
        )

        result = handler(_build_event(TEST_EVENT_ID), None)

        assert result["statusCode"] == 500
        body = json.loads(result["body"])
        assert "error" in body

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
        dynamodb.create_table(
            TableName="MatchHistoryTable",
            KeySchema=[
                {"AttributeName": "event_name", "KeyType": "HASH"},
                {"AttributeName": "timestamp", "KeyType": "RANGE"},
            ],
            AttributeDefinitions=[
                {"AttributeName": "event_name", "AttributeType": "S"},
                {"AttributeName": "timestamp", "AttributeType": "S"},
            ],
            BillingMode="PAY_PER_REQUEST",
        )
        # Insert a match so handler proceeds past match query
        table = dynamodb.Table("MatchTable")
        table.put_item(
            Item={
                "event_id": TEST_EVENT_ID,
                "match_id": "m-1",
                "attendee_1_id": "id-1",
                "attendee_2_id": "id-2",
                "shared_domains": ["Serverless"],
            }
        )

        result = handler(_build_event(TEST_EVENT_ID), None)

        assert result["statusCode"] == 500
        body = json.loads(result["body"])
        assert "error" in body
