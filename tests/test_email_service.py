"""Unit tests for the email service module.

Tests cover expected-use, edge-case, and failure-case scenarios for
send_match_emails and helper functions.
"""

import logging
import os
from unittest.mock import MagicMock, patch

import boto3
import pytest
from botocore.exceptions import ClientError
from moto import mock_aws

from backend.email_service import (
    _build_email_body,
    _mask_email,
    send_match_emails,
)
from backend.models import Attendee, MatchPair


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture()
def sender_env(monkeypatch: pytest.MonkeyPatch) -> str:
    """Set the SENDER_EMAIL environment variable for tests."""
    sender = "noreply@coffeechat.example.com"
    monkeypatch.setenv("SENDER_EMAIL", sender)
    return sender


@pytest.fixture()
def sample_attendees() -> dict[str, Attendee]:
    """Return a small attendees_map with two attendees."""
    return {
        "a1": Attendee(
            attendee_id="a1",
            name="Alice",
            email="alice@example.com",
            domains=["Serverless", "AI/ML"],
        ),
        "a2": Attendee(
            attendee_id="a2",
            name="Bob",
            email="bob@example.com",
            domains=["Serverless", "Security"],
        ),
    }


@pytest.fixture()
def sample_match() -> MatchPair:
    """Return a single MatchPair linking a1 and a2."""
    return MatchPair(
        match_id="m1",
        attendee_1_id="a1",
        attendee_2_id="a2",
        shared_domains=["Serverless"],
    )


@pytest.fixture()
def ses_verified(sender_env: str) -> None:
    """Verify the sender email identity in the mocked SES."""
    client = boto3.client("ses", region_name="us-east-1")
    client.verify_email_identity(EmailAddress=sender_env)


# ---------------------------------------------------------------------------
# _mask_email tests
# ---------------------------------------------------------------------------


class TestMaskEmail:
    """Tests for the _mask_email helper."""

    def test_it_should_mask_typical_email(self) -> None:
        """Standard email has local part masked after first char."""
        assert _mask_email("alice@example.com") == "a****@example.com"

    def test_it_should_handle_single_char_local(self) -> None:
        """Single-character local part produces no asterisks."""
        assert _mask_email("a@example.com") == "a@example.com"

    def test_it_should_return_fallback_for_invalid_email(self) -> None:
        """Non-email strings get a fully masked fallback."""
        assert _mask_email("not-an-email") == "***@***"


# ---------------------------------------------------------------------------
# _build_email_body tests
# ---------------------------------------------------------------------------


class TestBuildEmailBody:
    """Tests for the _build_email_body helper."""

    def test_it_should_include_partner_details_in_french(self) -> None:
        """Body contains partner name, email, shared domains, and event name."""
        body = _build_email_body(
            recipient_name="Alice",
            partner_name="Bob",
            partner_email="bob@example.com",
            shared_domains=["Serverless", "AI/ML"],
        )
        assert "Bob" in body
        assert "bob@example.com" in body
        assert "Serverless" in body
        assert "AI/ML" in body
        assert "Alice" in body
        assert "Anda's Coffee Chat Matcher" in body
        assert "Bonjour" in body

    def test_it_should_use_custom_event_name(self) -> None:
        """Body contains the custom event name when provided."""
        body = _build_email_body(
            recipient_name="Alice",
            partner_name="Bob",
            partner_email="bob@example.com",
            shared_domains=["Serverless"],
            event_name="AWS Summit Paris",
        )
        assert "AWS Summit Paris" in body

    def test_it_should_handle_empty_shared_domains(self) -> None:
        """Empty shared domains list renders as 'Aucun'."""
        body = _build_email_body(
            recipient_name="Alice",
            partner_name="Bob",
            partner_email="bob@example.com",
            shared_domains=[],
        )
        assert "Aucun" in body


# ---------------------------------------------------------------------------
# send_match_emails tests — expected use
# ---------------------------------------------------------------------------


