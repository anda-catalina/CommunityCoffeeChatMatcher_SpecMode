"""Unit tests for backend.models module.

Tests cover expected use, edge cases, and failure cases for all
Pydantic models and the VALID_DOMAINS constant.
"""

import pytest
from pydantic import ValidationError

from backend.models import (
    DEFAULT_DOMAINS,
    VALID_DOMAINS,
    Attendee,
    AvatarData,
    DomainList,
    EventConfig,
    ExportMatchRecord,
    InterestDomain,
    MatchHistoryRecord,
    MatchPair,
    SignupRequest,
)


class TestDefaultDomains:
    """Tests for the DEFAULT_DOMAINS constant."""

    def test_contains_all_eight_domains_with_emoji(self) -> None:
        """It should contain exactly 8 domains, each with name and emoji."""
        assert len(DEFAULT_DOMAINS) == 8
        for d in DEFAULT_DOMAINS:
            assert "name" in d
            assert "emoji" in d
            assert isinstance(d["name"], str)
            assert isinstance(d["emoji"], str)
            assert len(d["name"]) > 0
            assert len(d["emoji"]) > 0


class TestValidDomains:
    """Tests for the VALID_DOMAINS constant."""

    def test_contains_all_eight_domains(self) -> None:
        """It should contain exactly 8 predefined interest domains."""
        assert len(VALID_DOMAINS) == 8
        expected = {
            "Serverless",
            "Conteneurs",
            "AI/ML",
            "Sécurité",
            "DevOps & CI/CD",
            "Données & analytique",
            "Community Building",
            "Développement de carrière",
        }
        assert set(VALID_DOMAINS) == expected

    def test_derived_from_default_domains(self) -> None:
        """It should be derived from DEFAULT_DOMAINS names."""
        assert VALID_DOMAINS == [d["name"] for d in DEFAULT_DOMAINS]


class TestSignupRequest:
    """Tests for the SignupRequest model."""

    def test_valid_signup(self) -> None:
        """It should accept a valid signup with name, email, and 2+ domains."""
        sr = SignupRequest(
            name="Alice Smith",
            email="alice@example.com",
            domains=["Serverless", "AI/ML"],
        )
        assert sr.name == "Alice Smith"
        assert sr.email == "alice@example.com"
        assert sr.domains == ["Serverless", "AI/ML"]

    def test_name_sanitization_strips_whitespace(self) -> None:
        """It should strip leading/trailing whitespace from name."""
        sr = SignupRequest(
            name="  Bob  ",
            email="bob@example.com",
            domains=["Sécurité", "Conteneurs"],
        )
        assert sr.name == "Bob"

    def test_name_sanitization_removes_html_tags(self) -> None:
        """It should remove HTML tags from name."""
        sr = SignupRequest(
            name="<b>Carol</b>",
            email="carol@example.com",
            domains=["Serverless", "AI/ML"],
        )
        assert sr.name == "Carol"

    def test_name_at_max_length(self) -> None:
        """It should accept a name of exactly 100 characters."""
        long_name = "A" * 100
        sr = SignupRequest(
            name=long_name,
            email="test@example.com",
            domains=["Serverless", "AI/ML"],
        )
        assert len(sr.name) == 100

    def test_name_empty_rejected(self) -> None:
        """It should reject an empty name."""
        with pytest.raises(ValidationError, match="Name must not be empty"):
            SignupRequest(
                name="",
                email="test@example.com",
                domains=["Serverless", "AI/ML"],
            )

    def test_name_whitespace_only_rejected(self) -> None:
        """It should reject a name that is only whitespace."""
        with pytest.raises(ValidationError, match="Name must not be empty"):
            SignupRequest(
                name="   ",
                email="test@example.com",
                domains=["Serverless", "AI/ML"],
            )

    def test_name_over_100_chars_rejected(self) -> None:
        """It should reject a name exceeding 100 characters."""
        with pytest.raises(
            ValidationError, match="Name must be at most 100 characters"
        ):
            SignupRequest(
                name="A" * 101,
                email="test@example.com",
                domains=["Serverless", "AI/ML"],
            )

    def test_invalid_email_rejected(self) -> None:
        """It should reject an invalid email format."""
        with pytest.raises(ValidationError):
            SignupRequest(
                name="Test",
                email="not-an-email",
                domains=["Serverless", "AI/ML"],
            )

    def test_fewer_than_2_domains_rejected(self) -> None:
        """It should reject fewer than 2 domains."""
        with pytest.raises(
            ValidationError, match="At least 2 domains required"
        ):
            SignupRequest(
                name="Test",
                email="test@example.com",
                domains=["Serverless"],
            )

    def test_more_than_8_domains_rejected(self) -> None:
        """It should reject more than 8 domains."""
        with pytest.raises(
            ValidationError, match="At most 8 domains allowed"
        ):
            SignupRequest(
                name="Test",
                email="test@example.com",
                domains=VALID_DOMAINS + ["Extra"],
            )

    def test_invalid_domain_rejected(self) -> None:
        """It should reject domains not in VALID_DOMAINS."""
        with pytest.raises(ValidationError, match="Invalid domain"):
            SignupRequest(
                name="Test",
                email="test@example.com",
                domains=["Serverless", "InvalidDomain"],
            )

    def test_all_8_domains_accepted(self) -> None:
        """It should accept all 8 valid domains."""
        sr = SignupRequest(
            name="Test",
            email="test@example.com",
            domains=list(VALID_DOMAINS),
        )
        assert len(sr.domains) == 8


