"""Property-based tests for email failure logging.

Feature: coffee-chat-matcher, Property 11: Email failure logging

Validates: Requirements 8.3
"""

import logging
import os
import string
import uuid
from unittest.mock import MagicMock, patch

from botocore.exceptions import ClientError
from hypothesis import given, settings
from hypothesis import strategies as st

from backend.email_service import send_match_emails
from backend.models import Attendee, MatchPair, VALID_DOMAINS


# ---------------------------------------------------------------------------
# Strategies
# ---------------------------------------------------------------------------


@st.composite
def _match_list_strategy(
    draw: st.DrawFn,
    min_pairs: int = 1,
    max_pairs: int = 10,
) -> tuple[list[MatchPair], dict[str, Attendee]]:
    """Generate match pairs with globally unique attendee IDs and emails.

    Args:
        draw: Hypothesis draw function.
        min_pairs: Minimum number of match pairs.
        max_pairs: Maximum number of match pairs.

    Returns:
        tuple: (matches, attendees_map) with unique attendees.
    """
    num_pairs = draw(st.integers(min_value=min_pairs, max_value=max_pairs))
    matches: list[MatchPair] = []
    attendees_map: dict[str, Attendee] = {}

    name_st = st.text(
        alphabet=string.ascii_letters + " ",
        min_size=1,
        max_size=50,
    ).filter(lambda s: len(s.strip()) > 0)
    domains_st = st.lists(
        st.sampled_from(VALID_DOMAINS),
        min_size=2,
        max_size=8,
        unique=True,
    )

    for i in range(num_pairs):
        name1 = draw(name_st).strip()
        name2 = draw(name_st).strip()
        domains1 = draw(domains_st)
        domains2 = draw(domains_st)

        a1 = Attendee(
            attendee_id=str(uuid.uuid4()),
            name=name1,
            email=f"user{i * 2}@test.com",
            domains=domains1,
        )
        a2 = Attendee(
            attendee_id=str(uuid.uuid4()),
            name=name2,
            email=f"user{i * 2 + 1}@test.com",
            domains=domains2,
        )
        shared = sorted(set(domains1) & set(domains2))
        match = MatchPair(
            match_id=str(uuid.uuid4()),
            attendee_1_id=a1.attendee_id,
            attendee_2_id=a2.attendee_id,
            shared_domains=shared,
        )
        matches.append(match)
        attendees_map[a1.attendee_id] = a1
        attendees_map[a2.attendee_id] = a2

    return matches, attendees_map


_SES_ERROR_CODES = st.sampled_from(
    ["MessageRejected", "Throttling", "AccountSendingPaused"]
)

_SES_ERROR_MESSAGES = st.sampled_from(
    [
        "Email address is not verified",
        "Rate exceeded",
        "Account sending paused",
        "Daily sending quota exceeded",
    ]
)


# ---------------------------------------------------------------------------
# Log capture helper
# ---------------------------------------------------------------------------


class _LogCapture(logging.Handler):
    """Simple log handler that captures LogRecord objects in a list."""

    def __init__(self) -> None:
        super().__init__()
        self.records: list[logging.LogRecord] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.records.append(record)

    def clear(self) -> None:
        self.records.clear()


def _run_with_ses_failure(
    matches: list[MatchPair],
    attendees_map: dict[str, Attendee],
    side_effect: object,
) -> tuple[list[dict], list[logging.LogRecord]]:
    """Run send_match_emails with a mocked SES and capture log records.

    Args:
        matches: List of MatchPair objects.
        attendees_map: Mapping of attendee_id to Attendee.
        side_effect: The side_effect to set on mock_ses.send_email.

    Returns:
        tuple: (results list, captured ERROR log records).
    """
    capture = _LogCapture()
    capture.setLevel(logging.ERROR)
    logger = logging.getLogger("backend.email_service")
    logger.addHandler(capture)
    logger.setLevel(logging.ERROR)

    mock_ses = MagicMock()
    mock_ses.send_email.side_effect = side_effect

    old_val = os.environ.get("SENDER_EMAIL")
    os.environ["SENDER_EMAIL"] = "noreply@test.com"
    try:
        with patch("backend.email_service.boto3") as mock_boto3:
            mock_boto3.client.return_value = mock_ses
            capture.clear()
            results = send_match_emails(matches, attendees_map)
    finally:
        if old_val is None:
            os.environ.pop("SENDER_EMAIL", None)
        else:
            os.environ["SENDER_EMAIL"] = old_val
        logger.removeHandler(capture)

    error_records = [
        r for r in capture.records if r.levelno == logging.ERROR
    ]
    return results, error_records


# ---------------------------------------------------------------------------
# Property tests
# ---------------------------------------------------------------------------