class TestSendMatchEmailsExpected:
    """Expected-use tests for send_match_emails."""

    @mock_aws
    def test_it_should_send_two_emails_per_match(
        self,
        sender_env: str,
        sample_attendees: dict[str, Attendee],
        sample_match: MatchPair,
    ) -> None:
        """Each match pair produces exactly 2 successful results."""
        client = boto3.client("ses", region_name="us-east-1")
        client.verify_email_identity(EmailAddress=sender_env)

        results = send_match_emails([sample_match], sample_attendees)

        assert len(results) == 2
        assert all(r["success"] is True for r in results)
        assert {r["attendee_id"] for r in results} == {"a1", "a2"}

    @mock_aws
    def test_it_should_return_empty_list_for_no_matches(
        self,
        sender_env: str,
        sample_attendees: dict[str, Attendee],
    ) -> None:
        """No matches produces an empty results list."""
        client = boto3.client("ses", region_name="us-east-1")
        client.verify_email_identity(EmailAddress=sender_env)

        results = send_match_emails([], sample_attendees)

        assert results == []


# ---------------------------------------------------------------------------
# send_match_emails tests — edge cases
# ---------------------------------------------------------------------------


class TestSendMatchEmailsEdgeCases:
    """Edge-case tests for send_match_emails."""

    @mock_aws
    def test_it_should_handle_missing_attendee_in_map(
        self,
        sender_env: str,
        sample_match: MatchPair,
    ) -> None:
        """Missing attendee in the map produces failure results."""
        client = boto3.client("ses", region_name="us-east-1")
        client.verify_email_identity(EmailAddress=sender_env)

        results = send_match_emails([sample_match], {})

        assert len(results) >= 1
        assert all(r["success"] is False for r in results)

    @mock_aws
    def test_it_should_handle_multiple_matches(
        self,
        sender_env: str,
    ) -> None:
        """Multiple match pairs each produce 2 emails."""
        client = boto3.client("ses", region_name="us-east-1")
        client.verify_email_identity(EmailAddress=sender_env)

        attendees_map = {
            f"a{i}": Attendee(
                attendee_id=f"a{i}",
                name=f"User{i}",
                email=f"user{i}@example.com",
                domains=["Serverless", "Security"],
            )
            for i in range(1, 5)
        }
        matches = [
            MatchPair(
                match_id="m1",
                attendee_1_id="a1",
                attendee_2_id="a2",
                shared_domains=["Serverless"],
            ),
            MatchPair(
                match_id="m2",
                attendee_1_id="a3",
                attendee_2_id="a4",
                shared_domains=["Security"],
            ),
        ]

        results = send_match_emails(matches, attendees_map)

        assert len(results) == 4
        assert all(r["success"] is True for r in results)


# ---------------------------------------------------------------------------
# send_match_emails tests — failure cases
# ---------------------------------------------------------------------------


class TestSendMatchEmailsFailures:
    """Failure-case tests for send_match_emails."""

    def test_it_should_log_and_continue_on_ses_client_error(
        self,
        sender_env: str,
        sample_attendees: dict[str, Attendee],
        sample_match: MatchPair,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        """SES ClientError is logged and does not raise."""
        mock_ses = MagicMock()
        mock_ses.send_email.side_effect = ClientError(
            {"Error": {"Code": "MessageRejected", "Message": "Boom"}},
            "SendEmail",
        )

        with patch("backend.email_service.boto3") as mock_boto3:
            mock_boto3.client.return_value = mock_ses

            with caplog.at_level(logging.ERROR):
                results = send_match_emails(
                    [sample_match], sample_attendees
                )

        assert len(results) == 2
        assert all(r["success"] is False for r in results)
        assert all(r["error"] is not None for r in results)
        # Verify masked email appears in logs, not raw email
        assert "alice@example.com" not in caplog.text
        assert "a****@example.com" in caplog.text

    def test_it_should_not_log_raw_email_on_failure(
        self,
        sender_env: str,
        sample_attendees: dict[str, Attendee],
        sample_match: MatchPair,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        """Raw email addresses never appear in log output."""
        mock_ses = MagicMock()
        mock_ses.send_email.side_effect = ClientError(
            {"Error": {"Code": "Throttling", "Message": "Rate exceeded"}},
            "SendEmail",
        )

        with patch("backend.email_service.boto3") as mock_boto3:
            mock_boto3.client.return_value = mock_ses

            with caplog.at_level(logging.ERROR):
                send_match_emails([sample_match], sample_attendees)

        assert "bob@example.com" not in caplog.text
        assert "b**@example.com" in caplog.text
