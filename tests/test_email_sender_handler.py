"""Unit tests for backend.handlers.email_sender_handler module.

Tests cover payload deserialization, send_match_emails delegation,
malformed payload handling, and ClientError resilience for the
async email sender Lambda handler.

Requirements: 2.3, 3.2
"""

import logging
from unittest.mock import MagicMock, patch

import pytest
from botocore.exceptions import ClientError

from backend.handlers.email_sender_handler import handler
from backend.models import Attendee, MatchPair


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture(autouse=True)
def _aws_env(monkeypatch):
    """Set up AWS environment variables for mock services."""
    monkeypatch.setenv("SENDER_EMAIL", "sender@example.com")
    monkeypatch.setenv("AWS_DEFAULT_REGION", "us-east-1")
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "testing")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "testing")
    monkeypatch.setenv("POWERTOOLS_LOG_LEVEL", "DEBUG")


def _build_payload(
    matches=None,
    attendees_map=None,
    event_name="Test Event",
    email_template=None,
):
    """Build a valid email_sender_handler payload.

    Args:
        matches: List of match pair dicts.
        attendees_map: Dict mapping attendee_id to attendee dicts.
        event_name: Event name string.
        email_template: Optional email template dict.

    Returns:
        dict: A valid Lambda invocation payload.
    """
    if matches is None:
        matches = [
            {
                "match_id": "match-001",
                "attendee_1_id": "uuid-1",
                "attendee_2_id": "uuid-2",
                "shared_domains": ["Serverless"],
            },
        ]
    if attendees_map is None:
        attendees_map = {
            "uuid-1": {
                "attendee_id": "uuid-1",
                "name": "Alice Smith",
                "email": "alice@example.com",
                "domains": ["Serverless", "AI/ML"],
            },
            "uuid-2": {
                "attendee_id": "uuid-2",
                "name": "Bob Jones",
                "email": "bob@example.com",
                "domains": ["Serverless", "Security"],
            },
        }
    payload = {
        "matches": matches,
        "attendees_map": attendees_map,
        "event_name": event_name,
    }
    if email_template is not None:
        payload["email_template"] = email_template
    return payload


# ---------------------------------------------------------------------------
# Deserialization tests
# ---------------------------------------------------------------------------


class TestPayloadDeserialization:
    """Tests for correct deserialization of payload into Pydantic objects."""

    @patch("backend.handlers.email_sender_handler.send_match_emails")
    def test_it_should_deserialize_matches_into_match_pair_objects(
        self, mock_send,
    ):
        """It should convert match dicts into MatchPair Pydantic models."""
        mock_send.return_value = [
            {"attendee_id": "uuid-1", "success": True, "error": None},
            {"attendee_id": "uuid-2", "success": True, "error": None},
        ]

        result = handler(_build_payload(), None)

        assert result["statusCode"] == 200
        call_args = mock_send.call_args
        matches_arg = call_args.kwargs.get("matches") or call_args[0][0]
        assert len(matches_arg) == 1
        assert isinstance(matches_arg[0], MatchPair)
        assert matches_arg[0].match_id == "match-001"
        assert matches_arg[0].attendee_1_id == "uuid-1"
        assert matches_arg[0].attendee_2_id == "uuid-2"
        assert matches_arg[0].shared_domains == ["Serverless"]

    @patch("backend.handlers.email_sender_handler.send_match_emails")
    def test_it_should_deserialize_attendees_into_attendee_objects(
        self, mock_send,
    ):
        """It should convert attendee dicts into Attendee Pydantic models."""
        mock_send.return_value = [
            {"attendee_id": "uuid-1", "success": True, "error": None},
            {"attendee_id": "uuid-2", "success": True, "error": None},
        ]

        result = handler(_build_payload(), None)

        assert result["statusCode"] == 200
        call_args = mock_send.call_args
        attendees_arg = call_args.kwargs.get("attendees_map") or call_args[0][1]
        assert len(attendees_arg) == 2
        assert isinstance(attendees_arg["uuid-1"], Attendee)
        assert attendees_arg["uuid-1"].name == "Alice Smith"
        assert attendees_arg["uuid-1"].email == "alice@example.com"
        assert isinstance(attendees_arg["uuid-2"], Attendee)
        assert attendees_arg["uuid-2"].name == "Bob Jones"


# ---------------------------------------------------------------------------
# send_match_emails delegation tests
# ---------------------------------------------------------------------------