class TestAttendee:
    """Tests for the Attendee model."""

    def test_valid_attendee(self) -> None:
        """It should create an attendee with all required fields."""
        a = Attendee(
            attendee_id="uuid-123",
            name="Alice",
            email="alice@example.com",
            domains=["Serverless"],
        )
        assert a.attendee_id == "uuid-123"
        assert a.name == "Alice"


class TestMatchPair:
    """Tests for the MatchPair model."""

    def test_valid_match_pair(self) -> None:
        """It should create a match pair with all required fields."""
        mp = MatchPair(
            match_id="m-1",
            attendee_1_id="a1",
            attendee_2_id="a2",
            shared_domains=["AI/ML"],
        )
        assert mp.match_id == "m-1"
        assert mp.shared_domains == ["AI/ML"]


class TestAvatarData:
    """Tests for the AvatarData model."""

    def test_valid_avatar_data(self) -> None:
        """It should create avatar data with all required fields."""
        av = AvatarData(
            attendee_id="a1",
            initials="AS",
            color="#A3C4F3",
            domains=["Serverless"],
        )
        assert av.initials == "AS"
        assert av.color == "#A3C4F3"


class TestEventConfig:
    """Tests for the EventConfig model."""

    def test_valid_event_config(self) -> None:
        """It should accept a valid event config with non-empty name."""
        ec = EventConfig(
            config_key="current_event",
            event_name="AWS Summit Paris",
        )
        assert ec.config_key == "current_event"
        assert ec.event_name == "AWS Summit Paris"

    def test_event_name_strips_whitespace(self) -> None:
        """It should strip leading/trailing whitespace from event name."""
        ec = EventConfig(
            config_key="current_event",
            event_name="  re:Invent 2025  ",
        )
        assert ec.event_name == "re:Invent 2025"

    def test_event_name_at_max_length(self) -> None:
        """It should accept an event name of exactly 200 characters."""
        name = "A" * 200
        ec = EventConfig(config_key="current_event", event_name=name)
        assert len(ec.event_name) == 200

    def test_event_name_empty_rejected(self) -> None:
        """It should reject an empty event name."""
        with pytest.raises(
            ValidationError, match="Event name must not be empty"
        ):
            EventConfig(config_key="current_event", event_name="")

    def test_event_name_whitespace_only_rejected(self) -> None:
        """It should reject a whitespace-only event name."""
        with pytest.raises(
            ValidationError, match="Event name must not be empty"
        ):
            EventConfig(config_key="current_event", event_name="   ")

    def test_event_name_over_200_chars_rejected(self) -> None:
        """It should reject an event name exceeding 200 characters."""
        with pytest.raises(
            ValidationError,
            match="Event name must be at most 200 characters",
        ):
            EventConfig(
                config_key="current_event", event_name="A" * 201
            )


class TestMatchHistoryRecord:
    """Tests for the MatchHistoryRecord model."""

    def test_valid_match_history_record(self) -> None:
        """It should create a match history record with all fields."""
        rec = MatchHistoryRecord(
            event_name="AWS Summit Paris",
            timestamp="2025-01-15T10:00:00Z",
            match_id="m-1",
            attendee_1_name="Alice",
            attendee_1_email="alice@example.com",
            attendee_2_name="Bob",
            attendee_2_email="bob@example.com",
            shared_domains=["Serverless", "AI/ML"],
        )
        assert rec.event_name == "AWS Summit Paris"
        assert rec.match_id == "m-1"
        assert rec.shared_domains == ["Serverless", "AI/ML"]


