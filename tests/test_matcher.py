"""Unit tests for backend.matcher module.

Tests cover expected use, edge cases, and failure cases for
``match_attendees``.
"""

import uuid

from backend.matcher import match_attendees
from backend.models import Attendee, MatchPair


def _make_attendee(
    name: str, domains: list[str], attendee_id: str | None = None
) -> Attendee:
    """Create a test attendee with a generated UUID.

    Args:
        name: Attendee name.
        domains: List of interest domains.
        attendee_id: Optional explicit ID.

    Returns:
        Attendee: A test attendee instance.
    """
    return Attendee(
        attendee_id=attendee_id or str(uuid.uuid4()),
        name=name,
        email=f"{name.lower().replace(' ', '.')}@example.com",
        domains=domains,
    )


ORGANIZER = _make_attendee(
    "Organizer",
    ["Serverless", "AI/ML", "Security"],
    attendee_id="organizer-id",
)


class TestMatchAttendeesExpectedUse:
    """Expected-use tests for match_attendees."""

    def test_two_attendees_with_shared_domain(self) -> None:
        """It should pair two attendees who share a domain."""
        a = _make_attendee("Alice", ["Serverless", "AI/ML"])
        b = _make_attendee("Bob", ["AI/ML", "Security"])
        pairs = match_attendees([a, b], ORGANIZER)

        assert len(pairs) == 1
        pair = pairs[0]
        assert {pair.attendee_1_id, pair.attendee_2_id} == {
            a.attendee_id,
            b.attendee_id,
        }
        assert "AI/ML" in pair.shared_domains

    def test_four_attendees_greedy_matching(self) -> None:
        """It should greedily pair attendees by highest shared-domain count."""
        a = _make_attendee("Alice", ["Serverless", "AI/ML", "Security"])
        b = _make_attendee("Bob", ["AI/ML", "Security", "DevOps/CI-CD"])
        c = _make_attendee("Carol", ["Containers", "Data & Analytics"])
        d = _make_attendee("Dave", ["Containers", "Data & Analytics"])

        pairs = match_attendees([a, b, c, d], ORGANIZER)

        assert len(pairs) == 2
        all_ids = set()
        for p in pairs:
            all_ids.add(p.attendee_1_id)
            all_ids.add(p.attendee_2_id)
        assert all_ids == {
            a.attendee_id,
            b.attendee_id,
            c.attendee_id,
            d.attendee_id,
        }

    def test_each_attendee_appears_exactly_once(self) -> None:
        """It should produce exactly one pair per attendee."""
        attendees = [
            _make_attendee("A", ["Serverless", "AI/ML"]),
            _make_attendee("B", ["AI/ML", "Security"]),
            _make_attendee("C", ["Security", "Containers"]),
            _make_attendee("D", ["Containers", "DevOps/CI-CD"]),
        ]
        pairs = match_attendees(attendees, ORGANIZER)

        ids = []
        for p in pairs:
            ids.append(p.attendee_1_id)
            ids.append(p.attendee_2_id)
        assert len(ids) == len(set(ids))
        assert set(ids) == {a.attendee_id for a in attendees}


class TestMatchAttendeesEdgeCases:
    """Edge-case tests for match_attendees."""

    def test_empty_list_returns_no_pairs(self) -> None:
        """It should return an empty list for no attendees."""
        pairs = match_attendees([], ORGANIZER)
        assert pairs == []

    def test_single_attendee_paired_with_organizer(self) -> None:
        """It should pair a single attendee with the organizer."""
        a = _make_attendee("Alice", ["Serverless", "AI/ML"])
        pairs = match_attendees([a], ORGANIZER)

        assert len(pairs) == 1
        pair = pairs[0]
        assert {pair.attendee_1_id, pair.attendee_2_id} == {
            a.attendee_id,
            ORGANIZER.attendee_id,
        }

    def test_odd_count_last_attendee_paired_with_organizer(self) -> None:
        """It should pair the remaining attendee with organizer when odd count."""
        a = _make_attendee("Alice", ["Serverless", "AI/ML"])
        b = _make_attendee("Bob", ["AI/ML", "Security"])
        c = _make_attendee("Carol", ["Containers", "Data & Analytics"])

        pairs = match_attendees([a, b, c], ORGANIZER)

        assert len(pairs) == 2
        all_attendee_ids = set()
        organizer_paired = False
        for p in pairs:
            all_attendee_ids.add(p.attendee_1_id)
            all_attendee_ids.add(p.attendee_2_id)
            if ORGANIZER.attendee_id in (
                p.attendee_1_id,
                p.attendee_2_id,
            ):
                organizer_paired = True

        assert organizer_paired
        assert {a.attendee_id, b.attendee_id, c.attendee_id}.issubset(
            all_attendee_ids
        )

    def test_two_attendees_no_shared_domain_still_paired(self) -> None:
        """It should randomly pair attendees with no shared domains."""
        a = _make_attendee("Alice", ["Serverless", "AI/ML"])
        b = _make_attendee("Bob", ["Containers", "Security"])

        pairs = match_attendees([a, b], ORGANIZER)

        assert len(pairs) == 1
        pair = pairs[0]
        assert {pair.attendee_1_id, pair.attendee_2_id} == {
            a.attendee_id,
            b.attendee_id,
        }
        assert pair.shared_domains == []


class TestMatchAttendeesFailureCases:
    """Failure-case / robustness tests for match_attendees."""

    def test_all_attendees_same_domains(self) -> None:
        """It should handle all attendees having identical domains."""
        attendees = [
            _make_attendee(f"Person{i}", ["Serverless", "AI/ML"])
            for i in range(6)
        ]
        pairs = match_attendees(attendees, ORGANIZER)

        assert len(pairs) == 3
        ids = []
        for p in pairs:
            ids.append(p.attendee_1_id)
            ids.append(p.attendee_2_id)
        assert len(ids) == len(set(ids))

    def test_no_shared_domains_among_any_pair(self) -> None:
        """It should randomly pair when no attendees share any domain."""
        a = _make_attendee("Alice", ["Serverless", "AI/ML"])
        b = _make_attendee("Bob", ["Containers", "Security"])
        c = _make_attendee("Carol", ["DevOps/CI-CD", "Data & Analytics"])
        d = _make_attendee("Dave", ["Community Building", "Career Growth"])

        pairs = match_attendees([a, b, c, d], ORGANIZER)

        assert len(pairs) == 2
        ids = []
        for p in pairs:
            ids.append(p.attendee_1_id)
            ids.append(p.attendee_2_id)
        assert len(ids) == len(set(ids))

    def test_match_pairs_have_valid_uuids(self) -> None:
        """It should generate valid UUIDs for each match_id."""
        a = _make_attendee("Alice", ["Serverless", "AI/ML"])
        b = _make_attendee("Bob", ["AI/ML", "Security"])

        pairs = match_attendees([a, b], ORGANIZER)

        for p in pairs:
            uuid.UUID(p.match_id)  # Raises ValueError if invalid
