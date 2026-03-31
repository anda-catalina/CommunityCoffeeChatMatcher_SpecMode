"""Unit tests for the test data generator script.

Covers expected-use, edge-case, and failure-case scenarios for
``scripts/generate_test_data.py``.
"""

import json
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
from generate_test_data import (
    FIRST_NAMES,
    LAST_NAMES,
    VALID_DOMAINS,
    generate_attendees,
    main,
)


# ── Expected-use tests ──────────────────────────────────────────────


class TestGenerateAttendeesExpected:
    """Expected-use tests for generate_attendees."""

    def test_default_count_returns_200_attendees(self) -> None:
        """It should return exactly 200 attendees by default."""
        result = generate_attendees()
        assert len(result) == 200

    def test_each_attendee_has_required_keys(self) -> None:
        """It should produce dicts with name, email, and domains keys."""
        result = generate_attendees(count=5)
        for attendee in result:
            assert "name" in attendee
            assert "email" in attendee
            assert "domains" in attendee

    def test_emails_are_unique(self) -> None:
        """It should generate unique email addresses across all attendees."""
        result = generate_attendees()
        emails = [a["email"] for a in result]
        assert len(emails) == len(set(emails))

    def test_domains_are_valid(self) -> None:
        """It should only assign domains from the VALID_DOMAINS list."""
        result = generate_attendees(count=50)
        for attendee in result:
            for domain in attendee["domains"]:
                assert domain in VALID_DOMAINS

    def test_domain_count_between_2_and_8(self) -> None:
        """It should assign between 2 and 8 domains per attendee."""
        result = generate_attendees(count=50)
        for attendee in result:
            assert 2 <= len(attendee["domains"]) <= 8

    def test_names_use_predefined_lists(self) -> None:
        """It should build names from FIRST_NAMES and LAST_NAMES."""
        result = generate_attendees(count=20)
        for attendee in result:
            parts = attendee["name"].split(" ", 1)
            assert parts[0] in FIRST_NAMES
            assert parts[1] in LAST_NAMES

    def test_email_contains_zero_padded_index(self) -> None:
        """It should include a zero-padded index in the email local part."""
        result = generate_attendees(count=5)
        assert ".001@" in result[0]["email"]
        assert ".005@" in result[4]["email"]

    def test_output_is_json_serializable(self) -> None:
        """It should produce output that round-trips through JSON."""
        result = generate_attendees(count=10)
        serialized = json.dumps(result)
        deserialized = json.loads(serialized)
        assert deserialized == result


# ── Edge-case tests ─────────────────────────────────────────────────


class TestGenerateAttendeesEdgeCases:
    """Edge-case tests for generate_attendees."""

    def test_count_zero_returns_empty_list(self) -> None:
        """It should return an empty list when count is 0."""
        result = generate_attendees(count=0)
        assert result == []

    def test_count_one_returns_single_attendee(self) -> None:
        """It should return exactly one attendee when count is 1."""
        result = generate_attendees(count=1)
        assert len(result) == 1
        assert ".001@" in result[0]["email"]

    def test_large_count_still_unique_emails(self) -> None:
        """It should maintain email uniqueness even for large counts."""
        result = generate_attendees(count=500)
        emails = [a["email"] for a in result]
        assert len(emails) == len(set(emails))

    def test_domains_have_no_duplicates_per_attendee(self) -> None:
        """It should not assign duplicate domains to a single attendee."""
        result = generate_attendees(count=100)
        for attendee in result:
            assert len(attendee["domains"]) == len(
                set(attendee["domains"])
            )


# ── Failure-case / main() tests ────────────────────────────────────


class TestMainEntryPoint:
    """Tests for the main() CLI entry point."""

    def test_main_writes_default_file(self, tmp_path: Path) -> None:
        """It should write to test_attendees.json in the cwd by default."""
        default_file = tmp_path / "test_attendees.json"
        with patch.object(
            sys, "argv", ["generate_test_data.py"]
        ), patch(
            "generate_test_data.open",
            create=True,
            side_effect=lambda p, *a, **kw: open(
                str(default_file) if p == "test_attendees.json" else p,
                *a,
                **kw,
            ),
        ):
            main()
        data = json.loads(default_file.read_text())
        assert len(data) == 200

    def test_main_writes_to_custom_path(self, tmp_path: Path) -> None:
        """It should write to a user-specified output path."""
        custom_file = tmp_path / "custom_output.json"
        with patch.object(
            sys, "argv", ["generate_test_data.py", str(custom_file)]
        ):
            main()
        data = json.loads(custom_file.read_text())
        assert len(data) == 200
        assert all("name" in a for a in data)

    def test_main_output_is_valid_json(self, tmp_path: Path) -> None:
        """It should produce a valid JSON file that can be parsed."""
        out = tmp_path / "out.json"
        with patch.object(
            sys, "argv", ["generate_test_data.py", str(out)]
        ):
            main()
        data = json.loads(out.read_text())
        assert isinstance(data, list)
