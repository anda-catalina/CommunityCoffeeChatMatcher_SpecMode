"""Property-based preservation tests for async email matching bugfix.

Feature: async-email-matching, Property 2: Preservation
Match Results and Error Responses Unchanged

**Validates: Requirements 3.1, 3.2, 3.4, 3.5**

These tests capture the CURRENT (unfixed) behavior of match_handler so that
after the async-email fix is applied, we can verify no regressions occurred.

On UNFIXED code these tests are EXPECTED TO PASS, confirming baseline behavior.
"""

import json
import string
import uuid
from math import ceil
from unittest.mock import patch

import boto3
import pytest
from hypothesis import given, settings, HealthCheck, Phase
from hypothesis import strategies as st
from moto import mock_aws

from backend.handlers.match_handler import handler
from backend.models import Attendee, VALID_DOMAINS


# ---------------------------------------------------------------------------
# Strategies
# ---------------------------------------------------------------------------

_EMAIL_LOCAL_CHARS = string.ascii_lowercase + string.digits

EXPECTED_MATCH_KEYS = {"match_id", "attendee_1", "attendee_2", "shared_domains"}
EXPECTED_ATTENDEE_KEYS = {"attendee_id", "name", "domains"}


def _attendee_strategy() -> st.SearchStrategy[Attendee]:
    """Generate a random Attendee with valid fields."""
    name = st.text(
        alphabet=string.ascii_letters,
        min_size=2,
        max_size=15,
    )
    local = st.text(
        alphabet=_EMAIL_LOCAL_CHARS,
        min_size=3,
        max_size=10,
    )
    domains = st.lists(
        st.sampled_from(VALID_DOMAINS),
        min_size=2,
        max_size=4,
        unique=True,
    )
    return st.builds(
        lambda n, l, d: Attendee(
            attendee_id=str(uuid.uuid4()),
            name=n.strip() or "Test",
            email=f"{l}@test.com",
            domains=d,
        ),
        name,
        local,
        domains,
    )


def _small_attendee_list() -> st.SearchStrategy[list[Attendee]]:
    """Generate attendee lists of size 2-50 for preservation tests."""
    return st.lists(
        _attendee_strategy(),
        min_size=2,
        max_size=50,
    )


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

TEST_EVENT_ID = "evt-preservation-001"


def _create_tables() -> None:
    """Create mock DynamoDB tables with composite key schemas."""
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



def _seed_attendees(attendees: list[Attendee]) -> list[str]:
    """Insert generated attendees into the mock SignupTable.

    Returns the list of unique emails actually inserted (for count verification).
    """
    table = boto3.resource("dynamodb", region_name="us-east-1").Table(
        "SignupTable"
    )
    seen_emails: set[str] = set()
    unique_emails: list[str] = []
    for att in attendees:
        email = att.email
        if email in seen_emails:
            email = f"{uuid.uuid4().hex[:8]}@test.com"
        seen_emails.add(email)
        unique_emails.append(email)
        table.put_item(
            Item={
                "event_id": TEST_EVENT_ID,
                "email": email,
                "attendee_id": att.attendee_id,
                "name": att.name,
                "domains": att.domains,
                "created_at": "2024-01-01T00:00:00.000000",
            }
        )
    return unique_emails


def _verify_ses() -> None:
    """Verify sender email identity in mock SES."""
    ses = boto3.client("ses", region_name="us-east-1")
    ses.verify_email_identity(EmailAddress="sender@example.com")


def _build_event(event_id: str = TEST_EVENT_ID) -> dict:
    """Build an API Gateway proxy event with the given event_id."""
    return {"body": json.dumps({"event_id": event_id})}


def _setup_env() -> None:
    """Set required environment variables for match_handler."""
    import os

    os.environ["SIGNUP_TABLE_NAME"] = "SignupTable"
    os.environ["MATCH_TABLE_NAME"] = "MatchTable"
    os.environ["EVENT_CONFIG_TABLE_NAME"] = "EventConfigTable"
    os.environ["SENDER_EMAIL"] = "sender@example.com"
    os.environ["AWS_DEFAULT_REGION"] = "us-east-1"


# ---------------------------------------------------------------------------
# Property tests — Preservation
# ---------------------------------------------------------------------------


