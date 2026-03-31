"""Property-based tests for avatar determinism and correctness.

Feature: coffee-chat-matcher, Property 5: Avatar determinism and correctness

Validates: Requirements 4.2
"""

import re

from hypothesis import given, settings
from hypothesis import strategies as st

from backend.avatar import get_initials, name_to_color


# ---------------------------------------------------------------------------
# Strategies
# ---------------------------------------------------------------------------

# Valid hex color pattern: '#' followed by exactly 6 uppercase hex digits.
_HEX_COLOR_RE = re.compile(r"^#[0-9A-F]{6}$")


def _non_empty_name_strategy() -> st.SearchStrategy[str]:
    """Generate random non-empty name strings.

    Produces strings that contain at least one non-whitespace character
    after stripping, since empty/whitespace-only names raise ValueError.
    Uses letter and space characters to mimic realistic name inputs.
    """
    return st.text(
        alphabet=st.characters(
            whitelist_categories=("L", "N", "Z"),
            blacklist_characters="\x00",
        ),
        min_size=1,
        max_size=200,
    ).filter(lambda s: len(s.strip()) > 0)


# ---------------------------------------------------------------------------
# Property tests
# ---------------------------------------------------------------------------


class TestAvatarDeterminismProperty:
    """Property 5: Avatar determinism and correctness.

    Feature: coffee-chat-matcher, Property 5: Avatar determinism and
    correctness

    Validates: Requirements 4.2
    """

    @given(name=_non_empty_name_strategy())
    def test_get_initials_returns_one_or_two_uppercase_chars(
        self, name: str
    ) -> None:
        """It should return a string of 1-2 uppercase characters for any name.

        **Validates: Requirements 4.2**
        """
        initials = get_initials(name)
        assert isinstance(initials, str)
        assert 1 <= len(initials) <= 2
        assert initials == initials.upper()

    @given(name=_non_empty_name_strategy())
    def test_name_to_color_returns_valid_hex_color(self, name: str) -> None:
        """It should return a valid 7-character hex color string for any name.

        **Validates: Requirements 4.2**
        """
        color = name_to_color(name)
        assert isinstance(color, str)
        assert len(color) == 7
        assert _HEX_COLOR_RE.match(color), f"Invalid hex color: {color}"

    @given(name=_non_empty_name_strategy())
    def test_get_initials_is_deterministic(self, name: str) -> None:
        """It should return identical initials across multiple calls with the same name.

        **Validates: Requirements 4.2**
        """
        first_call = get_initials(name)
        second_call = get_initials(name)
        assert first_call == second_call

    @given(name=_non_empty_name_strategy())
    def test_name_to_color_is_deterministic(self, name: str) -> None:
        """It should return identical color across multiple calls with the same name.

        **Validates: Requirements 4.2**
        """
        first_call = name_to_color(name)
        second_call = name_to_color(name)
        assert first_call == second_call
