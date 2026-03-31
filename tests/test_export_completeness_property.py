"""Property-based tests for export endpoint completeness.

# Feature: admin-tooling, Property 5: Export endpoint returns complete match data

Validates: Requirements 3.6
"""

import json
import os
import string
import uuid
from typing import Any

import boto3
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from moto import mock_aws

from backend.handlers.export_matches_handler import handler
from backend.models import VALID_DOMAINS


TEST_EVENT_ID = "evt-export-prop"


# ---------------------------------------------------------------------------
# Strategies
# ---------------------------------------------------------------------------

_NAME_ALPHABET = string.ascii_letters + " "


@st.composite
def _attendees_strategy(
    draw: st.DrawFn,
) -> list[dict[str, Any]]:
    """Generate 1-10 attendees with random names, emails, and domains.

    Args:
        draw: Hypothesis draw function.

    Returns:
        list[dict]: Each dict has attendee_id, name, email, domains.
    """
    count = draw(st.integers(min_value=1, max_value=10))
    attendees: list[dict[str, Any]] = []
    for i in range(count):
        name = draw(
            st.text(alphabet=_NAME_ALPHABET, min_size=1, max_size=40).filter(
                lambda s: len(s.strip()) > 0
            )
        ).strip()
        domains = draw(
            st.lists(
                st.sampled_from(VALID_DOMAINS),
                min_size=2,
                max_size=8,
                unique=True,
            )
        )
        attendees.append({
            "attendee_id": str(uuid.uuid4()),
            "name": name,
            "email": f"user{i}@test-export.example",
            "domains": domains,
        })
    return attendees


