"""Property-based tests for matching shared-domain preference.

Feature: coffee-chat-matcher, Property 7: Matching shared-domain preference

Validates: Requirements 5.1, 5.2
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
    """Generate a random Attendee with valid fields."""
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


def _attendee_with_domains(
    domains: list[str],
) -> Attendee:
    """Create an attendee with specific domains.

    Args:
        domains: The interest domains to assign.

    Returns:
        Attendee: An attendee with the given domains.
    """
    return Attendee(
        attendee_id=str(uuid.uuid4()),
        name=f"User-{uuid.uuid4().hex[:6]}",
        email=f"{uuid.uuid4().hex[:8]}@test.com",
        domains=domains,
    )


ORGANIZER = Attendee(
    attendee_id="organizer-fixed-id",
    name="Organizer",
    email="organizer@test.com",
    domains=["Serverless", "AI/ML", "Security"],
)


def _count_shared_domain_pairs(
    pairs: list,
    attendees: list[Attendee],
) -> int:
    """Count pairs where both members share at least one domain.

    Args:
        pairs: List of MatchPair results.
        attendees: Original attendee list.

    Returns:
        int: Number of pairs with shared domains.
    """
    attendee_map = {a.attendee_id: a for a in attendees}
    count = 0
    for pair in pairs:
        a1 = attendee_map.get(pair.attendee_1_id)
        a2 = attendee_map.get(pair.attendee_2_id)
        if a1 is not None and a2 is not None:
            if set(a1.domains) & set(a2.domains):
                count += 1
    return count


# ---------------------------------------------------------------------------
# Property tests
# ---------------------------------------------------------------------------


class TestMatchingSharedDomainPreference:
    """Property 7: Matching shared-domain preference.

    Feature: coffee-chat-matcher, Property 7: Matching shared-domain
    preference

    Validates: Requirements 5.1, 5.2
    """

    @given(attendees=st.lists(
        _attendee_strategy(),
        min_size=2,
        max_size=20,
    ))
    def test_no_random_pair_when_shared_domain_partner_available(
        self, attendees: list[Attendee]
    ) -> None:
        """It should not randomly pair an attendee if a shared-domain
        partner was available.

        For every pair with zero shared domains, neither member should
        have been able to pair with any other unmatched attendee who
        shares a domain. This confirms the greedy algorithm exhausts
        all shared-domain pairings before falling back to random.

        **Validates: Requirements 5.1, 5.2**
        """
        pairs = match_attendees(attendees, ORGANIZER)

        attendee_map = {a.attendee_id: a for a in attendees}

        # Collect all attendee IDs that ended up in a "random" pair
        # (zero shared domains, both members are real attendees)
        random_pair_ids: set[str] = set()
        for pair in pairs:
            a1 = attendee_map.get(pair.attendee_1_id)
            a2 = attendee_map.get(pair.attendee_2_id)
            if a1 is not None and a2 is not None:
                if not (set(a1.domains) & set(a2.domains)):
                    random_pair_ids.add(a1.attendee_id)
                    random_pair_ids.add(a2.attendee_id)

        # For each attendee in a random pair, verify they could not
        # have been paired with any other attendee who shares a domain
        # and who is also in a random pair (i.e., was also unmatched
        # by shared domain).
        # If attendee X is randomly paired and attendee Y is also
        # randomly paired, and X and Y share a domain, then the
        # matcher failed to prefer shared-domain pairing.
        random_attendees = [
            attendee_map[aid] for aid in random_pair_ids
        ]
        for i, a in enumerate(random_attendees):
            for b in random_attendees[i + 1:]:
                # Skip if they are already paired together
                already_paired = any(
                    (p.attendee_1_id == a.attendee_id
                     and p.attendee_2_id == b.attendee_id)
                    or (p.attendee_1_id == b.attendee_id
                        and p.attendee_2_id == a.attendee_id)
                    for p in pairs
                )
                if already_paired:
                    continue

                shared = set(a.domains) & set(b.domains)
                assert not shared, (
                    f"Attendees {a.attendee_id} and {b.attendee_id} "
                    f"share domains {shared} but were both randomly "
                    f"paired with others instead of each other."
                )

    def test_known_shared_domain_pairs_are_matched(self) -> None:
        """It should match attendees who share domains together when
        the pairing is unambiguous.

        Construct a scenario with 2 pairs that clearly share domains
        and 2 attendees that share no domain with anyone. Verify the
        shared-domain pairs are matched together.

        **Validates: Requirements 5.1, 5.2**
        """
        # Pair A: both share "Serverless" and "AI/ML"
        a1 = _attendee_with_domains(["Serverless", "AI/ML"])
        a2 = _attendee_with_domains(["Serverless", "AI/ML"])

        # Pair B: both share "Security" and "DevOps/CI-CD"
        b1 = _attendee_with_domains(["Security", "DevOps/CI-CD"])
        b2 = _attendee_with_domains(["Security", "DevOps/CI-CD"])

        # Loners: share domains only with each other, not with A or B
        c1 = _attendee_with_domains(
            ["Community Building", "Career Growth"]
        )
        c2 = _attendee_with_domains(
            ["Community Building", "Career Growth"]
        )

        attendees = [a1, a2, b1, b2, c1, c2]
        pairs = match_attendees(attendees, ORGANIZER)

        pair_sets = [
            frozenset([p.attendee_1_id, p.attendee_2_id])
            for p in pairs
        ]

        # All three domain-sharing pairs should be matched
        assert frozenset([a1.attendee_id, a2.attendee_id]) in pair_sets
        assert frozenset([b1.attendee_id, b2.attendee_id]) in pair_sets
        assert frozenset([c1.attendee_id, c2.attendee_id]) in pair_sets

    def test_shared_domain_preferred_over_random(self) -> None:
        """It should prefer shared-domain pairing over random pairing.

        With 4 attendees where only one pair shares a domain, that pair
        must be matched together, not randomly split.

        **Validates: Requirements 5.1, 5.2**
        """
        # These two share "Serverless"
        a1 = _attendee_with_domains(["Serverless", "Containers"])
        a2 = _attendee_with_domains(["Serverless", "AI/ML"])

        # These two share nothing with a1/a2 or each other
        b1 = _attendee_with_domains(
            ["Community Building", "Career Growth"]
        )
        b2 = _attendee_with_domains(["Security", "DevOps/CI-CD"])

        attendees = [a1, b1, a2, b2]  # Interleaved order
        pairs = match_attendees(attendees, ORGANIZER)

        pair_sets = [
            frozenset([p.attendee_1_id, p.attendee_2_id])
            for p in pairs
        ]

        # The shared-domain pair must be matched together
        assert frozenset(
            [a1.attendee_id, a2.attendee_id]
        ) in pair_sets, (
            "Attendees sharing 'Serverless' should be paired together"
        )

    @given(attendees=st.lists(
        _attendee_strategy(),
        min_size=2,
        max_size=20,
    ))
    def test_shared_domain_pair_count_is_maximized(
        self, attendees: list[Attendee]
    ) -> None:
        """It should maximize the number of pairs with shared domains.

        The greedy algorithm should produce at least as many
        shared-domain pairs as any naive alternative. We verify this
        by checking that no simple swap of two random-pair members
        could increase the shared-domain pair count.

        **Validates: Requirements 5.1, 5.2**
        """
        pairs = match_attendees(attendees, ORGANIZER)

        attendee_map = {a.attendee_id: a for a in attendees}

        # Identify random pairs (no shared domains, both real attendees)
        random_pairs = []
        for pair in pairs:
            a1 = attendee_map.get(pair.attendee_1_id)
            a2 = attendee_map.get(pair.attendee_2_id)
            if a1 is not None and a2 is not None:
                if not (set(a1.domains) & set(a2.domains)):
                    random_pairs.append((a1, a2))

        # For any two random pairs, check if swapping partners would
        # create more shared-domain pairs. If so, the algorithm failed.
        for i in range(len(random_pairs)):
            for j in range(i + 1, len(random_pairs)):
                x1, x2 = random_pairs[i]
                y1, y2 = random_pairs[j]

                # Current: (x1,x2) and (y1,y2) — both random
                # Swap option 1: (x1,y1) and (x2,y2)
                swap1_gains = (
                    bool(set(x1.domains) & set(y1.domains))
                    + bool(set(x2.domains) & set(y2.domains))
                )
                # Swap option 2: (x1,y2) and (x2,y1)
                swap2_gains = (
                    bool(set(x1.domains) & set(y2.domains))
                    + bool(set(x2.domains) & set(y1.domains))
                )

                assert swap1_gains == 0, (
                    f"Swapping {x1.attendee_id}/{y1.attendee_id} and "
                    f"{x2.attendee_id}/{y2.attendee_id} would create "
                    f"{swap1_gains} shared-domain pair(s) — matcher "
                    f"did not maximize shared-domain pairings"
                )
                assert swap2_gains == 0, (
                    f"Swapping {x1.attendee_id}/{y2.attendee_id} and "
                    f"{x2.attendee_id}/{y1.attendee_id} would create "
                    f"{swap2_gains} shared-domain pair(s) — matcher "
                    f"did not maximize shared-domain pairings"
                )
