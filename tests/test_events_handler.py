"""Unit tests for backend.handlers.events_handler module.

Tests cover expected use (POST creates event, GET lists events),
edge cases (empty table, whitespace-padded name, exactly 200 chars,
unsupported HTTP method), and failure cases (missing event_name,
empty event_name, name over 200 chars, non-string event_name,
invalid JSON body) using moto to mock DynamoDB.
"""

import json
import uuid

import boto3
import pytest
from moto import mock_aws

from backend.handlers.events_handler import handler


@pytest.fixture(autouse=True)
def _aws_env(monkeypatch):
    """Set up AWS environment variables for mock DynamoDB."""
    monkeypatch.setenv("EVENT_CONFIG_TABLE_NAME", "EventConfigTable")
    monkeypatch.setenv("AWS_DEFAULT_REGION", "us-east-1")
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "testing")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "testing")
    monkeypatch.setenv("AWS_SECURITY_TOKEN", "testing")
    monkeypatch.setenv("AWS_SESSION_TOKEN", "testing")
    monkeypatch.setenv("POWERTOOLS_LOG_LEVEL", "DEBUG")


def _create_table() -> None:
    """Create mock EventConfigTable with event_id as PK."""
    dynamodb = boto3.resource("dynamodb", region_name="us-east-1")
    dynamodb.create_table(
        TableName="EventConfigTable",
        KeySchema=[{"AttributeName": "event_id", "KeyType": "HASH"}],
        AttributeDefinitions=[
            {"AttributeName": "event_id", "AttributeType": "S"},
        ],
        BillingMode="PAY_PER_REQUEST",
    )


def _scan_table() -> list[dict]:
    """Scan the mock EventConfigTable and return all items."""
    table = boto3.resource("dynamodb", region_name="us-east-1").Table(
        "EventConfigTable",
    )
    return table.scan().get("Items", [])


def _make_post_event(body: str | dict | None = None) -> dict:
    """Build a minimal API Gateway POST event.

    Args:
        body: Request body — dict is JSON-serialized, str used as-is,
            None omits the body key.
    """
    event: dict = {"httpMethod": "POST"}
    if isinstance(body, dict):
        event["body"] = json.dumps(body)
    elif body is not None:
        event["body"] = body
    return event


def _make_get_event() -> dict:
    """Build a minimal API Gateway GET event."""
    return {"httpMethod": "GET"}


# ---------------------------------------------------------------------------
# Expected-use tests
# ---------------------------------------------------------------------------


class TestEventsExpectedUse:
    """Tests for expected POST and GET /events flows."""

    @mock_aws
    def test_post_creates_event_with_uuid_and_returns_it(self) -> None:
        """It should create an event with a UUID event_id and return it."""
        _create_table()

        result = handler(
            _make_post_event({"event_name": "AWS Summit Paris"}), None,
        )

        assert result["statusCode"] == 200
        body = json.loads(result["body"])
        assert body["event_name"] == "AWS Summit Paris"
        assert body["status"] == "active"
        assert body["created_at"]  # non-empty ISO timestamp
        # Validate event_id is a valid UUID
        parsed_uuid = uuid.UUID(body["event_id"])
        assert str(parsed_uuid) == body["event_id"]

    @mock_aws
    def test_post_stores_event_in_dynamodb(self) -> None:
        """It should persist the event record in Event_Config_Table."""
        _create_table()

        result = handler(
            _make_post_event({"event_name": "DevDay Berlin"}), None,
        )

        body = json.loads(result["body"])
        items = _scan_table()
        assert len(items) == 1
        assert items[0]["event_id"] == body["event_id"]
        assert items[0]["event_name"] == "DevDay Berlin"
        assert items[0]["status"] == "active"

    @mock_aws
    def test_get_lists_all_events(self) -> None:
        """It should return all events from Event_Config_Table."""
        _create_table()

        # Create two events
        handler(_make_post_event({"event_name": "Event One"}), None)
        handler(_make_post_event({"event_name": "Event Two"}), None)

        result = handler(_make_get_event(), None)

        assert result["statusCode"] == 200
        body = json.loads(result["body"])
        assert len(body["events"]) == 2
        names = {e["event_name"] for e in body["events"]}
        assert names == {"Event One", "Event Two"}

    @mock_aws
    def test_response_includes_cors_headers(self) -> None:
        """It should include CORS headers in the response."""
        _create_table()

        result = handler(_make_get_event(), None)

        assert result["headers"]["Access-Control-Allow-Origin"] == "*"
        assert result["headers"]["Access-Control-Allow-Headers"] == "Content-Type"
        assert "GET" in result["headers"]["Access-Control-Allow-Methods"]
        assert "POST" in result["headers"]["Access-Control-Allow-Methods"]


# ---------------------------------------------------------------------------
# Edge-case tests
# ---------------------------------------------------------------------------


