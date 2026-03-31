"""Matching algorithm for Anda's Coffee Chat Matcher.

Pairs attendees based on shared interest domains using a greedy
approach, with random fallback for unmatched attendees and organizer
wildcard for odd counts.
"""

import random
import uuid
from itertools import combinations

from backend.models import Attendee, MatchPair


def _compute_shared_domains(
    a: Attendee, b: Attendee
) -> list[str]:
    """Compute the sorted list of shared interest domains between two attendees.

    Args:
        a: First attendee.
        b: Second attendee.

    Returns:
        list[str]: Sorted list of domains shared by both attendees.
    """
    return sorted(set(a.domains) & set(b.domains))


def _build_candidate_pairs(
    attendees: list[Attendee],
) -> list[tuple[int, int, list[str]]]:
    """Build all candidate pairs with their shared domains, sorted by score descending.

    Args:
        attendees: List of attendees to pair.

    Returns:
        list[tuple[int, int, list[str]]]: Each tuple contains
            (index_a, index_b, shared_domains), sorted by
            len(shared_domains) descending.
    """
    candidates: list[tuple[int, int, list[str]]] = []
    for (i, a), (j, b) in combinations(enumerate(attendees), 2):
        shared = _compute_shared_domains(a, b)
        candidates.append((i, j, shared))
    candidates.sort(key=lambda c: len(c[2]), reverse=True)
    return candidates


def match_attendees(
    attendees: list[Attendee], organizer: Attendee
) -> list[MatchPair]:
    """Match attendees by shared interest domains.

    Algorithm:
    1. Build a similarity score for each possible pair (count of shared domains).
    2. Sort candidate pairs by score descending (greedy approach).
    3. Greedily assign pairs: pick the highest-scoring unmatched pair,
       mark both as matched.
    4. Any remaining unmatched attendees are paired randomly.
    5. If odd count remains, pair the last attendee with the organizer
       (wildcard).

    Args:
        attendees: List of attendees to match.
        organizer: The organizer attendee used as wildcard for odd counts.

    Returns:
        list[MatchPair]: List of match pairs covering every attendee
            exactly once.
    """
    if not attendees:
        return []

    if len(attendees) == 1:
        return [
            MatchPair(
                match_id=str(uuid.uuid4()),
                attendee_1_id=attendees[0].attendee_id,
                attendee_2_id=organizer.attendee_id,
                shared_domains=_compute_shared_domains(
                    attendees[0], organizer
                ),
            )
        ]

    matched: set[int] = set()
    pairs: list[MatchPair] = []

    # Step 1-3: Greedy shared-domain matching
    candidates = _build_candidate_pairs(attendees)
    for i, j, shared in candidates:
        if i in matched or j in matched:
            continue
        if len(shared) == 0:
            break
        pairs.append(
            MatchPair(
                match_id=str(uuid.uuid4()),
                attendee_1_id=attendees[i].attendee_id,
                attendee_2_id=attendees[j].attendee_id,
                shared_domains=shared,
            )
        )
        matched.add(i)
        matched.add(j)

    # Step 4: Randomly pair remaining unmatched attendees
    remaining = [i for i in range(len(attendees)) if i not in matched]
    random.shuffle(remaining)

    while len(remaining) >= 2:
        i = remaining.pop()
        j = remaining.pop()
        shared = _compute_shared_domains(attendees[i], attendees[j])
        pairs.append(
            MatchPair(
                match_id=str(uuid.uuid4()),
                attendee_1_id=attendees[i].attendee_id,
                attendee_2_id=attendees[j].attendee_id,
                shared_domains=shared,
            )
        )

    # Step 5: Wildcard organizer for odd count
    if remaining:
        last = remaining.pop()
        shared = _compute_shared_domains(attendees[last], organizer)
        pairs.append(
            MatchPair(
                match_id=str(uuid.uuid4()),
                attendee_1_id=attendees[last].attendee_id,
                attendee_2_id=organizer.attendee_id,
                shared_domains=shared,
            )
        )

    return pairs
