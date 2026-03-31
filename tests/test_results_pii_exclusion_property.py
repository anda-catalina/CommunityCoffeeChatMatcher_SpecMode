"""Property-based tests for results PII exclusion.

Feature: coffee-chat-matcher, Property 9: Results page excludes PII

Validates: Requirements 7.2
"""

import json
import os
import string
import uuid

import boto3
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from moto import mock_aws

from backend.handlers.get_results_handler import handler
from backend.models import VALID_DOMAINS


TEST_EVENT_ID = "evt-pii-prop"


# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

_PII_FIELDS = {"name", "email"}
_ALLOWED_ATTENDEE_FIELDS = {"attendee_id", "initials", "color", "domains"}


# ---------------------------------------------------------------------------
# Strategies
# ---------------------------------------------------------------------------

_SIMPLE_NAMES = st.sampled_from([
    "Alice Smith", "Bob Jones", "Carol White", "Dave Brown",
    "Eve Black", "Frank Green", "Grace Lee", "Hank Kim",
    "Ivy Chen", "Jack Wu", "Kara Patel", "Leo Singh",
])

_SIMPLE_EMAILS = st.sampled_from([
    "alice@example.com", "bob@test.org", "carol@demo.net",
    "dave@sample.io", "eve@mock.dev", "frank@fake.com",
    "grace@test.com", "hank@demo.org", "ivy@sample.net",
    "jack@mock.io", "kara@fake.dev", "leo@test.net",
])

_DOMAINS = st.lists(
    st.sampled_from(VALID_DOMAINS),
    min_size=2,
    max_size=8,
    unique=True,
)


@st.composite
def _match_scenario(draw: st.DrawFn) -> dict:
    """Generate a scenario with 1-3 match pairs and their attendees.

    Returns a dict with 'attendees' (list of attendee dicts) and
    'matches' (list of match dicts referencing attendee pairs).
    """
    num_pairs = draw(st.integers(min_value=1, max_value=3))
    attendees: list[dict] = []
    matches: list[dict] = []
    used_emails: set[str] = set()

    for _ in range(num_pairs):
        name_1 = draw(_SIMPLE_NAMES)
        name_2 = draw(_SIMPLE_NAMES)
        email_1 = draw(_SIMPLE_EMAILS.filter(lambda e: e not in used_emails))
        used_emails.add(email_1)
        email_2 = draw(_SIMPLE_EMAILS.filter(lambda e: e not in used_emails))
        used_emails.add(email_2)
        domains_1 = draw(_DOMAINS)
        domains_2 = draw(_DOMAINS)

        a1 = {
            "attendee_id": str(uuid.uuid4()),
            "name": name_1,
            "email": email_1,
            "domains": domains_1,
        }
        a2 = {
            "attendee_id": str(uuid.uuid4()),
            "name": name_2,
            "email": email_2,
            "domains": domains_2,
        }
        attendees.extend([a1, a2])

        shared = list(set(domains_1) & set(domains_2))
        matches.append({
            "match_id": str(uuid.uuid4()),
            "attendee_1_id": a1["attendee_id"],
            "attendee_2_id": a2["attendee_id"],
            "shared_domains": shared,
        })

    return {"attendees": attendees, "matches": matches}


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _create_tables() -> None:
    """Create mock SignupTable and MatchTable in DynamoDB with composite keys."""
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


def _seed_data(attendees: list[dict], matches: list[dict]) -> None:
    """Insert attendees and matches into mock DynamoDB tables.

    Args:
        attendees: List of attendee dicts with attendee_id, name, email, domains.
        matches: List of match dicts with match_id, attendee_1_id,
            attendee_2_id, shared_domains.
    """
    dynamodb = boto3.resource("dynamodb", region_name="us-east-1")
    signup_table = dynamodb.Table("SignupTable")
    match_table = dynamodb.Table("MatchTable")

    for att in attendees:
        signup_table.put_item(
            Item={
                "event_id": TEST_EVENT_ID,
                "email": att["email"],
                "attendee_id": att["attendee_id"],
                "name": att["name"],
                "domains": att["domains"],
                "created_at": "2024-01-01T00:00:00.000000",
            }
        )

    for match in matches:
        match_table.put_item(
            Item={
                "event_id": TEST_EVENT_ID,
                "match_id": match["match_id"],
                "attendee_1_id": match["attendee_1_id"],
                "attendee_2_id": match["attendee_2_id"],
                "shared_domains": match["shared_domains"],
                "created_at": "2024-01-01T00:00:00.000000",
            }
        )


# ---------------------------------------------------------------------------
# Property tests
# ---------------------------------------------------------------------------


class TestResultsPiiExclusionProperty:
    """Property 9: Results page excludes PII.

    Feature: coffee-chat-matcher, Property 9: Results page excludes PII

    For any match result returned by the GET /results endpoint, the
    response should contain only attendee_id, initials, color, and
    domains for each attendee — never the attendee's name or email.

    Validates: Requirements 7.2
    """

    @given(scenario=_match_scenario())
    @settings(max_examples=10, deadline=None)
    def test_results_never_contain_name_or_email(self, scenario: dict) -> None:
        """It should return only attendee_id, initials, color, and domains — never name or email.

        **Validates: Requirements 7.2**
        """
        with mock_aws():
            # Arrange
            os.environ["SIGNUP_TABLE_NAME"] = "SignupTable"
            os.environ["MATCH_TABLE_NAME"] = "MatchTable"
            os.environ["AWS_DEFAULT_REGION"] = "us-east-1"
            os.environ["AWS_ACCESS_KEY_ID"] = "testing"
            os.environ["AWS_SECRET_ACCESS_KEY"] = "testing"
            os.environ["AWS_SECURITY_TOKEN"] = "testing"
            os.environ["AWS_SESSION_TOKEN"] = "testing"

            _create_tables()
            _seed_data(scenario["attendees"], scenario["matches"])

            # Act
            event = {"queryStringParameters": {"event_id": TEST_EVENT_ID}}
            response = handler(event, None)

            # Assert — handler returns 200
            assert response["statusCode"] == 200, (
                f"Expected 200 but got {response['statusCode']}: "
                f"{response['body']}"
            )

            body = json.loads(response["body"])
            assert "matches" in body

            for match in body["matches"]:
                for attendee_key in ("attendee_1", "attendee_2"):
                    attendee_data = match[attendee_key]

                    # Verify no PII fields are present
                    for pii_field in _PII_FIELDS:
                        assert pii_field not in attendee_data, (
                            f"PII field '{pii_field}' found in "
                            f"{attendee_key}: {attendee_data}"
                        )

                    # Verify only allowed fields are present
                    actual_fields = set(attendee_data.keys())
                    assert actual_fields == _ALLOWED_ATTENDEE_FIELDS, (
                        f"Unexpected fields in {attendee_key}: "
                        f"got {actual_fields}, "
                        f"expected {_ALLOWED_ATTENDEE_FIELDS}"
                    )
