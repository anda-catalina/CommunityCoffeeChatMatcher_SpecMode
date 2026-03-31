"""Property-based tests for duplicate email prevention.

Feature: coffee-chat-matcher, Property 4: Duplicate email prevention

Validates: Requirements 3.1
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


TEST_EVENT_ID = "evt-dup-prop"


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


def _valid_domains_strategy() -> st.SearchStrategy[list]:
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


def _get_table_item_count(table_name: str) -> int:
    """Return the total number of items in a DynamoDB table via scan.

    Args:
        table_name: Name of the DynamoDB table to scan.

    Returns:
        int: Total number of items in the table.
    """
    table = boto3.resource("dynamodb", region_name="us-east-1").Table(table_name)
    response = table.scan(Select="COUNT")
    return response["Count"]


def _get_table_item(table_name: str, email: str) -> dict:
    """Retrieve a single item from DynamoDB by email key.

    Args:
        table_name: Name of the DynamoDB table.
        email: Email address used as the partition key.

    Returns:
        dict: The stored item, or an empty dict if not found.
    """
    table = boto3.resource("dynamodb", region_name="us-east-1").Table(table_name)
    response = table.get_item(Key={"event_id": TEST_EVENT_ID, "email": email})
    return response.get("Item", {})


# ---------------------------------------------------------------------------
# Property tests
# ---------------------------------------------------------------------------


class TestDuplicateEmailPreventionProperty:
    """Property 4: Duplicate email prevention.

    Feature: coffee-chat-matcher, Property 4: Duplicate email prevention

    For any email address that already exists in the Signup_Table,
    submitting a second signup with the same email should be rejected
    with a 409 status, and the total number of attendees should remain
    unchanged.

    Validates: Requirements 3.1
    """

    @given(
        first=_valid_signup_strategy(),
        second_name=_valid_name_strategy(),
        second_domains=_valid_domains_strategy(),
    )
    @settings(max_examples=10, deadline=None)
    def test_duplicate_email_returns_409_and_count_unchanged(
        self,
        first: dict,
        second_name: str,
        second_domains: list,
    ) -> None:
        """It should reject a duplicate email with 409 and leave the table count at 1.

        **Validates: Requirements 3.1**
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

            # Act — first signup (should succeed)
            first_response = handler(_make_event(first), None)

            # Assert — first signup returns 201
            assert first_response["statusCode"] == 201, (
                f"Expected 201 for first signup but got "
                f"{first_response['statusCode']}: {first_response['body']}"
            )

            # Build second signup with the same email but different name/domains
            second = {
                "name": second_name,
                "email": first["email"],
                "domains": second_domains,
            }

            # Act — second signup with same email (should be rejected)
            second_response = handler(_make_event(second), None)

            # Assert — second signup returns 409
            assert second_response["statusCode"] == 409, (
                f"Expected 409 for duplicate email but got "
                f"{second_response['statusCode']}: {second_response['body']}"
            )

            second_body = json.loads(second_response["body"])
            assert "error" in second_body, (
                "409 response should contain an 'error' field"
            )

            # Assert — table still contains exactly 1 record
            count = _get_table_item_count("SignupTable")
            assert count == 1, (
                f"Expected 1 attendee in table after duplicate attempt, got {count}"
            )

    @given(
        first=_valid_signup_strategy(),
        second_name=_valid_name_strategy(),
        second_domains=_valid_domains_strategy(),
    )
    @settings(max_examples=10, deadline=None)
    def test_duplicate_email_original_record_unchanged(
        self,
        first: dict,
        second_name: str,
        second_domains: list,
    ) -> None:
        """It should leave the original attendee record unchanged after a duplicate attempt.

        **Validates: Requirements 3.1**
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

            # Act — first signup
            first_response = handler(_make_event(first), None)
            assert first_response["statusCode"] == 201

            first_body = json.loads(first_response["body"])
            original_attendee_id = first_body["attendee_id"]

            # Capture original record before duplicate attempt
            original_item = _get_table_item("SignupTable", first["email"])

            # Act — duplicate signup attempt
            second = {
                "name": second_name,
                "email": first["email"],
                "domains": second_domains,
            }
            handler(_make_event(second), None)

            # Assert — original record is unchanged after duplicate attempt
            item_after = _get_table_item("SignupTable", first["email"])

            assert item_after["attendee_id"] == original_attendee_id, (
                "attendee_id should not change after a duplicate attempt"
            )
            assert item_after["name"] == original_item["name"], (
                "name should not change after a duplicate attempt"
            )
            assert item_after["domains"] == original_item["domains"], (
                "domains should not change after a duplicate attempt"
            )
