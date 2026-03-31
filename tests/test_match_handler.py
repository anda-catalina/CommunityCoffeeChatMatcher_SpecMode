"""Unit tests for backend.handlers.match_handler module.

Tests cover expected use, edge cases, and failure cases for the
POST /match Lambda handler using moto to mock DynamoDB and SES.
All tables use composite keys with event_id for multi-tenancy.
"""

import json

import boto3
import pytest
from moto import mock_aws

from backend.handlers.match_handler import handler

TEST_EVENT_ID = "evt-test-001"


@pytest.fixture(autouse=True)
def _aws_env(monkeypatch):
    """Set up AWS environment variables for mock services."""
    monkeypatch.setenv("SIGNUP_TABLE_NAME", "SignupTable")
    monkeypatch.setenv("MATCH_TABLE_NAME", "MatchTable")
    monkeypatch.setenv("EVENT_CONFIG_TABLE_NAME", "EventConfigTable")
    monkeypatch.setenv("SENDER_EMAIL", "sender@example.com")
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
        KeySchema=[
            {"AttributeName": "event_id", "KeyType": "HASH"},
        ],
        AttributeDefinitions=[
            {"AttributeName": "event_id", "AttributeType": "S"},
        ],
        BillingMode="PAY_PER_REQUEST",
    )


def _verify_ses() -> None:
    """Verify sender email identity in mock SES."""
    ses = boto3.client("ses", region_name="us-east-1")
    ses.verify_email_identity(EmailAddress="sender@example.com")


def _insert_attendee(
    event_id: str,
    email: str,
    attendee_id: str,
    name: str,
    domains: list[str],
) -> None:
    """Insert an attendee record into the mock SignupTable with event_id."""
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


def _insert_event_config(event_id: str, event_name: str) -> None:
    """Insert an event config record into the mock EventConfigTable."""
    table = boto3.resource("dynamodb", region_name="us-east-1").Table(
        "EventConfigTable"
    )
    table.put_item(
        Item={
            "event_id": event_id,
            "event_name": event_name,
            "status": "active",
        }
    )


def _build_event(event_id: str) -> dict:
    """Build an API Gateway proxy event with event_id in the body."""
    return {"body": json.dumps({"event_id": event_id})}


# ---------------------------------------------------------------------------
# Expected-use tests
# ---------------------------------------------------------------------------


