"""Property-based tests for matching completeness invariant.

Feature: coffee-chat-matcher, Property 6: Matching completeness invariant

Validates: Requirements 5.3, 5.4
"""

import string
import uuid

from hypothesis import given, settings
from hypothesis import strategies as st

from backend.matcher import match_attendees
from backend.models import Attendee, VALID_DOMAINS


# ---------------------------------------------------------------------------
# Strategies
# ---------------------------------------------------------------------------

_EMAIL_LOCAL_CHARS = string.ascii_lowercase + string.digits


def _attendee_strategy() -> st.SearchStrategy[Attendee]:
    """Generate a random Attendee with valid fields.

    Produces attendees with unique UUIDs, random names, email addresses,
    and 2-8 domains drawn from VALID_DOMAINS.
    """
    name = st.text(
        alphabet=string.ascii_letters + " ",
        min_size=1,
        max_size=50,
    ).filter(lambda s: len(s.strip()) > 0)
    local = st.text(
        alphabet=_EMAIL_LOCAL_CHARS,
        min_size=1,
        max_size=20,
    )
    domains = st.lists(
        st.sampled_from(VALID_DOMAINS),
        min_size=2,
        max_size=8,
        unique=True,
    )
    return st.builds(
        lambda n, l, d: Attendee(
            attendee_id=str(uuid.uuid4()),
            name=n.strip(),
            email=f"{l}@test.com",
            domains=d,
        ),
        name,
        local,
        domains,
    )


def _attendee_list_strategy(
    min_size: int = 2, max_size: int = 20
) -> st.SearchStrategy[list[Attendee]]:
    """Generate a list of attendees with unique attendee_ids."""
    return st.lists(
        _attendee_strategy(),
        min_size=min_size,
        max_size=max_size,
    )


ORGANIZER = Attendee(
    attendee_id="organizer-fixed-id",
    name="Organizer",
    email="organizer@test.com",
    domains=["Serverless", "AI/ML", "Security"],
)


# ---------------------------------------------------------------------------
# Property tests
# ---------------------------------------------------------------------------


class TestMatchingCompletenessProperty:
    """Property 6: Matching completeness invariant.

    Feature: coffee-chat-matcher, Property 6: Matching completeness
    invariant

    Validates: Requirements 5.3, 5.4
    """

    @given(attendees=_attendee_list_strategy(min_size=2, max_size=20))
    def test_even_count_pair_count_equals_half(
        self, attendees: list[Attendee]
    ) -> None:
        """It should produce len/2 pairs when attendee count is even.

        **Validates: Requirements 5.3, 5.4**
        """
        # Ensure even count
        if len(attendees) % 2 != 0:
            attendees = attendees[:-1]
        if len(attendees) < 2:
            return

        pairs = match_attendees(attendees, ORGANIZER)

        assert len(pairs) == len(attendees) // 2

    @given(attendees=_attendee_list_strategy(min_size=1, max_size=19))
    def test_odd_count_pair_count_with_organizer(
        self, attendees: list[Attendee]
    ) -> None:
        """It should produce (len+1)/2 pairs when attendee count is odd.

        **Validates: Requirements 5.3, 5.4**
        """
        # Ensure odd count
        if len(attendees) % 2 == 0:
            attendees = attendees[:-1]
        if len(attendees) < 1:
            return

        pairs = match_attendees(attendees, ORGANIZER)

        assert len(pairs) == (len(attendees) + 1) // 2

    @given(attendees=_attendee_list_strategy(min_size=2, max_size=20))
    def test_every_attendee_appears_in_exactly_one_pair(
        self, attendees: list[Attendee]
    ) -> None:
        """It should place every attendee in exactly one pair.

        **Validates: Requirements 5.3, 5.4**
        """
        pairs = match_attendees(attendees, ORGANIZER)

        attendee_ids = {a.attendee_id for a in attendees}
        seen_ids: list[str] = []
        for pair in pairs:
            if pair.attendee_1_id in attendee_ids:
                seen_ids.append(pair.attendee_1_id)
            if pair.attendee_2_id in attendee_ids:
                seen_ids.append(pair.attendee_2_id)

        # Every attendee must appear
        assert set(seen_ids) == attendee_ids, (
            f"Missing attendees: {attendee_ids - set(seen_ids)}"
        )
        # No attendee appears more than once
        assert len(seen_ids) == len(set(seen_ids)), (
            "Some attendee appears in more than one pair"
        )

    @given(attendees=_attendee_list_strategy(min_size=1, max_size=19))
    def test_no_attendee_id_duplicated_across_pairs(
        self, attendees: list[Attendee]
    ) -> None:
        """It should not duplicate any attendee_id across all pairs.

        **Validates: Requirements 5.4**
        """
        pairs = match_attendees(attendees, ORGANIZER)

        all_ids: list[str] = []
        for pair in pairs:
            all_ids.append(pair.attendee_1_id)
            all_ids.append(pair.attendee_2_id)

        # No ID should appear more than once
        assert len(all_ids) == len(set(all_ids)), (
            "Duplicate attendee_id found across pairs"
        )

    @given(attendees=_attendee_list_strategy(min_size=1, max_size=19))
    def test_odd_count_organizer_fills_last_spot(
        self, attendees: list[Attendee]
    ) -> None:
        """It should pair the remaining attendee with the organizer when odd.

        **Validates: Requirements 5.3**
        """
        # Ensure odd count
        if len(attendees) % 2 == 0:
            attendees = attendees[:-1]
        if len(attendees) < 1:
            return

        pairs = match_attendees(attendees, ORGANIZER)

        organizer_in_pair = any(
            ORGANIZER.attendee_id in (p.attendee_1_id, p.attendee_2_id)
            for p in pairs
        )
        assert organizer_in_pair, (
            "Organizer should fill the last spot for odd attendee count"
        )
