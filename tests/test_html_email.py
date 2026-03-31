"""Unit tests for HTML email template rendering and multipart SES sending.

Tests cover:
- render_template returns HTML body when body_html_template is provided
- render_template returns None for HTML when no template given
- SES send_email includes Html body part when body_html is present
- EmailTemplate model validates body_html field
"""

import json
from unittest.mock import MagicMock, patch

import pytest
from pydantic import ValidationError

from backend.email_html_template import DEFAULT_EMAIL_HTML_BODY
from backend.email_service import render_template, send_match_emails
from backend.models import (
    Attendee,
    DEFAULT_EMAIL_TEMPLATE,
    EmailTemplate,
    MatchPair,
)


class TestRenderTemplateHtml:
    """Tests for HTML body rendering in render_template."""

    def test_renders_html_body_with_placeholders(self) -> None:
        """It should substitute placeholders in the HTML body template."""
        html_tpl = "<p>Hello {recipient_name}, meet {partner_name}</p>"
        subject, body, body_html = render_template(
            subject_template="Subject",
            body_template="Plain body",
            recipient_name="Alice",
            partner_name="Bob",
            partner_email="bob@example.com",
            shared_domains=["AI/ML"],
            event_name="Summit",
            body_html_template=html_tpl,
        )
        assert body_html == "<p>Hello Alice, meet Bob</p>"
        assert subject == "Subject"
        assert body == "Plain body"

    def test_returns_none_when_no_html_template(self) -> None:
        """It should return None for body_html when no HTML template given."""
        subject, body, body_html = render_template(
            subject_template="Sub",
            body_template="Body",
            recipient_name="Alice",
            partner_name="Bob",
            partner_email="bob@example.com",
            shared_domains=[],
            event_name="Test",
        )
        assert body_html is None

    def test_default_template_has_body_html(self) -> None:
        """It should include body_html in the default email template."""
        assert "body_html" in DEFAULT_EMAIL_TEMPLATE
        assert len(DEFAULT_EMAIL_TEMPLATE["body_html"]) > 0


class TestSendMatchEmailsHtml:
    """Tests for multipart HTML+text SES sending."""

    @patch.dict("os.environ", {"SENDER_EMAIL": "sender@example.com"})
    @patch("backend.email_service.boto3")
    def test_sends_html_and_text_body(self, mock_boto3: MagicMock) -> None:
        """It should include both Html and Text in the SES Body."""
        mock_ses = MagicMock()
        mock_boto3.client.return_value = mock_ses

        matches = [
            MatchPair(
                match_id="m1",
                attendee_1_id="a1",
                attendee_2_id="a2",
                shared_domains=["AI/ML"],
            ),
        ]
        attendees = {
            "a1": Attendee(
                attendee_id="a1",
                name="Alice",
                email="alice@example.com",
                domains=["AI/ML"],
            ),
            "a2": Attendee(
                attendee_id="a2",
                name="Bob",
                email="bob@example.com",
                domains=["AI/ML"],
            ),
        }
        template = {
            "subject": "Match @{event_name}",
            "body": "Hi {recipient_name}",
            "body_html": "<p>Hi {recipient_name}</p>",
        }

        results = send_match_emails(
            matches, attendees, event_name="Summit", email_template=template,
        )

        assert len(results) == 2
        assert all(r["success"] for r in results)

        call_args = mock_ses.send_email.call_args_list[0]
        ses_body = call_args[1]["Message"]["Body"]
        assert "Text" in ses_body
        assert "Html" in ses_body
        assert ses_body["Html"]["Data"] == "<p>Hi Alice</p>"

    @patch.dict("os.environ", {"SENDER_EMAIL": "sender@example.com"})
    @patch("backend.email_service.boto3")
    def test_sends_text_only_without_html(
        self, mock_boto3: MagicMock,
    ) -> None:
        """It should send text-only when no body_html in template."""
        mock_ses = MagicMock()
        mock_boto3.client.return_value = mock_ses

        matches = [
            MatchPair(
                match_id="m1",
                attendee_1_id="a1",
                attendee_2_id="a2",
                shared_domains=["AI/ML"],
            ),
        ]
        attendees = {
            "a1": Attendee(
                attendee_id="a1",
                name="Alice",
                email="alice@example.com",
                domains=["AI/ML"],
            ),
            "a2": Attendee(
                attendee_id="a2",
                name="Bob",
                email="bob@example.com",
                domains=["AI/ML"],
            ),
        }
        template = {
            "subject": "Match",
            "body": "Hi {recipient_name}",
        }

        send_match_emails(
            matches, attendees, event_name="Summit", email_template=template,
        )

        call_args = mock_ses.send_email.call_args_list[0]
        ses_body = call_args[1]["Message"]["Body"]
        assert "Text" in ses_body
        assert "Html" not in ses_body


class TestEmailTemplateModelHtml:
    """Tests for the body_html field on EmailTemplate model."""

    def test_accepts_valid_body_html(self) -> None:
        """It should accept a valid HTML body string."""
        tmpl = EmailTemplate(
            subject="Test",
            body="Plain text",
            body_html="<p>Hello</p>",
        )
        assert tmpl.body_html == "<p>Hello</p>"

    def test_body_html_is_optional(self) -> None:
        """It should allow body_html to be omitted."""
        tmpl = EmailTemplate(subject="Test", body="Plain text")
        assert tmpl.body_html is None

    def test_rejects_body_html_over_20000_chars(self) -> None:
        """It should reject HTML body exceeding 20000 characters."""
        with pytest.raises(ValidationError, match="20000"):
            EmailTemplate(
                subject="Test",
                body="Plain text",
                body_html="x" * 20001,
            )
