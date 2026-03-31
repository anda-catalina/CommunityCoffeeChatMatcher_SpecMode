"""Property-based tests for signup persistence round-trip.

Feature: coffee-chat-matcher, Property 3: Signup persistence round-trip

Validates: Requirements 1.6, 4.1
"""

import json
import os
import string

import boto3
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from moto import mock_aws

from backend.handlers.signup_handler import handler
from backend.models import VALID_DOMAINS


TEST_EVENT_ID = "evt-signup-prop"


# ---------------------------------------------------------------------------
# Strategies
# ---------------------------------------------------------------------------

_EMAIL_LOCAL_CHARS = string.ascii_lowercase + string.digits + "._+-"


def _valid_name_strategy() -> st.SearchStrategy[str]:
    """Generate valid names: non-empty strings of 1-100 printable chars.

    Avoids characters that would be stripped by sanitization (angle
    brackets, leading/trailing whitespace) so the round-trip comparison
    is straightforward.
    """
    return st.text(
        alphabet=st.characters(
            whitelist_categories=("L", "N", "P", "S", "Z"),
            blacklist_characters="<>",
        ),
        min_size=1,
        max_size=100,
    ).filter(lambda s: 0 < len(s.strip()) <= 100)


def _valid_email_strategy() -> st.SearchStrategy[str]:
    """Generate syntactically valid email addresses ≤254 chars."""
    local = st.text(
        alphabet=_EMAIL_LOCAL_CHARS,
        min_size=1,
        max_size=40,
    ).filter(lambda s: not s.startswith(".") and not s.endswith(".") and ".." not in s)
    domain_label = st.text(
        alphabet=string.ascii_lowercase + string.digits,
        min_size=1,
        max_size=20,
    )
    tld = st.sampled_from(["com", "org", "net", "io", "dev"])
    return st.builds(
        lambda l, d, t: f"{l}@{d}.{t}",
        local,
        domain_label,
        tld,
    ).filter(lambda e: len(e) <= 254)


def _valid_domains_strategy() -> st.SearchStrategy[list[str]]:
    """Generate a list of 2-8 unique domains from VALID_DOMAINS."""
    return st.lists(
        st.sampled_from(VALID_DOMAINS),
        min_size=2,
        max_size=8,
        unique=True,
    )


def _valid_signup_strategy() -> st.SearchStrategy[dict]:
    """Generate a complete valid signup dict."""
    return st.fixed_dictionaries(
        {
            "name": _valid_name_strategy(),
            "email": _valid_email_strategy(),
            "domains": _valid_domains_strategy(),
        }
    )


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _create_signup_table() -> None:
    """Create the mock SignupTable in DynamoDB with composite key."""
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


def _create_event_config_table() -> None:
    """Create the mock EventConfigTable in DynamoDB."""
    dynamodb = boto3.resource("dynamodb", region_name="us-east-1")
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


def _make_event(body: dict) -> dict:
    """Build a minimal API Gateway proxy event.

    Args:
        body: Request body dict to JSON-serialize.

    Returns:
        dict: API Gateway proxy event.
    """
    body_with_event = {**body, "event_id": TEST_EVENT_ID}
    return {"body": json.dumps(body_with_event)}


# ---------------------------------------------------------------------------
# Property tests
# ---------------------------------------------------------------------------


class TestSignupPersistenceProperty:
    """Property 3: Signup persistence round-trip.

    Feature: coffee-chat-matcher, Property 3: Signup persistence round-trip

    For any valid signup request, after storing the attendee record,
    retrieving the record should include the same attendee_id, name,
    and domains as the original submission.

    Validates: Requirements 1.6, 4.1
    """

    @given(data=_valid_signup_strategy())
    @settings(max_examples=10, deadline=None)
    def test_signup_round_trip_preserves_data(self, data: dict) -> None:
        """It should persist and retrieve attendee_id, name, and domains consistently.

        **Validates: Requirements 1.6, 4.1**
        """
        with mock_aws():
            # Arrange
            os.environ["SIGNUP_TABLE_NAME"] = "SignupTable"
            os.environ["EVENT_CONFIG_TABLE_NAME"] = "EventConfigTable"
            os.environ["AWS_DEFAULT_REGION"] = "us-east-1"
            os.environ["AWS_ACCESS_KEY_ID"] = "testing"
            os.environ["AWS_SECRET_ACCESS_KEY"] = "testing"
            os.environ["AWS_SECURITY_TOKEN"] = "testing"
            os.environ["AWS_SESSION_TOKEN"] = "testing"
            _create_signup_table()
            _create_event_config_table()

            event = _make_event(data)

            # Act
            response = handler(event, None)

            # Assert — handler returns 201
            assert response["statusCode"] == 201, (
                f"Expected 201 but got {response['statusCode']}: "
                f"{response['body']}"
            )

            response_body = json.loads(response["body"])
            returned_attendee_id = response_body["attendee_id"]

            # Retrieve the record from DynamoDB
            table = boto3.resource(
                "dynamodb", region_name="us-east-1"
            ).Table("SignupTable")
            db_response = table.get_item(Key={"event_id": TEST_EVENT_ID, "email": data["email"]})

            assert "Item" in db_response, (
                f"Record not found for email {data['email']}"
            )

            item = db_response["Item"]

            # Verify round-trip consistency
            assert item["attendee_id"] == returned_attendee_id
            assert item["name"] == data["name"].strip()
            assert item["domains"] == data["domains"]
