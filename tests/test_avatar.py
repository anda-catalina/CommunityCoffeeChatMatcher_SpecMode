"""Unit tests for the avatar utility module.

Tests cover expected use, edge cases, and failure cases for
get_initials, name_to_color, and DOMAIN_EMOJI_MAP.
"""

import re

import pytest

from backend.avatar import DOMAIN_EMOJI_MAP, get_initials, name_to_color
from backend.models import VALID_DOMAINS


# ---------------------------------------------------------------------------
# get_initials tests
# ---------------------------------------------------------------------------


class TestGetInitials:
    """Tests for the get_initials function."""

    def test_two_word_name_returns_two_initials(self) -> None:
        """It should return first letters of first and last name."""
        assert get_initials("Alice Smith") == "AS"

    def test_single_word_name_returns_one_initial(self) -> None:
        """It should return the first letter for a single-word name."""
        assert get_initials("Bob") == "B"

    def test_three_word_name_uses_first_and_last(self) -> None:
        """It should use first and last word for multi-word names."""
        assert get_initials("Mary Jane Watson") == "MW"

    def test_lowercase_name_returns_uppercase(self) -> None:
        """It should always return uppercase initials."""
        assert get_initials("alice smith") == "AS"

    def test_name_with_extra_whitespace(self) -> None:
        """It should handle leading, trailing, and extra inner spaces."""
        assert get_initials("  alice   smith  ") == "AS"

    def test_empty_name_raises_value_error(self) -> None:
        """It should raise ValueError for an empty string."""
        with pytest.raises(ValueError, match="Name must not be empty"):
            get_initials("")

    def test_whitespace_only_name_raises_value_error(self) -> None:
        """It should raise ValueError for whitespace-only input."""
        with pytest.raises(ValueError, match="Name must not be empty"):
            get_initials("   ")


# ---------------------------------------------------------------------------
# name_to_color tests
# ---------------------------------------------------------------------------


class TestNameToColor:
    """Tests for the name_to_color function."""

    def test_returns_seven_char_hex_string(self) -> None:
        """It should return a 7-character string starting with '#'."""
        color = name_to_color("Alice Smith")
        assert len(color) == 7
        assert color[0] == "#"
        assert re.fullmatch(r"#[0-9A-F]{6}", color)

    def test_deterministic_output(self) -> None:
        """It should return the same color for the same name."""
        assert name_to_color("Alice") == name_to_color("Alice")

    def test_different_names_likely_different_colors(self) -> None:
        """It should produce different colors for different names."""
        assert name_to_color("Alice") != name_to_color("Bob")

    def test_empty_name_raises_value_error(self) -> None:
        """It should raise ValueError for an empty string."""
        with pytest.raises(ValueError, match="Name must not be empty"):
            name_to_color("")

    def test_whitespace_only_raises_value_error(self) -> None:
        """It should raise ValueError for whitespace-only input."""
        with pytest.raises(ValueError, match="Name must not be empty"):
            name_to_color("   ")

    def test_single_char_name(self) -> None:
        """It should handle a single-character name."""
        color = name_to_color("A")
        assert re.fullmatch(r"#[0-9A-F]{6}", color)


# ---------------------------------------------------------------------------
# DOMAIN_EMOJI_MAP tests
# ---------------------------------------------------------------------------


class TestDomainEmojiMap:
    """Tests for the DOMAIN_EMOJI_MAP constant."""

    def test_contains_all_valid_domains(self) -> None:
        """It should have an entry for every valid domain."""
        for domain in VALID_DOMAINS:
            assert domain in DOMAIN_EMOJI_MAP

    def test_has_exactly_eight_entries(self) -> None:
        """It should contain exactly 8 domain-emoji mappings."""
        assert len(DOMAIN_EMOJI_MAP) == 8

    def test_all_values_are_non_empty_strings(self) -> None:
        """It should map each domain to a non-empty emoji string."""
        for domain, emoji in DOMAIN_EMOJI_MAP.items():
            assert isinstance(emoji, str)
            assert len(emoji) > 0