class TestEventsEdgeCases:
    """Tests for edge cases in events handler."""

    @mock_aws
    def test_get_with_empty_table_returns_empty_list(self) -> None:
        """It should return an empty events list when no events exist."""
        _create_table()

        result = handler(_make_get_event(), None)

        assert result["statusCode"] == 200
        body = json.loads(result["body"])
        assert body["events"] == []

    @mock_aws
    def test_post_trims_whitespace_from_event_name(self) -> None:
        """It should trim leading/trailing whitespace from event name."""
        _create_table()

        result = handler(
            _make_post_event({"event_name": "  Summit Tokyo  "}), None,
        )

        assert result["statusCode"] == 200
        body = json.loads(result["body"])
        assert body["event_name"] == "Summit Tokyo"

    @mock_aws
    def test_post_exactly_200_chars_succeeds(self) -> None:
        """It should accept an event name of exactly 200 characters."""
        _create_table()
        name_200 = "A" * 200

        result = handler(
            _make_post_event({"event_name": name_200}), None,
        )

        assert result["statusCode"] == 200
        body = json.loads(result["body"])
        assert body["event_name"] == name_200

    @mock_aws
    def test_unsupported_method_returns_405(self) -> None:
        """It should return 405 for unsupported HTTP methods."""
        _create_table()

        result = handler({"httpMethod": "PATCH"}, None)

        assert result["statusCode"] == 405
        body = json.loads(result["body"])
        assert body["error"] == "Method not allowed"

    @mock_aws
    def test_method_from_request_context(self) -> None:
        """It should read httpMethod from requestContext if top-level missing."""
        _create_table()
        handler(_make_post_event({"event_name": "Context Event"}), None)

        event = {"requestContext": {"httpMethod": "GET"}}
        result = handler(event, None)

        assert result["statusCode"] == 200
        body = json.loads(result["body"])
        assert len(body["events"]) == 1

    @mock_aws
    def test_post_multiple_events_get_unique_ids(self) -> None:
        """It should generate unique event_ids for each POST."""
        _create_table()

        r1 = handler(_make_post_event({"event_name": "Event A"}), None)
        r2 = handler(_make_post_event({"event_name": "Event B"}), None)

        id1 = json.loads(r1["body"])["event_id"]
        id2 = json.loads(r2["body"])["event_id"]
        assert id1 != id2


# ---------------------------------------------------------------------------
# Failure-case tests
# ---------------------------------------------------------------------------


class TestEventsFailures:
    """Tests for error handling in events handler."""

    @mock_aws
    def test_post_missing_event_name_returns_400(self) -> None:
        """It should return 400 when event_name field is missing."""
        _create_table()

        result = handler(
            _make_post_event({"other_field": "value"}), None,
        )

        assert result["statusCode"] == 400
        body = json.loads(result["body"])
        assert "non-empty" in body["error"].lower() or "200" in body["error"]

    @mock_aws
    def test_post_empty_event_name_returns_400(self) -> None:
        """It should return 400 when event_name is empty string."""
        _create_table()

        result = handler(
            _make_post_event({"event_name": ""}), None,
        )

        assert result["statusCode"] == 400
        body = json.loads(result["body"])
        assert "non-empty" in body["error"].lower() or "200" in body["error"]

    @mock_aws
    def test_post_whitespace_only_event_name_returns_400(self) -> None:
        """It should return 400 when event_name is whitespace only."""
        _create_table()

        result = handler(
            _make_post_event({"event_name": "   "}), None,
        )

        assert result["statusCode"] == 400
        body = json.loads(result["body"])
        assert "non-empty" in body["error"].lower() or "200" in body["error"]

    @mock_aws
    def test_post_event_name_over_200_chars_returns_400(self) -> None:
        """It should return 400 when event_name exceeds 200 characters."""
        _create_table()
        name_201 = "B" * 201

        result = handler(
            _make_post_event({"event_name": name_201}), None,
        )

        assert result["statusCode"] == 400
        body = json.loads(result["body"])
        assert "200 characters" in body["error"]

    @mock_aws
    def test_post_non_string_event_name_returns_400(self) -> None:
        """It should return 400 when event_name is not a string."""
        _create_table()

        result = handler(
            _make_post_event({"event_name": 12345}), None,
        )

        assert result["statusCode"] == 400
        body = json.loads(result["body"])
        assert "non-empty" in body["error"].lower() or "200" in body["error"]

    @mock_aws
    def test_post_invalid_json_body_returns_400(self) -> None:
        """It should return 400 when the request body is not valid JSON."""
        _create_table()

        result = handler(_make_post_event("not-json{{{"), None)

        assert result["statusCode"] == 400
        body = json.loads(result["body"])
        assert body["error"] == "Invalid request body"

    @mock_aws
    def test_get_returns_500_when_table_missing(self) -> None:
        """It should return 500 when EventConfigTable does not exist."""
        # Don't create the table — DynamoDB operation will fail
        result = handler(_make_get_event(), None)

        assert result["statusCode"] == 500
        body = json.loads(result["body"])
        assert "error" in body

    @mock_aws
    def test_post_returns_500_when_table_missing(self) -> None:
        """It should return 500 when EventConfigTable does not exist."""
        result = handler(
            _make_post_event({"event_name": "Test"}), None,
        )

        assert result["statusCode"] == 500
        body = json.loads(result["body"])
        assert "error" in body