class TestExportMatchRecord:
    """Tests for the ExportMatchRecord model."""

    def test_valid_export_match_record(self) -> None:
        """It should create an export match record with all fields."""
        rec = ExportMatchRecord(
            match_id="m-1",
            attendee_1_name="Alice",
            attendee_1_email="alice@example.com",
            attendee_2_name="Bob",
            attendee_2_email="bob@example.com",
            shared_domains=["Security"],
        )
        assert rec.match_id == "m-1"
        assert rec.attendee_1_name == "Alice"
        assert rec.attendee_2_email == "bob@example.com"


class TestInterestDomain:
    """Tests for the InterestDomain model."""

    def test_valid_domain_with_emoji(self) -> None:
        """It should accept a valid domain name with emoji."""
        d = InterestDomain(name="Serverless", emoji="⚡")
        assert d.name == "Serverless"
        assert d.emoji == "⚡"

    def test_valid_domain_without_emoji(self) -> None:
        """It should accept a domain with default empty emoji."""
        d = InterestDomain(name="AI/ML")
        assert d.name == "AI/ML"
        assert d.emoji == ""

    def test_name_strips_whitespace(self) -> None:
        """It should strip leading/trailing whitespace from name."""
        d = InterestDomain(name="  Serverless  ")
        assert d.name == "Serverless"

    def test_name_at_max_length(self) -> None:
        """It should accept a name of exactly 50 characters."""
        name = "A" * 50
        d = InterestDomain(name=name)
        assert len(d.name) == 50

    def test_name_empty_rejected(self) -> None:
        """It should reject an empty domain name."""
        with pytest.raises(
            ValidationError, match="Domain name must not be empty"
        ):
            InterestDomain(name="")

    def test_name_whitespace_only_rejected(self) -> None:
        """It should reject a whitespace-only domain name."""
        with pytest.raises(
            ValidationError, match="Domain name must not be empty"
        ):
            InterestDomain(name="   ")

    def test_name_over_50_chars_rejected(self) -> None:
        """It should reject a domain name exceeding 50 characters."""
        with pytest.raises(
            ValidationError,
            match="Domain name must be at most 50 characters",
        ):
            InterestDomain(name="A" * 51)

    def test_emoji_two_code_points_accepted(self) -> None:
        """It should accept an emoji with exactly 2 Unicode code points."""
        d = InterestDomain(name="Test", emoji="🇫🇷"[:2])
        assert len(d.emoji) <= 2

    def test_emoji_over_2_code_points_rejected(self) -> None:
        """It should reject an emoji exceeding 2 Unicode code points."""
        with pytest.raises(
            ValidationError,
            match="Emoji must be at most 2 Unicode code points",
        ):
            InterestDomain(name="Test", emoji="abc")


class TestDomainList:
    """Tests for the DomainList model."""

    def test_valid_domain_list(self) -> None:
        """It should accept a valid list of 2+ unique domains."""
        dl = DomainList(
            domains=[
                InterestDomain(name="Serverless", emoji="⚡"),
                InterestDomain(name="AI/ML", emoji="🤖"),
            ]
        )
        assert len(dl.domains) == 2
        assert dl.domains[0].name == "Serverless"
        assert dl.domains[1].name == "AI/ML"

    def test_exactly_20_domains_accepted(self) -> None:
        """It should accept a list of exactly 20 domains."""
        domains = [
            InterestDomain(name=f"Domain {i}") for i in range(20)
        ]
        dl = DomainList(domains=domains)
        assert len(dl.domains) == 20

    def test_fewer_than_2_domains_rejected(self) -> None:
        """It should reject a list with fewer than 2 domains."""
        with pytest.raises(
            ValidationError, match="At least 2 domains required"
        ):
            DomainList(
                domains=[InterestDomain(name="Only One")]
            )

    def test_more_than_20_domains_rejected(self) -> None:
        """It should reject a list with more than 20 domains."""
        domains = [
            InterestDomain(name=f"Domain {i}") for i in range(21)
        ]
        with pytest.raises(
            ValidationError, match="At most 20 domains allowed"
        ):
            DomainList(domains=domains)

    def test_duplicate_names_rejected(self) -> None:
        """It should reject a list with duplicate domain names."""
        with pytest.raises(
            ValidationError, match="Domain names must be unique"
        ):
            DomainList(
                domains=[
                    InterestDomain(name="Same"),
                    InterestDomain(name="Same"),
                ]
            )

    def test_empty_list_rejected(self) -> None:
        """It should reject an empty domain list."""
        with pytest.raises(
            ValidationError, match="At least 2 domains required"
        ):
            DomainList(domains=[])