class TestMatchResultsPreservation:
    """Property 2: Preservation — Match Results Structure Unchanged.

    **Validates: Requirements 3.1, 3.2, 3.4**

    For any attendee list of size 2–50, the handler returns 200 with:
    - len(matches) == ceil(len(attendees) / 2)
    - Each match has keys: match_id, attendee_1, attendee_2, shared_domains
    - Each attendee sub-object has keys: attendee_id, name, domains
    """

    @given(attendees=_small_attendee_list())
    @settings(
        max_examples=5,
        deadline=None,
        suppress_health_check=[
            HealthCheck.too_slow,
            HealthCheck.filter_too_much,
        ],
        phases=[Phase.explicit, Phase.generate],
    )
    @mock_aws
    def test_match_response_structure_preserved(
        self, attendees: list[Attendee],
    ) -> None:
        """It should return 200 with correct match structure for valid attendee lists.

        **Validates: Requirements 3.1, 3.2, 3.4**
        """
        _setup_env()
        _create_tables()
        _verify_ses()
        unique_emails = _seed_attendees(attendees)
        actual_count = len(unique_emails)

        result = handler(_build_event(), None)

        # Handler returns 200
        assert result["statusCode"] == 200, (
            f"Expected 200 but got {result['statusCode']}: "
            f"{result.get('body', '')}"
        )

        body = json.loads(result["body"])
        matches = body["matches"]

        # Number of matches == ceil(attendees / 2)
        expected_match_count = ceil(actual_count / 2)
        assert len(matches) == expected_match_count, (
            f"Expected {expected_match_count} matches for "
            f"{actual_count} attendees, got {len(matches)}"
        )

        # Each match has the expected top-level keys
        for match in matches:
            assert set(match.keys()) == EXPECTED_MATCH_KEYS, (
                f"Match keys mismatch: {set(match.keys())} != "
                f"{EXPECTED_MATCH_KEYS}"
            )
            # Each attendee sub-object has expected keys
            assert set(match["attendee_1"].keys()) == EXPECTED_ATTENDEE_KEYS, (
                f"attendee_1 keys mismatch: {set(match['attendee_1'].keys())}"
            )
            assert set(match["attendee_2"].keys()) == EXPECTED_ATTENDEE_KEYS, (
                f"attendee_2 keys mismatch: {set(match['attendee_2'].keys())}"
            )
            # match_id is a non-empty string
            assert isinstance(match["match_id"], str) and match["match_id"]
            # shared_domains is a list
            assert isinstance(match["shared_domains"], list)

    @given(attendees=_small_attendee_list())
    @settings(
        max_examples=5,
        deadline=None,
        suppress_health_check=[
            HealthCheck.too_slow,
            HealthCheck.filter_too_much,
        ],
        phases=[Phase.explicit, Phase.generate],
    )
    @mock_aws
    def test_event_status_updated_to_matched(
        self, attendees: list[Attendee],
    ) -> None:
        """It should update event status to 'matched' in EventConfigTable after matching.

        **Validates: Requirements 3.1, 3.2**
        """
        _setup_env()
        _create_tables()
        _verify_ses()
        _seed_attendees(attendees)

        result = handler(_build_event(), None)
        assert result["statusCode"] == 200

        # Verify event status in EventConfigTable
        event_config_table = boto3.resource(
            "dynamodb", region_name="us-east-1"
        ).Table("EventConfigTable")
        config_item = event_config_table.get_item(
            Key={"event_id": TEST_EVENT_ID}
        )
        assert "Item" in config_item, "EventConfigTable should have an item"
        assert config_item["Item"]["status"] == "matched", (
            f"Expected status 'matched', got '{config_item['Item'].get('status')}'"
        )


class TestErrorResponsePreservation:
    """Property 2: Preservation — Error Responses Unchanged.

    **Validates: Requirements 3.5**

    For invalid inputs, the handler returns the same 400 error responses.
    """

    @mock_aws
    def test_missing_event_id_returns_400(self) -> None:
        """It should return 400 when event_id is missing from request body.

        **Validates: Requirements 3.5**
        """
        _setup_env()
        _create_tables()

        # No event_id in body
        event = {"body": json.dumps({})}
        result = handler(event, None)

        assert result["statusCode"] == 400
        body = json.loads(result["body"])
        assert "error" in body
        assert "event_id" in body["error"].lower() or "required" in body["error"].lower()

    @mock_aws
    def test_empty_body_returns_400(self) -> None:
        """It should return 400 when request body is empty/malformed.

        **Validates: Requirements 3.5**
        """
        _setup_env()
        _create_tables()

        event = {"body": ""}
        result = handler(event, None)

        assert result["statusCode"] == 400
        body = json.loads(result["body"])
        assert "error" in body

    @mock_aws
    def test_fewer_than_two_attendees_returns_400(self) -> None:
        """It should return 400 when fewer than 2 attendees are registered.

        **Validates: Requirements 3.5**
        """
        _setup_env()
        _create_tables()
        _verify_ses()

        # Seed only 1 attendee
        table = boto3.resource("dynamodb", region_name="us-east-1").Table(
            "SignupTable"
        )
        table.put_item(
            Item={
                "event_id": TEST_EVENT_ID,
                "email": "solo@test.com",
                "attendee_id": str(uuid.uuid4()),
                "name": "Solo Attendee",
                "domains": ["Serverless", "AI/ML"],
                "created_at": "2024-01-01T00:00:00.000000",
            }
        )

        result = handler(_build_event(), None)

        assert result["statusCode"] == 400
        body = json.loads(result["body"])
        assert "error" in body
        assert "not enough" in body["error"].lower() or "attendees" in body["error"].lower()

    @mock_aws
    def test_zero_attendees_returns_400(self) -> None:
        """It should return 400 when no attendees are registered for the event.

        **Validates: Requirements 3.5**
        """
        _setup_env()
        _create_tables()

        result = handler(_build_event(), None)

        assert result["statusCode"] == 400
        body = json.loads(result["body"])
        assert "error" in body