class TestMatchHandlerSuccess:
    """Tests for successful POST /match flow."""

    @mock_aws
    def test_returns_200_with_match_pairs_for_two_attendees(self) -> None:
        """It should return 200 with match pairs when 2+ attendees exist."""
        _create_tables()
        _verify_ses()
        _insert_attendee(
            TEST_EVENT_ID, "alice@example.com", "uuid-1", "Alice Smith",
            ["Serverless", "AI/ML"],
        )
        _insert_attendee(
            TEST_EVENT_ID, "bob@example.com", "uuid-2", "Bob Jones",
            ["Serverless", "Security"],
        )

        result = handler(_build_event(TEST_EVENT_ID), None)

        assert result["statusCode"] == 200
        body = json.loads(result["body"])
        assert "matches" in body
        assert len(body["matches"]) == 1

        match = body["matches"][0]
        assert "match_id" in match
        assert "attendee_1" in match
        assert "attendee_2" in match
        assert "shared_domains" in match

        for key in ("attendee_1", "attendee_2"):
            attendee = match[key]
            assert "attendee_id" in attendee
            assert "name" in attendee
            assert "domains" in attendee

    @mock_aws
    def test_match_results_stored_with_event_id_in_match_table(self) -> None:
        """It should persist match results with event_id composite key."""
        _create_tables()
        _verify_ses()
        _insert_attendee(
            TEST_EVENT_ID, "alice@example.com", "uuid-1", "Alice",
            ["Serverless", "AI/ML"],
        )
        _insert_attendee(
            TEST_EVENT_ID, "bob@example.com", "uuid-2", "Bob",
            ["Serverless", "Security"],
        )

        result = handler(_build_event(TEST_EVENT_ID), None)
        body = json.loads(result["body"])
        match_id = body["matches"][0]["match_id"]

        match_table = boto3.resource(
            "dynamodb", region_name="us-east-1"
        ).Table("MatchTable")
        resp = match_table.get_item(
            Key={"event_id": TEST_EVENT_ID, "match_id": match_id},
        )
        item = resp["Item"]

        assert item["event_id"] == TEST_EVENT_ID
        assert item["match_id"] == match_id
        assert "attendee_1_id" in item
        assert "attendee_2_id" in item
        assert "shared_domains" in item
        assert "created_at" in item

    @mock_aws
    def test_response_includes_cors_headers(self) -> None:
        """It should include CORS headers in the response."""
        _create_tables()
        _verify_ses()
        _insert_attendee(
            TEST_EVENT_ID, "alice@example.com", "uuid-1", "Alice",
            ["Serverless", "AI/ML"],
        )
        _insert_attendee(
            TEST_EVENT_ID, "bob@example.com", "uuid-2", "Bob",
            ["Serverless", "Security"],
        )

        result = handler(_build_event(TEST_EVENT_ID), None)

        assert result["headers"]["Access-Control-Allow-Origin"] == "*"
        assert result["headers"]["Access-Control-Allow-Headers"] == "Content-Type"
        assert result["headers"]["Access-Control-Allow-Methods"] == "OPTIONS,POST"

    @mock_aws
    def test_shared_domains_populated_for_matching_attendees(self) -> None:
        """It should include shared domains when attendees share interests."""
        _create_tables()
        _verify_ses()
        _insert_attendee(
            TEST_EVENT_ID, "alice@example.com", "uuid-1", "Alice",
            ["Serverless", "AI/ML"],
        )
        _insert_attendee(
            TEST_EVENT_ID, "bob@example.com", "uuid-2", "Bob",
            ["Serverless", "Security"],
        )

        result = handler(_build_event(TEST_EVENT_ID), None)
        body = json.loads(result["body"])
        match = body["matches"][0]

        assert "Serverless" in match["shared_domains"]

    @mock_aws
    def test_event_status_updated_to_matched(self) -> None:
        """It should update event status to 'matched' after successful matching."""
        _create_tables()
        _verify_ses()
        _insert_event_config(TEST_EVENT_ID, "Test Event")
        _insert_attendee(
            TEST_EVENT_ID, "alice@example.com", "uuid-1", "Alice",
            ["Serverless", "AI/ML"],
        )
        _insert_attendee(
            TEST_EVENT_ID, "bob@example.com", "uuid-2", "Bob",
            ["Serverless", "Security"],
        )

        result = handler(_build_event(TEST_EVENT_ID), None)
        assert result["statusCode"] == 200

        config_table = boto3.resource(
            "dynamodb", region_name="us-east-1"
        ).Table("EventConfigTable")
        resp = config_table.get_item(Key={"event_id": TEST_EVENT_ID})
        assert resp["Item"]["status"] == "matched"


# ---------------------------------------------------------------------------
# Validation error tests (400)
# ---------------------------------------------------------------------------


class TestMatchHandlerValidation:
    """Tests for input validation returning 400."""

    @mock_aws
    def test_returns_400_when_event_id_missing(self) -> None:
        """It should return 400 when event_id is not in the request body."""
        _create_tables()

        result = handler({"body": json.dumps({})}, None)

        assert result["statusCode"] == 400
        body = json.loads(result["body"])
        assert "event_id" in body["error"]

    @mock_aws
    def test_returns_400_when_event_id_not_string(self) -> None:
        """It should return 400 when event_id is not a string."""
        _create_tables()

        result = handler({"body": json.dumps({"event_id": 123})}, None)

        assert result["statusCode"] == 400
        body = json.loads(result["body"])
        assert "event_id" in body["error"]

    @mock_aws
    def test_returns_400_when_body_missing(self) -> None:
        """It should return 400 when no body is provided."""
        _create_tables()

        result = handler({}, None)

        assert result["statusCode"] == 400
        body = json.loads(result["body"])
        assert "event_id" in body["error"]

    @mock_aws
    def test_returns_400_when_zero_attendees(self) -> None:
        """It should return 400 when no attendees are registered for the event."""
        _create_tables()

        result = handler(_build_event(TEST_EVENT_ID), None)

        assert result["statusCode"] == 400
        body = json.loads(result["body"])
        assert body["error"] == "Not enough attendees to match"

    @mock_aws
    def test_returns_400_when_one_attendee(self) -> None:
        """It should return 400 when only 1 attendee is registered."""
        _create_tables()
        _insert_attendee(
            TEST_EVENT_ID, "alice@example.com", "uuid-1", "Alice",
            ["Serverless", "AI/ML"],
        )

        result = handler(_build_event(TEST_EVENT_ID), None)

        assert result["statusCode"] == 400
        body = json.loads(result["body"])
        assert body["error"] == "Not enough attendees to match"


# ---------------------------------------------------------------------------
# Edge case tests
# ---------------------------------------------------------------------------


