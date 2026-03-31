"""Property-based tests for email notification completeness and content.

Feature: coffee-chat-matcher, Property 10: Email notification completeness
and content

Validates: Requirements 8.1, 8.2
"""

import os
import string
import uuid
from unittest.mock import MagicMock, patch

from hypothesis import given, settings
from hypothesis import strategies as st

from backend.email_service import send_match_emails
from backend.models import Attendee, MatchPair, VALID_DOMAINS


# ---------------------------------------------------------------------------
# Strategies
# ---------------------------------------------------------------------------

_EMAIL_LOCAL_CHARS = string.ascii_lowercase + string.digits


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

        # Use index-based emails to guarantee uniqueness across pairs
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


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _with_sender_env(
    fn: callable,
    matches: list[MatchPair],
    attendees_map: dict[str, Attendee],
) -> list[dict]:
    """Run send_match_emails with SENDER_EMAIL set and a mock SES client.

    Args:
        fn: Callback receiving (results, mock_ses).
        matches: List of MatchPair objects.
        attendees_map: Mapping of attendee_id to Attendee.

    Returns:
        list[dict]: The results from send_match_emails.
    """
    old_val = os.environ.get("SENDER_EMAIL")
    os.environ["SENDER_EMAIL"] = "noreply@test.com"
    try:
        mock_ses = MagicMock()
        with patch("backend.email_service.boto3") as mock_boto3:
            mock_boto3.client.return_value = mock_ses
            results = send_match_emails(matches, attendees_map)
        fn(results, mock_ses)
    finally:
        if old_val is None:
            os.environ.pop("SENDER_EMAIL", None)
        else:
            os.environ["SENDER_EMAIL"] = old_val


# ---------------------------------------------------------------------------
# Property tests
# ---------------------------------------------------------------------------


class TestEmailNotificationCompletenessProperty:
    """Property 10: Email notification completeness and content.

    Feature: coffee-chat-matcher, Property 10: Email notification
    completeness and content

    Validates: Requirements 8.1, 8.2
    """

    @given(data=_match_list_strategy(min_pairs=1, max_pairs=10))
    def test_email_count_equals_twice_pair_count(
        self,
        data: tuple[list[MatchPair], dict[str, Attendee]],
    ) -> None:
        """It should send exactly 2 emails per match pair.

        **Validates: Requirements 8.1**
        """
        matches, attendees_map = data
        old_val = os.environ.get("SENDER_EMAIL")
        os.environ["SENDER_EMAIL"] = "noreply@test.com"
        try:
            mock_ses = MagicMock()
            with patch("backend.email_service.boto3") as mock_boto3:
                mock_boto3.client.return_value = mock_ses
                results = send_match_emails(matches, attendees_map)

            assert len(results) == 2 * len(matches)
        finally:
            if old_val is None:
                os.environ.pop("SENDER_EMAIL", None)
            else:
                os.environ["SENDER_EMAIL"] = old_val

    @given(data=_match_list_strategy(min_pairs=1, max_pairs=10))
    def test_all_results_are_successful(
        self,
        data: tuple[list[MatchPair], dict[str, Attendee]],
    ) -> None:
        """It should report success for every email when SES succeeds.

        **Validates: Requirements 8.1**
        """
        matches, attendees_map = data
        old_val = os.environ.get("SENDER_EMAIL")
        os.environ["SENDER_EMAIL"] = "noreply@test.com"
        try:
            mock_ses = MagicMock()
            with patch("backend.email_service.boto3") as mock_boto3:
                mock_boto3.client.return_value = mock_ses
                results = send_match_emails(matches, attendees_map)

            assert all(r["success"] is True for r in results)
        finally:
            if old_val is None:
                os.environ.pop("SENDER_EMAIL", None)
            else:
                os.environ["SENDER_EMAIL"] = old_val

    @given(data=_match_list_strategy(min_pairs=1, max_pairs=10))
    def test_each_attendee_appears_exactly_once_in_results(
        self,
        data: tuple[list[MatchPair], dict[str, Attendee]],
    ) -> None:
        """It should produce exactly one result per attendee.

        **Validates: Requirements 8.1**
        """
        matches, attendees_map = data
        old_val = os.environ.get("SENDER_EMAIL")
        os.environ["SENDER_EMAIL"] = "noreply@test.com"
        try:
            mock_ses = MagicMock()
            with patch("backend.email_service.boto3") as mock_boto3:
                mock_boto3.client.return_value = mock_ses
                results = send_match_emails(matches, attendees_map)

            result_ids = [r["attendee_id"] for r in results]
            expected_ids = set(attendees_map.keys())

            assert set(result_ids) == expected_ids
            assert len(result_ids) == len(set(result_ids)), (
                "Duplicate attendee_id found in email results"
            )
        finally:
            if old_val is None:
                os.environ.pop("SENDER_EMAIL", None)
            else:
                os.environ["SENDER_EMAIL"] = old_val

    @given(data=_match_list_strategy(min_pairs=1, max_pairs=10))
    def test_email_body_contains_partner_name_email_and_shared_domains(
        self,
        data: tuple[list[MatchPair], dict[str, Attendee]],
    ) -> None:
        """It should include partner's name, email, and shared domains.

        **Validates: Requirements 8.2**
        """
        matches, attendees_map = data
        old_val = os.environ.get("SENDER_EMAIL")
        os.environ["SENDER_EMAIL"] = "noreply@test.com"
        try:
            mock_ses = MagicMock()
            with patch("backend.email_service.boto3") as mock_boto3:
                mock_boto3.client.return_value = mock_ses
                send_match_emails(matches, attendees_map)

            # Build email-to-attendee lookup (emails are unique)
            email_to_attendee: dict[str, Attendee] = {
                a.email: a for a in attendees_map.values()
            }

            # Map each attendee to their partner and shared domains
            partner_map: dict[str, tuple[Attendee, list[str]]] = {}
            for match in matches:
                a1 = attendees_map[match.attendee_1_id]
                a2 = attendees_map[match.attendee_2_id]
                partner_map[a1.attendee_id] = (a2, match.shared_domains)
                partner_map[a2.attendee_id] = (a1, match.shared_domains)

            # Inspect each send_email call
            calls = mock_ses.send_email.call_args_list
            assert len(calls) == 2 * len(matches)

            for call in calls:
                _, kwargs = call
                to_addr = kwargs["Destination"]["ToAddresses"][0]
                body = kwargs["Message"]["Body"]["Text"]["Data"]

                recipient = email_to_attendee[to_addr]
                partner, shared_domains = partner_map[
                    recipient.attendee_id
                ]

                assert partner.name in body, (
                    f"Partner name '{partner.name}' not in email body"
                )
                assert partner.email in body, (
                    f"Partner email '{partner.email}' not in email body"
                )
                for domain in shared_domains:
                    assert domain in body, (
                        f"Shared domain '{domain}' not in email body"
                    )
        finally:
            if old_val is None:
                os.environ.pop("SENDER_EMAIL", None)
            else:
                os.environ["SENDER_EMAIL"] = old_val