@st.composite
def _matches_and_attendees_strategy(
    draw: st.DrawFn,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Generate attendees and 1-5 matches pairing attendees from the set.

    Requires at least 2 attendees to form a match pair.

    Args:
        draw: Hypothesis draw function.

    Returns:
        tuple: (matches, attendees) where each match references two attendees.
    """
    attendees = draw(
        _attendees_strategy().filter(lambda a: len(a) >= 2)
    )
    max_matches = min(5, len(attendees) // 2)
    num_matches = draw(st.integers(min_value=1, max_value=max(1, max_matches)))

    # Shuffle indices to pick unique pairs
    indices = list(range(len(attendees)))
    shuffled = draw(st.permutations(indices))

    matches: list[dict[str, Any]] = []
    for m in range(num_matches):
        idx1 = shuffled[m * 2]
        idx2 = shuffled[m * 2 + 1]
        a1 = attendees[idx1]
        a2 = attendees[idx2]
        shared = sorted(set(a1["domains"]) & set(a2["domains"]))
        matches.append({
            "match_id": str(uuid.uuid4()),
            "attendee_1_id": a1["attendee_id"],
            "attendee_2_id": a2["attendee_id"],
            "shared_domains": shared,
        })
    return matches, attendees


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _setup_env(monkeypatch_fn: Any = None) -> None:
    """Set environment variables for mock DynamoDB.

    Args:
        monkeypatch_fn: Optional monkeypatch fixture (unused in os.environ approach).
    """
    os.environ["SIGNUP_TABLE_NAME"] = "SignupTable"
    os.environ["MATCH_TABLE_NAME"] = "MatchTable"
    os.environ["EVENT_CONFIG_TABLE_NAME"] = "EventConfigTable"
    os.environ["AWS_DEFAULT_REGION"] = "us-east-1"
    os.environ["AWS_ACCESS_KEY_ID"] = "testing"
    os.environ["AWS_SECRET_ACCESS_KEY"] = "testing"
    os.environ["AWS_SECURITY_TOKEN"] = "testing"
    os.environ["AWS_SESSION_TOKEN"] = "testing"


def _create_tables() -> None:
    """Create mock SignupTable, MatchTable, and EventConfigTable with composite keys."""
    dynamodb = boto3.resource("dynamodb", region_name="us-east-1")
    dynamodb.create_table(
        TableName="SignupTable",
        KeySchema=[
            {"AttributeName": "event_id", "KeyType": "HASH"},
            {"AttributeName": "email", "KeyType": "RANGE"},
        ],
        AttributeDefinitions=[
            {"AttributeName": "event_id", "AttributeType": "S"},
            {"AttributeName": "email", "AttributeType": "S"},
        ],
        BillingMode="PAY_PER_REQUEST",
    )
    dynamodb.create_table(
        TableName="MatchTable",
        KeySchema=[
            {"AttributeName": "event_id", "KeyType": "HASH"},
            {"AttributeName": "match_id", "KeyType": "RANGE"},
        ],
        AttributeDefinitions=[
            {"AttributeName": "event_id", "AttributeType": "S"},
            {"AttributeName": "match_id", "AttributeType": "S"},
        ],
        BillingMode="PAY_PER_REQUEST",
    )
    dynamodb.create_table(
        TableName="EventConfigTable",
        KeySchema=[{"AttributeName": "event_id", "KeyType": "HASH"}],
        AttributeDefinitions=[
            {"AttributeName": "event_id", "AttributeType": "S"},
        ],
        BillingMode="PAY_PER_REQUEST",
    )


def _insert_attendees(attendees: list[dict[str, Any]]) -> None:
    """Insert attendee records into mock SignupTable.

    Args:
        attendees: List of attendee dicts with attendee_id, name, email, domains.
    """
    table = boto3.resource("dynamodb", region_name="us-east-1").Table("SignupTable")
    for att in attendees:
        table.put_item(
            Item={
                "event_id": TEST_EVENT_ID,
                "email": att["email"],
                "attendee_id": att["attendee_id"],
                "name": att["name"],
                "domains": att["domains"],
                "created_at": "2024-01-01T00:00:00.000000",
            }
        )


def _insert_matches(matches: list[dict[str, Any]]) -> None:
    """Insert match records into mock MatchTable.

    Args:
        matches: List of match dicts with match_id, attendee_1_id, attendee_2_id, shared_domains.
    """
    table = boto3.resource("dynamodb", region_name="us-east-1").Table("MatchTable")
    for match in matches:
        table.put_item(
            Item={
                "event_id": TEST_EVENT_ID,
                "match_id": match["match_id"],
                "attendee_1_id": match["attendee_1_id"],
                "attendee_2_id": match["attendee_2_id"],
                "shared_domains": match["shared_domains"],
                "created_at": "2024-01-01T00:00:00.000000",
            }
        )


# ---------------------------------------------------------------------------
# Property tests
# ---------------------------------------------------------------------------


class TestExportCompletenessProperty:
    """Property 5: Export endpoint returns complete match data.

    # Feature: admin-tooling, Property 5: Export endpoint returns complete match data

    **Validates: Requirements 3.6**
    """

    @settings(deadline=None)
    @given(data=_matches_and_attendees_strategy())
    def test_export_returns_one_record_per_match(
        self,
        data: tuple[list[dict[str, Any]], list[dict[str, Any]]],
    ) -> None:
        """It should return exactly one export record per match in the table.

        **Validates: Requirements 3.6**
        """
        matches, attendees = data
        with mock_aws():
            _setup_env()
            _create_tables()
            _insert_attendees(attendees)
            _insert_matches(matches)

            event = {"queryStringParameters": {"event_id": TEST_EVENT_ID}}
            result = handler(event, None)

            assert result["statusCode"] == 200
            body = json.loads(result["body"])
            assert len(body["matches"]) == len(matches)

    @settings(deadline=None)
    @given(data=_matches_and_attendees_strategy())
    def test_export_records_contain_correct_match_ids(
        self,
        data: tuple[list[dict[str, Any]], list[dict[str, Any]]],
    ) -> None:
        """It should include the correct match_id for every match.

        **Validates: Requirements 3.6**
        """
        matches, attendees = data
        with mock_aws():
            _setup_env()
            _create_tables()
            _insert_attendees(attendees)
            _insert_matches(matches)

            event = {"queryStringParameters": {"event_id": TEST_EVENT_ID}}
            result = handler(event, None)

            body = json.loads(result["body"])
            exported_ids = {m["match_id"] for m in body["matches"]}
            expected_ids = {m["match_id"] for m in matches}
            assert exported_ids == expected_ids

    @settings(deadline=None)
    @given(data=_matches_and_attendees_strategy())
    def test_export_records_have_correct_attendee_details(
        self,
        data: tuple[list[dict[str, Any]], list[dict[str, Any]]],
    ) -> None:
        """It should include correct names and emails for both attendees in each match.

        **Validates: Requirements 3.6**
        """
        matches, attendees = data
        attendee_lookup = {a["attendee_id"]: a for a in attendees}

        with mock_aws():
            _setup_env()
            _create_tables()
            _insert_attendees(attendees)
            _insert_matches(matches)

            event = {"queryStringParameters": {"event_id": TEST_EVENT_ID}}
            result = handler(event, None)

            body = json.loads(result["body"])
            exported_by_id = {m["match_id"]: m for m in body["matches"]}

            for match in matches:
                exported = exported_by_id[match["match_id"]]
                a1 = attendee_lookup[match["attendee_1_id"]]
                a2 = attendee_lookup[match["attendee_2_id"]]

                assert exported["attendee_1_name"] == a1["name"]
                assert exported["attendee_1_email"] == a1["email"]
                assert exported["attendee_2_name"] == a2["name"]
                assert exported["attendee_2_email"] == a2["email"]

    @settings(deadline=None)
    @given(data=_matches_and_attendees_strategy())
    def test_export_records_have_correct_shared_domains(
        self,
        data: tuple[list[dict[str, Any]], list[dict[str, Any]]],
    ) -> None:
        """It should include the correct shared_domains list for each match.

        **Validates: Requirements 3.6**
        """
        matches, attendees = data
        with mock_aws():
            _setup_env()
            _create_tables()
            _insert_attendees(attendees)
            _insert_matches(matches)

            event = {"queryStringParameters": {"event_id": TEST_EVENT_ID}}
            result = handler(event, None)

            body = json.loads(result["body"])
            exported_by_id = {m["match_id"]: m for m in body["matches"]}

            for match in matches:
                exported = exported_by_id[match["match_id"]]
                assert sorted(exported["shared_domains"]) == sorted(
                    match["shared_domains"]
                )

    @settings(deadline=None)
    @given(data=_matches_and_attendees_strategy())
    def test_export_records_have_no_missing_fields(
        self,
        data: tuple[list[dict[str, Any]], list[dict[str, Any]]],
    ) -> None:
        """It should have no missing or empty fields when source data exists.

        **Validates: Requirements 3.6**
        """
        matches, attendees = data
        required_fields = [
            "match_id",
            "attendee_1_name",
            "attendee_1_email",
            "attendee_2_name",
            "attendee_2_email",
            "shared_domains",
        ]

        with mock_aws():
            _setup_env()
            _create_tables()
            _insert_attendees(attendees)
            _insert_matches(matches)

            event = {"queryStringParameters": {"event_id": TEST_EVENT_ID}}
            result = handler(event, None)

            body = json.loads(result["body"])
            for exported in body["matches"]:
                for field in required_fields:
                    assert field in exported, f"Missing field: {field}"
                    assert exported[field] is not None, f"None field: {field}"
                # String fields must be non-empty when source data exists
                assert exported["match_id"] != ""
                assert exported["attendee_1_name"] != ""
                assert exported["attendee_1_email"] != ""
                assert exported["attendee_2_name"] != ""
                assert exported["attendee_2_email"] != ""