class TestSendMatchEmailsDelegation:
    """Tests for correct delegation to send_match_emails()."""

    @patch("backend.handlers.email_sender_handler.send_match_emails")
    def test_it_should_call_send_match_emails_with_correct_parameters(
        self, mock_send,
    ):
        """It should pass matches, attendees_map, event_name, and template."""
        mock_send.return_value = [
            {"attendee_id": "uuid-1", "success": True, "error": None},
            {"attendee_id": "uuid-2", "success": True, "error": None},
        ]
        template = {"subject": "Hi {recipient_name}", "body": "Hello"}
        payload = _build_payload(event_name="My Event", email_template=template)

        result = handler(payload, None)

        assert result["statusCode"] == 200
        mock_send.assert_called_once()
        call_kwargs = mock_send.call_args.kwargs
        assert call_kwargs["event_name"] == "My Event"
        assert call_kwargs["email_template"] == template
        assert len(call_kwargs["matches"]) == 1
        assert len(call_kwargs["attendees_map"]) == 2

    @patch("backend.handlers.email_sender_handler.send_match_emails")
    def test_it_should_return_success_and_failure_counts(self, mock_send):
        """It should report emails_sent and emails_failed in the response."""
        mock_send.return_value = [
            {"attendee_id": "uuid-1", "success": True, "error": None},
            {"attendee_id": "uuid-2", "success": False, "error": "SES error"},
        ]

        result = handler(_build_payload(), None)

        assert result["statusCode"] == 200
        assert result["body"]["emails_sent"] == 1
        assert result["body"]["emails_failed"] == 1

    @patch("backend.handlers.email_sender_handler.send_match_emails")
    def test_it_should_use_default_event_name_when_not_provided(
        self, mock_send,
    ):
        """It should fall back to default event name when key is absent."""
        mock_send.return_value = []
        payload = _build_payload()
        del payload["event_name"]

        handler(payload, None)

        call_kwargs = mock_send.call_args.kwargs
        assert call_kwargs["event_name"] == "Anda's Coffee Chat Matcher"


# ---------------------------------------------------------------------------
# Malformed payload tests
# ---------------------------------------------------------------------------


class TestMalformedPayloadHandling:
    """Tests for graceful handling of malformed payloads — no crash."""

    def test_it_should_return_400_when_matches_key_is_missing(self):
        """It should log error and return 400 when matches is absent."""
        payload = _build_payload()
        del payload["matches"]

        result = handler(payload, None)

        assert result["statusCode"] == 400
        assert "Missing" in result["body"] or "matches" in result["body"]

    def test_it_should_return_400_when_attendees_map_key_is_missing(self):
        """It should log error and return 400 when attendees_map is absent."""
        payload = _build_payload()
        del payload["attendees_map"]

        result = handler(payload, None)

        assert result["statusCode"] == 400

    def test_it_should_return_400_when_matches_is_not_a_list(self):
        """It should return 400 when matches has wrong type."""
        payload = _build_payload(matches="not-a-list")

        result = handler(payload, None)

        assert result["statusCode"] == 400

    def test_it_should_return_400_when_attendees_map_is_not_a_dict(self):
        """It should return 400 when attendees_map has wrong type."""
        payload = _build_payload(attendees_map=["not", "a", "dict"])

        result = handler(payload, None)

        assert result["statusCode"] == 400

    def test_it_should_return_400_when_match_dict_has_missing_fields(self):
        """It should return 400 when a match dict lacks required keys."""
        bad_match = {"match_id": "m-1"}  # missing attendee ids and domains
        payload = _build_payload(matches=[bad_match])

        result = handler(payload, None)

        assert result["statusCode"] == 400

    def test_it_should_return_400_when_attendee_dict_has_missing_fields(self):
        """It should return 400 when an attendee dict lacks required keys."""
        bad_attendee_map = {"uuid-1": {"name": "Alice"}}  # missing fields
        payload = _build_payload(attendees_map=bad_attendee_map)

        result = handler(payload, None)

        assert result["statusCode"] == 400

    def test_it_should_return_400_when_payload_is_not_a_dict(self):
        """It should return 400 when the event is not a dict at all."""
        result = handler("just a string", None)

        assert result["statusCode"] == 400

    def test_it_should_not_crash_on_none_payload(self):
        """It should return 400 gracefully when event is None."""
        result = handler(None, None)

        assert result["statusCode"] == 400


# ---------------------------------------------------------------------------
# ClientError handling tests
# ---------------------------------------------------------------------------


class TestClientErrorHandling:
    """Tests for ClientError from SES being caught and logged."""

    @patch("backend.handlers.email_sender_handler.send_match_emails")
    def test_it_should_catch_client_error_and_return_500(self, mock_send):
        """It should catch ClientError from SES and return 500 without crash."""
        mock_send.side_effect = ClientError(
            error_response={
                "Error": {
                    "Code": "MessageRejected",
                    "Message": "Email address is not verified.",
                },
            },
            operation_name="SendEmail",
        )

        result = handler(_build_payload(), None)

        assert result["statusCode"] == 500
        assert "failed" in result["body"].lower()

    @patch("backend.handlers.email_sender_handler.send_match_emails")
    def test_it_should_log_client_error_message(self, mock_send, caplog):
        """It should log the ClientError message for debugging."""
        mock_send.side_effect = ClientError(
            error_response={
                "Error": {
                    "Code": "Throttling",
                    "Message": "Rate exceeded",
                },
            },
            operation_name="SendEmail",
        )

        with caplog.at_level(logging.ERROR):
            handler(_build_payload(), None)

        assert any("Rate exceeded" in r.message for r in caplog.records)

    @patch("backend.handlers.email_sender_handler.send_match_emails")
    def test_it_should_catch_unexpected_exceptions_and_return_500(
        self, mock_send,
    ):
        """It should catch any unhandled exception and return 500."""
        mock_send.side_effect = RuntimeError("Unexpected boom")

        result = handler(_build_payload(), None)

        assert result["statusCode"] == 500
        assert "error" in result["body"].lower()