class TestEmailFailureLoggingProperty:
    """Property 11: Email failure logging.

    Feature: coffee-chat-matcher, Property 11: Email failure logging

    Validates: Requirements 8.3
    """

    @given(
        data=_match_list_strategy(min_pairs=1, max_pairs=8),
        error_code=_SES_ERROR_CODES,
        error_message=_SES_ERROR_MESSAGES,
    )
    def test_total_failure_log_count_equals_send_count(
        self,
        data: tuple[list[MatchPair], dict[str, Attendee]],
        error_code: str,
        error_message: str,
    ) -> None:
        """It should log one ERROR entry per failed send when all fail.

        **Validates: Requirements 8.3**
        """
        matches, attendees_map = data
        expected_sends = 2 * len(matches)

        error = ClientError(
            {"Error": {"Code": error_code, "Message": error_message}},
            "SendEmail",
        )
        results, error_records = _run_with_ses_failure(
            matches, attendees_map, error
        )

        assert len(error_records) == expected_sends

    @given(
        data=_match_list_strategy(min_pairs=1, max_pairs=8),
        error_code=_SES_ERROR_CODES,
        error_message=_SES_ERROR_MESSAGES,
    )
    def test_each_log_entry_contains_attendee_id(
        self,
        data: tuple[list[MatchPair], dict[str, Attendee]],
        error_code: str,
        error_message: str,
    ) -> None:
        """It should include the attendee_id in every failure log entry.

        **Validates: Requirements 8.3**
        """
        matches, attendees_map = data

        error = ClientError(
            {"Error": {"Code": error_code, "Message": error_message}},
            "SendEmail",
        )
        results, error_records = _run_with_ses_failure(
            matches, attendees_map, error
        )

        failed_ids = {
            r["attendee_id"] for r in results if not r["success"]
        }

        logged_ids: set[str] = set()
        for record in error_records:
            for aid in failed_ids:
                if aid in record.getMessage():
                    logged_ids.add(aid)

        assert logged_ids == failed_ids

    @given(
        data=_match_list_strategy(min_pairs=1, max_pairs=8),
        error_code=_SES_ERROR_CODES,
        error_message=_SES_ERROR_MESSAGES,
    )
    def test_each_log_entry_contains_error_details(
        self,
        data: tuple[list[MatchPair], dict[str, Attendee]],
        error_code: str,
        error_message: str,
    ) -> None:
        """It should include error details in every failure log entry.

        **Validates: Requirements 8.3**
        """
        matches, attendees_map = data

        error = ClientError(
            {"Error": {"Code": error_code, "Message": error_message}},
            "SendEmail",
        )
        _, error_records = _run_with_ses_failure(
            matches, attendees_map, error
        )

        for record in error_records:
            msg = record.getMessage()
            assert error_code in msg or error_message in msg, (
                f"Log entry missing error details: {msg}"
            )

    @given(
        data=_match_list_strategy(min_pairs=1, max_pairs=8),
    )
    def test_raw_emails_never_appear_in_logs(
        self,
        data: tuple[list[MatchPair], dict[str, Attendee]],
    ) -> None:
        """It should never log raw email addresses on failure.

        **Validates: Requirements 8.3**
        """
        matches, attendees_map = data

        error = ClientError(
            {
                "Error": {
                    "Code": "MessageRejected",
                    "Message": "Rejected",
                }
            },
            "SendEmail",
        )
        _, error_records = _run_with_ses_failure(
            matches, attendees_map, error
        )

        full_log_text = " ".join(
            r.getMessage() for r in error_records
        )
        for attendee in attendees_map.values():
            assert attendee.email not in full_log_text, (
                f"Raw email '{attendee.email}' found in log output"
            )

    @given(
        data=_match_list_strategy(min_pairs=1, max_pairs=5),
        error_code=_SES_ERROR_CODES,
        error_message=_SES_ERROR_MESSAGES,
    )
    def test_partial_failure_log_count_matches_failed_sends(
        self,
        data: tuple[list[MatchPair], dict[str, Attendee]],
        error_code: str,
        error_message: str,
    ) -> None:
        """It should log exactly one entry per failed send in partial failure.

        **Validates: Requirements 8.3**
        """
        matches, attendees_map = data
        total_sends = 2 * len(matches)

        error = ClientError(
            {"Error": {"Code": error_code, "Message": error_message}},
            "SendEmail",
        )
        success_response = {"MessageId": "mock-id"}

        # Deterministic partial-failure pattern: odd-indexed sends fail
        side_effects: list = []
        expected_failures = 0
        for i in range(total_sends):
            if i % 2 == 1:
                side_effects.append(error)
                expected_failures += 1
            else:
                side_effects.append(success_response)

        results, error_records = _run_with_ses_failure(
            matches, attendees_map, side_effects
        )

        actual_failures = sum(1 for r in results if not r["success"])
        assert actual_failures == expected_failures
        assert len(error_records) == actual_failures
