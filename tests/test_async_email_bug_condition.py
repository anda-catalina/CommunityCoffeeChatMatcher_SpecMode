"""Property-based bug condition exploration test for async email matching.

Feature: async-email-matching, Property 1: Bug Condition
Synchronous Email Sending Blocks match_handler

**Validates: Requirements 1.1, 1.2, 2.1, 2.2**

This test encodes the EXPECTED (fixed) behavior: for large attendee lists
(>=100), the match_handler should NOT call send_match_emails() inline and
SHOULD invoke a separate email_sender Lambda asynchronously.

On UNFIXED code this test is EXPECTED TO FAIL, confirming the bug exists.
"""

import json
import string
import uuid
from math import ceil
from unittest.mock import MagicMock, patch

import boto3
import pytest
from hypothesis import given, settings, assume, HealthCheck, Phase
from hypothesis import strategies as st
from moto import mock_aws

from backend.handlers.match_handler import handler
from backend.models import Attendee, VALID_DOMAINS


# ---------------------------------------------------------------------------
# Bug condition function
# ---------------------------------------------------------------------------

BUG_THRESHOLD = 100


def is_bug_condition(attendees: list) -> bool:
    """Return True when the attendee count triggers the timeout bug.

    The bug manifests when estimated_email_time + overhead > 29 seconds.
    With ~0.15s per SES send and 3s overhead, this occurs at >=100 attendees.

    Args:
        attendees: List of attendees in the event.

    Returns:
        bool: True if the bug condition holds.
    """
    email_count = len(attendees)
    estimated_email_time = email_count * 0.15
    overhead = 3
    return (overhead + estimated_email_time) > 29


# ---------------------------------------------------------------------------
# Strategies
# ---------------------------------------------------------------------------

_EMAIL_LOCAL_CHARS = string.ascii_lowercase + string.digits


def _attendee_strategy() -> st.SearchStrategy[Attendee]:
    """Generate a random Attendee with valid fields."""
    name = st.text(
        alphabet=string.ascii_letters,
        min_size=2,
        max_size=20,
    )
    local = st.text(
        alphabet=_EMAIL_LOCAL_CHARS,
        min_size=3,
        max_size=12,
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


def _bug_condition_attendee_list() -> st.SearchStrategy[list[Attendee]]:
    """Generate attendee lists of size 2-300.

    The test will use assume() to filter for bug-condition lists (>=100).
    """
    return st.lists(
        _attendee_strategy(),
        min_size=BUG_THRESHOLD,
        max_size=150,
    )


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

TEST_EVENT_ID = "evt-bug-condition-001"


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


def _seed_attendees(attendees: list[Attendee]) -> None:
    """Insert generated attendees into the mock SignupTable."""
    table = boto3.resource("dynamodb", region_name="us-east-1").Table(
        "SignupTable"
    )
    seen_emails: set[str] = set()
    for att in attendees:
        # Ensure unique emails for the DynamoDB range key
        email = att.email
        if email in seen_emails:
            email = f"{uuid.uuid4().hex[:8]}@test.com"
        seen_emails.add(email)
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


def _verify_ses() -> None:
    """Verify sender email identity in mock SES."""
    ses = boto3.client("ses", region_name="us-east-1")
    ses.verify_email_identity(EmailAddress="sender@example.com")


def _build_event() -> dict:
    """Build an API Gateway proxy event with the test event_id."""
    return {"body": json.dumps({"event_id": TEST_EVENT_ID})}


# ---------------------------------------------------------------------------
# Property test — Bug Condition Exploration
# ---------------------------------------------------------------------------


class TestAsyncEmailBugCondition:
    """Property 1: Bug Condition — Synchronous Email Sending Blocks match_handler.

    **Validates: Requirements 1.1, 1.2, 2.1, 2.2**

    For attendee lists where isBugCondition is true (>=100 attendees),
    the EXPECTED behavior is:
    - send_match_emails is NOT called inline (call_count == 0)
    - lambda_client.invoke IS called with InvocationType='Event'
    - Handler returns 200 with non-empty matches

    On UNFIXED code, this test FAILS because send_match_emails IS called
    synchronously and no async Lambda invocation occurs.
    """

    @given(attendees=_bug_condition_attendee_list())
    @settings(max_examples=5, deadline=None, suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much], phases=[Phase.explicit, Phase.generate])
    @mock_aws
    def test_large_event_uses_async_email_invocation(
        self, attendees: list[Attendee],
    ) -> None:
        """It should invoke email_sender Lambda async instead of calling
        send_match_emails inline for large attendee lists.

        **Validates: Requirements 1.1, 1.2, 2.1, 2.2**
        """
        # Strategy already guarantees min_size=BUG_THRESHOLD, no assume needed

        # Set up environment
        import os
        os.environ["SIGNUP_TABLE_NAME"] = "SignupTable"
        os.environ["MATCH_TABLE_NAME"] = "MatchTable"
        os.environ["EVENT_CONFIG_TABLE_NAME"] = "EventConfigTable"
        os.environ["SENDER_EMAIL"] = "sender@example.com"
        os.environ["AWS_DEFAULT_REGION"] = "us-east-1"
        os.environ["EMAIL_SENDER_FUNCTION_NAME"] = "email-sender-lambda"

        _create_tables()
        _verify_ses()
        _seed_attendees(attendees)

        # Patch send_match_emails at its source to track if it's called inline
        # (the fixed match_handler no longer imports send_match_emails directly)
        with patch(
            "backend.email_service.send_match_emails"
        ) as mock_send_emails:
            # Patch boto3.client to intercept lambda client creation
            original_boto3_client = boto3.client

            mock_lambda_client = MagicMock()
            mock_lambda_client.invoke.return_value = {
                "StatusCode": 202,
                "Payload": "",
            }

            def patched_client(service_name, **kwargs):
                if service_name == "lambda":
                    return mock_lambda_client
                return original_boto3_client(service_name, **kwargs)

            with patch("boto3.client", side_effect=patched_client):
                result = handler(_build_event(), None)

        # Assert handler returns 200 with matches
        assert result["statusCode"] == 200, (
            f"Expected 200 but got {result['statusCode']}: "
            f"{result.get('body', '')}"
        )
        body = json.loads(result["body"])
        assert len(body["matches"]) > 0, (
            f"Expected non-empty matches for {len(attendees)} attendees"
        )

        # Assert send_match_emails was NOT called inline
        assert mock_send_emails.call_count == 0, (
            f"Bug confirmed: send_match_emails was called inline "
            f"({mock_send_emails.call_count} times) for "
            f"{len(attendees)} attendees. Expected async invocation."
        )

        # Assert lambda_client.invoke was called with async invocation
        mock_lambda_client.invoke.assert_called()
        invoke_call = mock_lambda_client.invoke.call_args
        assert invoke_call.kwargs.get("InvocationType") == "Event" or (
            len(invoke_call.args) == 0
            and invoke_call.kwargs.get("InvocationType") == "Event"
        ), (
            f"Bug confirmed: lambda_client.invoke was not called with "
            f"InvocationType='Event' for {len(attendees)} attendees."
        )
