"""Unit tests for backend.handlers.history_handler module.

Tests cover expected use (multiple events with different match counts),
edge cases (empty history table), and failure cases (missing table
returns 500) using moto to mock DynamoDB.
"""

import json

import boto3
import pytest
from moto import mock_aws

from backend.handlers.history_handler import handler


@pytest.fixture(autouse=True)
def _aws_env(monkeypatch):
    """Set up AWS environment variables for mock DynamoDB."""
    monkeypatch.setenv("MATCH_HISTORY_TABLE_NAME", "MatchHistoryTable")
    monkeypatch.setenv("AWS_DEFAULT_REGION", "us-east-1")
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "testing")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "testing")
    monkeypatch.setenv("AWS_SECURITY_TOKEN", "testing")
    monkeypatch.setenv("AWS_SESSION_TOKEN", "testing")
    monkeypatch.setenv("POWERTOOLS_LOG_LEVEL", "DEBUG")


def _create_history_table() -> None:
    """Create mock MatchHistoryTable."""
    dynamodb = boto3.resource("dynamodb", region_name="us-east-1")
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


def _insert_history_record(
    event_name: str,
    timestamp: str,
    match_id: str,
    attendee_1_name: str = "Alice",
    attendee_1_email: str = "alice@example.com",
    attendee_2_name: str = "Bob",
    attendee_2_email: str = "bob@example.com",
    shared_domains: list[str] | None = None,
) -> None:
    """Insert a history record directly into the mock MatchHistoryTable.

    Args:
        event_name: Event name partition key.
        timestamp: Sort key in format 'timestamp#match_id'.
        match_id: Original match pair UUID.
        attendee_1_name: First attendee's name.
        attendee_1_email: First attendee's email.
        attendee_2_name: Second attendee's name.
        attendee_2_email: Second attendee's email.
        shared_domains: List of shared interest domains.
    """
    if shared_domains is None:
        shared_domains = ["Serverless"]
    table = boto3.resource("dynamodb", region_name="us-east-1").Table(
        "MatchHistoryTable"
    )
    table.put_item(
        Item={
            "event_name": event_name,
            "timestamp": timestamp,
            "match_id": match_id,
            "attendee_1_name": attendee_1_name,
            "attendee_1_email": attendee_1_email,
            "attendee_2_name": attendee_2_name,
            "attendee_2_email": attendee_2_email,
            "shared_domains": shared_domains,
        }
    )


# ---------------------------------------------------------------------------
# Expected-use tests
# ---------------------------------------------------------------------------


class TestHistorySuccess:
    """Tests for successful GET /history flow."""

    @mock_aws
    def test_multiple_events_with_different_match_counts(self) -> None:
        """It should return one entry per (event_name, timestamp) with correct match_count."""
        _create_history_table()

        # Event 1: "AWS Summit Paris" with 3 matches at same timestamp
        ts1 = "2025-01-15T10:00:00.000000"
        _insert_history_record("AWS Summit Paris", f"{ts1}#match-1", "match-1")
        _insert_history_record("AWS Summit Paris", f"{ts1}#match-2", "match-2")
        _insert_history_record("AWS Summit Paris", f"{ts1}#match-3", "match-3")

        # Event 2: "re:Invent 2025" with 2 matches at a different timestamp
        ts2 = "2025-06-20T14:30:00.000000"
        _insert_history_record("re:Invent 2025", f"{ts2}#match-4", "match-4")
        _insert_history_record("re:Invent 2025", f"{ts2}#match-5", "match-5")

        result = handler({}, None)

        assert result["statusCode"] == 200
        body = json.loads(result["body"])
        events = body["events"]
        assert len(events) == 2

        # Build a lookup for easier assertion
        by_name = {e["event_name"]: e for e in events}
        assert by_name["AWS Summit Paris"]["match_count"] == 3
        assert by_name["AWS Summit Paris"]["timestamp"] == ts1
        assert by_name["re:Invent 2025"]["match_count"] == 2
        assert by_name["re:Invent 2025"]["timestamp"] == ts2

    @mock_aws
    def test_same_event_different_timestamps(self) -> None:
        """It should return separate entries for the same event archived at different times."""
        _create_history_table()

        ts1 = "2025-01-15T10:00:00.000000"
        ts2 = "2025-03-20T14:00:00.000000"
        _insert_history_record("AWS Summit Paris", f"{ts1}#match-1", "match-1")
        _insert_history_record("AWS Summit Paris", f"{ts2}#match-2", "match-2")

        result = handler({}, None)

        assert result["statusCode"] == 200
        body = json.loads(result["body"])
        events = body["events"]
        assert len(events) == 2

        timestamps = {e["timestamp"] for e in events}
        assert timestamps == {ts1, ts2}
        for e in events:
            assert e["match_count"] == 1

    @mock_aws
    def test_response_includes_cors_headers(self) -> None:
        """It should include CORS headers in the response."""
        _create_history_table()

        result = handler({}, None)

        assert result["headers"]["Access-Control-Allow-Origin"] == "*"
        assert result["headers"]["Access-Control-Allow-Headers"] == "Content-Type"
        assert result["headers"]["Access-Control-Allow-Methods"] == "OPTIONS,GET"


# ---------------------------------------------------------------------------
# Edge-case tests
# ---------------------------------------------------------------------------


class TestHistoryEdgeCases:
    """Tests for edge cases in GET /history."""

    @mock_aws
    def test_empty_history_table(self) -> None:
        """It should return 200 with an empty events list when no history exists."""
        _create_history_table()

        result = handler({}, None)

        assert result["statusCode"] == 200
        body = json.loads(result["body"])
        assert body["events"] == []


# ---------------------------------------------------------------------------
# Failure tests
# ---------------------------------------------------------------------------


class TestHistoryFailure:
    """Tests for error handling in GET /history."""

    @mock_aws
    def test_missing_table_returns_500(self) -> None:
        """It should return 500 when the Match_History_Table does not exist."""
        # Do NOT create the table — handler should catch the ClientError
        result = handler({}, None)

        assert result["statusCode"] == 500
        body = json.loads(result["body"])
        assert "error" in body