class TestMatchHandlerEdgeCases:
    """Tests for edge cases in POST /match."""

    @mock_aws
    def test_odd_attendee_count_includes_organizer(self) -> None:
        """It should pair the odd attendee with the organizer wildcard."""
        _create_tables()
        _verify_ses()
        _insert_attendee(
            TEST_EVENT_ID, "alice@example.com", "uuid-1", "Alice",
            ["Serverless", "AI/ML"],
        )
        _insert_attendee(
            TEST_EVENT_ID, "bob@example.com", "uuid-2", "Bob",
            ["Serverless", "Security"],
        )
        _insert_attendee(
            TEST_EVENT_ID, "carol@example.com", "uuid-3", "Carol",
            ["AI/ML", "DevOps/CI-CD"],
        )

        result = handler(_build_event(TEST_EVENT_ID), None)
        body = json.loads(result["body"])

        assert result["statusCode"] == 200
        assert len(body["matches"]) == 2

        all_attendee_ids = set()
        for m in body["matches"]:
            all_attendee_ids.add(m["attendee_1"]["attendee_id"])
            all_attendee_ids.add(m["attendee_2"]["attendee_id"])

        assert "organizer" in all_attendee_ids

    @mock_aws
    def test_multiple_pairs_for_four_attendees(self) -> None:
        """It should produce 2 pairs for 4 attendees."""
        _create_tables()
        _verify_ses()
        _insert_attendee(
            TEST_EVENT_ID, "a@example.com", "uuid-1", "Alice",
            ["Serverless", "AI/ML"],
        )
        _insert_attendee(
            TEST_EVENT_ID, "b@example.com", "uuid-2", "Bob",
            ["Serverless", "Security"],
        )
        _insert_attendee(
            TEST_EVENT_ID, "c@example.com", "uuid-3", "Carol",
            ["AI/ML", "DevOps/CI-CD"],
        )
        _insert_attendee(
            TEST_EVENT_ID, "d@example.com", "uuid-4", "Dave",
            ["Security", "DevOps/CI-CD"],
        )

        result = handler(_build_event(TEST_EVENT_ID), None)
        body = json.loads(result["body"])

        assert result["statusCode"] == 200
        assert len(body["matches"]) == 2

    @mock_aws
    def test_event_isolation_different_events_not_mixed(self) -> None:
        """It should only match attendees within the requested event."""
        _create_tables()
        _verify_ses()
        other_event = "evt-other-999"

        # Two attendees in the target event
        _insert_attendee(
            TEST_EVENT_ID, "alice@example.com", "uuid-1", "Alice",
            ["Serverless", "AI/ML"],
        )
        _insert_attendee(
            TEST_EVENT_ID, "bob@example.com", "uuid-2", "Bob",
            ["Serverless", "Security"],
        )
        # One attendee in a different event — should NOT be included
        _insert_attendee(
            other_event, "carol@example.com", "uuid-3", "Carol",
            ["AI/ML", "DevOps/CI-CD"],
        )

        result = handler(_build_event(TEST_EVENT_ID), None)
        body = json.loads(result["body"])

        assert result["statusCode"] == 200
        assert len(body["matches"]) == 1

        all_ids = set()
        for m in body["matches"]:
            all_ids.add(m["attendee_1"]["attendee_id"])
            all_ids.add(m["attendee_2"]["attendee_id"])
        assert "uuid-3" not in all_ids


# ---------------------------------------------------------------------------
# Failure tests
# ---------------------------------------------------------------------------


class TestMatchHandlerFailure:
    """Tests for error handling in POST /match."""

    @mock_aws
    def test_missing_signup_table_returns_500(self) -> None:
        """It should return 500 when the SignupTable does not exist."""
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
            KeySchema=[
                {"AttributeName": "event_id", "KeyType": "HASH"},
            ],
            AttributeDefinitions=[
                {"AttributeName": "event_id", "AttributeType": "S"},
            ],
            BillingMode="PAY_PER_REQUEST",
        )

        result = handler(_build_event(TEST_EVENT_ID), None)

        assert result["statusCode"] == 500
        body = json.loads(result["body"])
        assert body["error"] == "Internal server error"

    @mock_aws
    def test_returns_400_for_malformed_json_body(self) -> None:
        """It should return 400 when the request body is not valid JSON."""
        _create_tables()

        result = handler({"body": "not-json"}, None)

        assert result["statusCode"] == 400
        body = json.loads(result["body"])
        assert body["error"] == "Invalid request body"
