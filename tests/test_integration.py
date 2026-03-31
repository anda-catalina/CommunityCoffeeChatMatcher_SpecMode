"""Integration tests for critical paths in Anda's Coffee Chat Matcher.

Tests the full end-to-end flows by chaining Lambda handler calls:
- Signup â†’ list signups
- Signup â†’ match â†’ get results (anonymized)
- Duplicate email prevention

Uses moto mock_aws for DynamoDB and SES mocking.

Requirements: 1.6, 3.1, 5.4, 7.2
"""

import json
from typing import Any

import boto3
import pytest
from moto import mock_aws

from backend.handlers.signup_handler import handler as signup_handler
from backend.handlers.get_signups_handler import handler as get_signups_handler
from backend.handlers.match_handler import handler as match_handler
from backend.handlers.get_results_handler import handler as get_results_handler
from backend.handlers.export_matches_handler import handler as export_matches_handler
from backend.handlers.reset_handler import handler as reset_handler
from backend.handlers.history_handler import handler as history_handler
from backend.handlers.event_config_handler import handler as event_config_handler


TEST_EVENT_ID = "evt-integration-001"


@pytest.fixture(autouse=True)
def _aws_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Set up all required environment variables for Lambda handlers."""
    monkeypatch.setenv("SIGNUP_TABLE_NAME", "SignupTable")
    monkeypatch.setenv("MATCH_TABLE_NAME", "MatchTable")
    monkeypatch.setenv("EVENT_CONFIG_TABLE_NAME", "EventConfigTable")
    monkeypatch.setenv("MATCH_HISTORY_TABLE_NAME", "MatchHistoryTable")
    monkeypatch.setenv("SENDER_EMAIL", "sender@example.com")
    monkeypatch.setenv("AWS_DEFAULT_REGION", "us-east-1")
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "testing")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "testing")
    monkeypatch.setenv("AWS_SECURITY_TOKEN", "testing")
    monkeypatch.setenv("AWS_SESSION_TOKEN", "testing")
    monkeypatch.setenv("POWERTOOLS_LOG_LEVEL", "DEBUG")


def _create_tables() -> None:
    """Create mock DynamoDB tables with composite key schemas."""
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
    dynamodb.create_table(
        TableName="MatchHistoryTable",
        KeySchema=[
            {"AttributeName": "event_name", "KeyType": "HASH"},
            {"AttributeName": "timestamp", "KeyType": "RANGE"},
        ],
        AttributeDefinitions=[
            {"AttributeName": "event_name", "AttributeType": "S"},
            {"AttributeName": "timestamp", "AttributeType": "S"},
        ],
        BillingMode="PAY_PER_REQUEST",
    )


def _verify_ses() -> None:
    """Verify sender email identity in mock SES."""
    ses = boto3.client("ses", region_name="us-east-1")
    ses.verify_email_identity(EmailAddress="sender@example.com")


def _make_signup_event(body: dict[str, Any]) -> dict[str, Any]:
    """Build a minimal API Gateway proxy event for POST /signup.

    Args:
        body: Request body dict to JSON-serialize. event_id is automatically added.

    Returns:
        dict: API Gateway proxy event.
    """
    body_with_event = {**body, "event_id": TEST_EVENT_ID}
    return {"body": json.dumps(body_with_event)}


# ---------------------------------------------------------------------------
# Integration test: Full signup flow
# ---------------------------------------------------------------------------


class TestFullSignupFlow:
    """Integration tests for POST /signup â†’ GET /signups."""

    @mock_aws
    def test_signup_then_list_includes_new_attendee(self) -> None:
        """It should return the new attendee in GET /signups after signup."""
        # Arrange
        _create_tables()
        signup_data: dict[str, Any] = {
            "name": "Alice Smith",
            "email": "alice@example.com",
            "domains": ["Serverless", "AI/ML"],
        }

        # Act â€” signup
        signup_result = signup_handler(_make_signup_event(signup_data), None)
        assert signup_result["statusCode"] == 201
        signup_body = json.loads(signup_result["body"])
        attendee_id: str = signup_body["attendee_id"]

        # Act â€” list signups
        list_result = get_signups_handler(
            {"queryStringParameters": {"event_id": TEST_EVENT_ID}}, None,
        )
        assert list_result["statusCode"] == 200
        list_body = json.loads(list_result["body"])

        # Assert â€” attendee appears in the list
        attendees = list_body["attendees"]
        assert len(attendees) == 1
        attendee = attendees[0]
        assert attendee["attendee_id"] == attendee_id
        assert attendee["name"] == "Alice Smith"
        assert attendee["domains"] == ["Serverless", "AI/ML"]

    @mock_aws
    def test_signup_list_excludes_email(self) -> None:
        """It should not expose email addresses in GET /signups response."""
        # Arrange
        _create_tables()
        signup_data: dict[str, Any] = {
            "name": "Bob Jones",
            "email": "bob@example.com",
            "domains": ["Sécurité", "Conteneurs"],
        }

        # Act
        signup_handler(_make_signup_event(signup_data), None)
        list_result = get_signups_handler(
            {"queryStringParameters": {"event_id": TEST_EVENT_ID}}, None,
        )
        list_body = json.loads(list_result["body"])

        # Assert â€” no email field in response
        attendee = list_body["attendees"][0]
        assert "email" not in attendee

    @mock_aws
    def test_multiple_signups_all_appear_in_list(self) -> None:
        """It should list all signed-up attendees after multiple signups."""
        # Arrange
        _create_tables()
        signups = [
            {"name": "Alice", "email": "alice@example.com", "domains": ["Serverless", "AI/ML"]},
            {"name": "Bob", "email": "bob@example.com", "domains": ["Sécurité", "Conteneurs"]},
            {"name": "Carol", "email": "carol@example.com", "domains": ["DevOps & CI/CD", "Développement de carrière"]},
        ]

        # Act
        for data in signups:
            result = signup_handler(_make_signup_event(data), None)
            assert result["statusCode"] == 201

        list_result = get_signups_handler(
            {"queryStringParameters": {"event_id": TEST_EVENT_ID}}, None,
        )
        list_body = json.loads(list_result["body"])

        # Assert
        assert len(list_body["attendees"]) == 3
        names = {a["name"] for a in list_body["attendees"]}
        assert names == {"Alice", "Bob", "Carol"}


# ---------------------------------------------------------------------------
# Integration test: Full match flow
# ---------------------------------------------------------------------------


class TestFullMatchFlow:
    """Integration tests for POST /signup â†’ POST /match â†’ GET /results."""

    @mock_aws
    def test_match_then_results_returns_anonymized_pairs(self) -> None:
        """It should return anonymized pairs with no PII in GET /results."""
        # Arrange â€” sign up two attendees
        _create_tables()
        _verify_ses()
        signups = [
            {"name": "Alice Smith", "email": "alice@example.com", "domains": ["Serverless", "AI/ML"]},
            {"name": "Bob Jones", "email": "bob@example.com", "domains": ["Serverless", "Sécurité"]},
        ]
        for data in signups:
            result = signup_handler(_make_signup_event(data), None)
            assert result["statusCode"] == 201

        # Act â€” trigger matching
        match_result = match_handler(
            {"body": json.dumps({"event_id": TEST_EVENT_ID})}, None,
        )
        assert match_result["statusCode"] == 200
        match_body = json.loads(match_result["body"])
        assert len(match_body["matches"]) == 1

        # Act â€” get results
        results_result = get_results_handler(
            {"queryStringParameters": {"event_id": TEST_EVENT_ID}}, None,
        )
        assert results_result["statusCode"] == 200
        results_body = json.loads(results_result["body"])

        # Assert â€” results contain anonymized avatar data
        assert len(results_body["matches"]) == 1
        pair = results_body["matches"][0]
        assert "match_id" in pair
        assert "shared_domains" in pair

        for key in ("attendee_1", "attendee_2"):
            avatar = pair[key]
            assert "attendee_id" in avatar
            assert "initials" in avatar
            assert "color" in avatar
            assert "domains" in avatar
            # PII must not be present
            assert "name" not in avatar
            assert "email" not in avatar

    @mock_aws
    def test_results_avatars_have_valid_format(self) -> None:
        """It should return initials as uppercase and color as hex string."""
        # Arrange
        _create_tables()
        _verify_ses()
        signups = [
            {"name": "Alice Smith", "email": "alice@example.com", "domains": ["Serverless", "AI/ML"]},
            {"name": "Bob Jones", "email": "bob@example.com", "domains": ["Serverless", "Sécurité"]},
        ]
        for data in signups:
            signup_handler(_make_signup_event(data), None)

        # Act
        match_handler(
            {"body": json.dumps({"event_id": TEST_EVENT_ID})}, None,
        )
        results_result = get_results_handler(
            {"queryStringParameters": {"event_id": TEST_EVENT_ID}}, None,
        )
        results_body = json.loads(results_result["body"])

        # Assert
        pair = results_body["matches"][0]
        for key in ("attendee_1", "attendee_2"):
            avatar = pair[key]
            assert len(avatar["initials"]) in (1, 2)
            assert avatar["initials"] == avatar["initials"].upper()
            assert avatar["color"].startswith("#")
            assert len(avatar["color"]) == 7

    @mock_aws
    def test_match_produces_correct_pair_count(self) -> None:
        """It should produce exactly N/2 pairs for N even attendees."""
        # Arrange â€” 4 attendees
        _create_tables()
        _verify_ses()
        signups = [
            {"name": "Alice", "email": "a@example.com", "domains": ["Serverless", "AI/ML"]},
            {"name": "Bob", "email": "b@example.com", "domains": ["Serverless", "Sécurité"]},
            {"name": "Carol", "email": "c@example.com", "domains": ["AI/ML", "DevOps & CI/CD"]},
            {"name": "Dave", "email": "d@example.com", "domains": ["Sécurité", "DevOps & CI/CD"]},
        ]
        for data in signups:
            signup_handler(_make_signup_event(data), None)

        # Act
        match_result = match_handler(
            {"body": json.dumps({"event_id": TEST_EVENT_ID})}, None,
        )
        match_body = json.loads(match_result["body"])

        results_result = get_results_handler(
            {"queryStringParameters": {"event_id": TEST_EVENT_ID}}, None,
        )
        results_body = json.loads(results_result["body"])

        # Assert
        assert len(match_body["matches"]) == 2
        assert len(results_body["matches"]) == 2


# ---------------------------------------------------------------------------
# Integration test: Duplicate email prevention
# ---------------------------------------------------------------------------


class TestDuplicateEmailPrevention:
    """Integration tests for duplicate email rejection across the flow."""

    @mock_aws
    def test_duplicate_email_returns_409(self) -> None:
        """It should return 409 when signing up with an existing email."""
        # Arrange
        _create_tables()
        signup_data: dict[str, Any] = {
            "name": "Alice Smith",
            "email": "alice@example.com",
            "domains": ["Serverless", "AI/ML"],
        }

        # Act â€” first signup succeeds
        first_result = signup_handler(_make_signup_event(signup_data), None)
        assert first_result["statusCode"] == 201

        # Act â€” second signup with same email
        second_result = signup_handler(_make_signup_event(signup_data), None)

        # Assert
        assert second_result["statusCode"] == 409
        error_body = json.loads(second_result["body"])
        assert error_body["error"] == "Email already registered"

    @mock_aws
    def test_duplicate_does_not_increase_attendee_count(self) -> None:
        """It should keep attendee count unchanged after duplicate attempt."""
        # Arrange
        _create_tables()
        signup_data: dict[str, Any] = {
            "name": "Alice Smith",
            "email": "alice@example.com",
            "domains": ["Serverless", "AI/ML"],
        }

        # Act
        signup_handler(_make_signup_event(signup_data), None)
        signup_handler(_make_signup_event(signup_data), None)  # duplicate

        list_result = get_signups_handler(
            {"queryStringParameters": {"event_id": TEST_EVENT_ID}}, None,
        )
        list_body = json.loads(list_result["body"])

        # Assert â€” still only 1 attendee
        assert len(list_body["attendees"]) == 1

    @mock_aws
    def test_duplicate_preserves_original_record(self) -> None:
        """It should not overwrite the original attendee on duplicate."""
        # Arrange
        _create_tables()
        original: dict[str, Any] = {
            "name": "Alice Smith",
            "email": "alice@example.com",
            "domains": ["Serverless", "AI/ML"],
        }
        duplicate: dict[str, Any] = {
            "name": "Alice Different",
            "email": "alice@example.com",
            "domains": ["Sécurité", "Conteneurs"],
        }

        # Act
        first_result = signup_handler(_make_signup_event(original), None)
        first_id = json.loads(first_result["body"])["attendee_id"]
        signup_handler(_make_signup_event(duplicate), None)

        list_result = get_signups_handler(
            {"queryStringParameters": {"event_id": TEST_EVENT_ID}}, None,
        )
        list_body = json.loads(list_result["body"])

        # Assert â€” original data preserved
        attendee = list_body["attendees"][0]
        assert attendee["attendee_id"] == first_id
        assert attendee["name"] == "Alice Smith"
        assert attendee["domains"] == ["Serverless", "AI/ML"]


# ---------------------------------------------------------------------------
# Integration test: Export matches flow
# ---------------------------------------------------------------------------


class TestExportMatchesFlow:
    """Integration tests for signup â†’ match â†’ GET /export-matches.

    Requirements: 3.6
    """

    @mock_aws
    def test_export_returns_correct_attendee_details(self) -> None:
        """It should return match records with correct names, emails, and shared domains."""
        # Arrange â€” sign up 2 attendees and trigger matching
        _create_tables()
        _verify_ses()
        signups = [
            {"name": "Alice Smith", "email": "alice@example.com", "domains": ["Serverless", "AI/ML"]},
            {"name": "Bob Jones", "email": "bob@example.com", "domains": ["Serverless", "Sécurité"]},
        ]
        for data in signups:
            result = signup_handler(_make_signup_event(data), None)
            assert result["statusCode"] == 201

        match_result = match_handler(
            {"body": json.dumps({"event_id": TEST_EVENT_ID})}, None,
        )
        assert match_result["statusCode"] == 200

        # Act â€” call export handler
        export_result = export_matches_handler(
            {"queryStringParameters": {"event_id": TEST_EVENT_ID}}, None,
        )
        assert export_result["statusCode"] == 200
        export_body = json.loads(export_result["body"])

        # Assert â€” one match with correct attendee data
        assert "event_name" in export_body
        matches = export_body["matches"]
        assert len(matches) == 1

        match = matches[0]
        assert "match_id" in match
        assert "shared_domains" in match

        names = {match["attendee_1_name"], match["attendee_2_name"]}
        emails = {match["attendee_1_email"], match["attendee_2_email"]}
        assert names == {"Alice Smith", "Bob Jones"}
        assert emails == {"alice@example.com", "bob@example.com"}
        assert "Serverless" in match["shared_domains"]


# ---------------------------------------------------------------------------
# Integration test: Reset flow
# ---------------------------------------------------------------------------


class TestResetFlow:
    """Integration tests for signup â†’ match â†’ POST /reset.

    Requirements: 4.3, 4.5, 4.6
    """

    @mock_aws
    def test_reset_clears_tables_and_archives_history(self) -> None:
        """It should empty Signup and Match tables and populate MatchHistory."""
        # Arrange â€” sign up attendees and trigger matching
        _create_tables()
        _verify_ses()
        signups = [
            {"name": "Alice Smith", "email": "alice@example.com", "domains": ["Serverless", "AI/ML"]},
            {"name": "Bob Jones", "email": "bob@example.com", "domains": ["Serverless", "Sécurité"]},
        ]
        for data in signups:
            result = signup_handler(_make_signup_event(data), None)
            assert result["statusCode"] == 201

        match_result = match_handler(
            {"body": json.dumps({"event_id": TEST_EVENT_ID})}, None,
        )
        assert match_result["statusCode"] == 200

        # Act â€” call reset handler
        reset_result = reset_handler(
            {"body": json.dumps({"event_id": TEST_EVENT_ID})}, None,
        )
        assert reset_result["statusCode"] == 200
        reset_body = json.loads(reset_result["body"])
        assert reset_body["message"] == "Reset complete"
        assert reset_body["archived_matches"] == 1
        assert reset_body["deleted_signups"] == 2
        assert reset_body["deleted_matches"] == 1

        # Assert â€” Signup and Match tables are empty
        dynamodb = boto3.resource("dynamodb", region_name="us-east-1")
        signup_items = dynamodb.Table("SignupTable").scan()["Items"]
        match_items = dynamodb.Table("MatchTable").scan()["Items"]
        assert len(signup_items) == 0
        assert len(match_items) == 0

        # Assert â€” MatchHistory has archived records with correct data
        history_items = dynamodb.Table("MatchHistoryTable").scan()["Items"]
        assert len(history_items) == 1
        record = history_items[0]
        assert "event_name" in record
        assert "timestamp" in record
        assert "match_id" in record
        archived_names = {record["attendee_1_name"], record["attendee_2_name"]}
        assert archived_names == {"Alice Smith", "Bob Jones"}


# ---------------------------------------------------------------------------
# Integration test: Event config flow
# ---------------------------------------------------------------------------


class TestEventConfigFlow:
    """Integration tests for PUT /event-config â†’ GET /event-config.

    Requirements: 5.2
    """

    @mock_aws
    def test_event_config_round_trip(self) -> None:
        """It should return the same event name after PUT then GET."""
        # Arrange
        _create_tables()

        # Act â€” PUT a custom event name
        put_event: dict[str, Any] = {
            "httpMethod": "PUT",
            "body": json.dumps({"event_id": TEST_EVENT_ID, "event_name": "re:Invent 2025"}),
        }
        put_result = event_config_handler(put_event, None)
        assert put_result["statusCode"] == 200

        # Act â€” GET the event name back
        get_event: dict[str, Any] = {
            "httpMethod": "GET",
            "queryStringParameters": {"event_id": TEST_EVENT_ID},
        }
        get_result = event_config_handler(get_event, None)
        assert get_result["statusCode"] == 200
        get_body = json.loads(get_result["body"])

        # Assert â€” round-trip returns the same name
        assert get_body["event_name"] == "re:Invent 2025"

    @mock_aws
    def test_event_config_default_when_not_set(self) -> None:
        """It should return default name when no config exists."""
        # Arrange
        _create_tables()

        # Act â€” GET without any prior PUT
        get_event: dict[str, Any] = {
            "httpMethod": "GET",
            "queryStringParameters": {"event_id": TEST_EVENT_ID},
        }
        get_result = event_config_handler(get_event, None)
        assert get_result["statusCode"] == 200
        get_body = json.loads(get_result["body"])

        # Assert â€” default name returned
        assert get_body["event_name"] == "Anda's Coffee Chat Matcher"


# ---------------------------------------------------------------------------
# Integration test: History flow
# ---------------------------------------------------------------------------


class TestHistoryFlow:
    """Integration tests for multiple resets â†’ GET /history.

    Requirements: 4.10
    """

    @mock_aws
    def test_history_returns_multiple_event_summaries(self) -> None:
        """It should return one summary per reset with correct match counts."""
        # Arrange â€” first event: 2 attendees â†’ 1 match â†’ reset
        _create_tables()
        _verify_ses()
        signups_1 = [
            {"name": "Alice", "email": "alice@example.com", "domains": ["Serverless", "AI/ML"]},
            {"name": "Bob", "email": "bob@example.com", "domains": ["Serverless", "Sécurité"]},
        ]
        for data in signups_1:
            signup_handler(_make_signup_event(data), None)
        match_handler(
            {"body": json.dumps({"event_id": TEST_EVENT_ID})}, None,
        )
        reset_handler(
            {"body": json.dumps({"event_id": TEST_EVENT_ID})}, None,
        )

        # Arrange â€” second event: 4 attendees â†’ 2 matches â†’ reset
        signups_2 = [
            {"name": "Carol", "email": "carol@example.com", "domains": ["AI/ML", "DevOps & CI/CD"]},
            {"name": "Dave", "email": "dave@example.com", "domains": ["AI/ML", "Sécurité"]},
            {"name": "Eve", "email": "eve@example.com", "domains": ["Conteneurs", "Développement de carrière"]},
            {"name": "Frank", "email": "frank@example.com", "domains": ["Conteneurs", "DevOps & CI/CD"]},
        ]
        for data in signups_2:
            signup_handler(_make_signup_event(data), None)
        match_handler(
            {"body": json.dumps({"event_id": TEST_EVENT_ID})}, None,
        )
        reset_handler(
            {"body": json.dumps({"event_id": TEST_EVENT_ID})}, None,
        )

        # Act â€” call history handler
        history_result = history_handler({}, None)
        assert history_result["statusCode"] == 200
        history_body = json.loads(history_result["body"])

        # Assert â€” 2 event entries with correct match counts
        events = history_body["events"]
        assert len(events) == 2
        counts = sorted([e["match_count"] for e in events])
        assert counts == [1, 2]


# ---------------------------------------------------------------------------
# Integration test: Multi-event data isolation
# ---------------------------------------------------------------------------


EVENT_A = "evt-isolation-aaa"
EVENT_B = "evt-isolation-bbb"


def _make_signup_for_event(event_id: str, body: dict[str, Any]) -> dict[str, Any]:
    """Build a POST /signup event scoped to a specific event_id.

    Args:
        event_id: The event UUID to scope the signup to.
        body: Request body dict with name, email, domains.

    Returns:
        dict: API Gateway proxy event.
    """
    return {"body": json.dumps({**body, "event_id": event_id})}


class TestMultiEventIsolation:
    """Integration tests verifying that two events don't see each other's data.

    Requirements: 7.2, 7.3, 7.7, 7.8, 7.9, 7.10, 7.11
    """

    @mock_aws
    def test_signups_are_isolated_between_events(self) -> None:
        """It should return only the event's own attendees from GET /signups."""
        # Arrange â€” sign up different attendees to each event
        _create_tables()
        event_a_signups = [
            {"name": "Alice", "email": "alice@example.com", "domains": ["Serverless", "AI/ML"]},
            {"name": "Bob", "email": "bob@example.com", "domains": ["Sécurité", "Conteneurs"]},
        ]
        event_b_signups = [
            {"name": "Carol", "email": "carol@example.com", "domains": ["DevOps & CI/CD", "Développement de carrière"]},
            {"name": "Dave", "email": "dave@example.com", "domains": ["Données & analytique", "AI/ML"]},
            {"name": "Eve", "email": "eve@example.com", "domains": ["Conteneurs", "Sécurité"]},
        ]
        for data in event_a_signups:
            result = signup_handler(_make_signup_for_event(EVENT_A, data), None)
            assert result["statusCode"] == 201
        for data in event_b_signups:
            result = signup_handler(_make_signup_for_event(EVENT_B, data), None)
            assert result["statusCode"] == 201

        # Act â€” list signups for each event
        list_a = get_signups_handler(
            {"queryStringParameters": {"event_id": EVENT_A}}, None,
        )
        list_b = get_signups_handler(
            {"queryStringParameters": {"event_id": EVENT_B}}, None,
        )

        # Assert â€” each event sees only its own attendees
        attendees_a = json.loads(list_a["body"])["attendees"]
        attendees_b = json.loads(list_b["body"])["attendees"]
        assert len(attendees_a) == 2
        assert len(attendees_b) == 3
        names_a = {a["name"] for a in attendees_a}
        names_b = {a["name"] for a in attendees_b}
        assert names_a == {"Alice", "Bob"}
        assert names_b == {"Carol", "Dave", "Eve"}

    @mock_aws
    def test_results_and_export_are_isolated_between_events(self) -> None:
        """It should return matches/export only for the matched event, empty for the other."""
        # Arrange â€” sign up attendees to both events, match only EVENT_A
        _create_tables()
        _verify_ses()
        for data in [
            {"name": "Alice", "email": "alice@example.com", "domains": ["Serverless", "AI/ML"]},
            {"name": "Bob", "email": "bob@example.com", "domains": ["Serverless", "Sécurité"]},
        ]:
            signup_handler(_make_signup_for_event(EVENT_A, data), None)
        for data in [
            {"name": "Carol", "email": "carol@example.com", "domains": ["DevOps & CI/CD", "Développement de carrière"]},
            {"name": "Dave", "email": "dave@example.com", "domains": ["DevOps & CI/CD", "AI/ML"]},
        ]:
            signup_handler(_make_signup_for_event(EVENT_B, data), None)

        # Act â€” trigger matching for EVENT_A only
        match_result = match_handler(
            {"body": json.dumps({"event_id": EVENT_A})}, None,
        )
        assert match_result["statusCode"] == 200

        # Assert â€” GET /results for EVENT_A returns matches
        results_a = get_results_handler(
            {"queryStringParameters": {"event_id": EVENT_A}}, None,
        )
        assert results_a["statusCode"] == 200
        results_a_body = json.loads(results_a["body"])
        assert len(results_a_body["matches"]) == 1

        # Assert â€” GET /results for EVENT_B returns empty
        results_b = get_results_handler(
            {"queryStringParameters": {"event_id": EVENT_B}}, None,
        )
        assert results_b["statusCode"] == 200
        results_b_body = json.loads(results_b["body"])
        assert len(results_b_body["matches"]) == 0

        # Assert â€” GET /export-matches for EVENT_A returns data
        export_a = export_matches_handler(
            {"queryStringParameters": {"event_id": EVENT_A}}, None,
        )
        assert export_a["statusCode"] == 200
        export_a_body = json.loads(export_a["body"])
        assert len(export_a_body["matches"]) == 1

        # Assert â€” GET /export-matches for EVENT_B returns empty
        export_b = export_matches_handler(
            {"queryStringParameters": {"event_id": EVENT_B}}, None,
        )
        assert export_b["statusCode"] == 200
        export_b_body = json.loads(export_b["body"])
        assert len(export_b_body["matches"]) == 0

    @mock_aws
    def test_reset_only_clears_target_event(self) -> None:
        """It should clear EVENT_A's data but leave EVENT_B's data intact after reset."""
        # Arrange â€” sign up and match both events
        _create_tables()
        _verify_ses()
        for data in [
            {"name": "Alice", "email": "alice@example.com", "domains": ["Serverless", "AI/ML"]},
            {"name": "Bob", "email": "bob@example.com", "domains": ["Serverless", "Sécurité"]},
        ]:
            signup_handler(_make_signup_for_event(EVENT_A, data), None)
        for data in [
            {"name": "Carol", "email": "carol@example.com", "domains": ["DevOps & CI/CD", "Développement de carrière"]},
            {"name": "Dave", "email": "dave@example.com", "domains": ["DevOps & CI/CD", "AI/ML"]},
        ]:
            signup_handler(_make_signup_for_event(EVENT_B, data), None)

        match_handler({"body": json.dumps({"event_id": EVENT_A})}, None)
        match_handler({"body": json.dumps({"event_id": EVENT_B})}, None)

        # Act â€” reset EVENT_A only
        reset_result = reset_handler(
            {"body": json.dumps({"event_id": EVENT_A})}, None,
        )
        assert reset_result["statusCode"] == 200
        reset_body = json.loads(reset_result["body"])
        assert reset_body["message"] == "Reset complete"
        assert reset_body["deleted_signups"] == 2
        assert reset_body["deleted_matches"] == 1

        # Assert â€” EVENT_A signups and matches are cleared
        list_a = get_signups_handler(
            {"queryStringParameters": {"event_id": EVENT_A}}, None,
        )
        assert len(json.loads(list_a["body"])["attendees"]) == 0

        results_a = get_results_handler(
            {"queryStringParameters": {"event_id": EVENT_A}}, None,
        )
        assert len(json.loads(results_a["body"])["matches"]) == 0

        # Assert â€” EVENT_B signups and matches remain intact
        list_b = get_signups_handler(
            {"queryStringParameters": {"event_id": EVENT_B}}, None,
        )
        attendees_b = json.loads(list_b["body"])["attendees"]
        assert len(attendees_b) == 2
        assert {a["name"] for a in attendees_b} == {"Carol", "Dave"}

        results_b = get_results_handler(
            {"queryStringParameters": {"event_id": EVENT_B}}, None,
        )
        assert len(json.loads(results_b["body"])["matches"]) == 1

        export_b = export_matches_handler(
            {"queryStringParameters": {"event_id": EVENT_B}}, None,
        )
        export_b_body = json.loads(export_b["body"])
        assert len(export_b_body["matches"]) == 1
        names_b = {export_b_body["matches"][0]["attendee_1_name"], export_b_body["matches"][0]["attendee_2_name"]}
        assert names_b == {"Carol", "Dave"}
