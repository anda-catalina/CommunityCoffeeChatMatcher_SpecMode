"""Unit tests for backend.handlers.event_config_handler module.

Tests cover expected use (GET default, GET with config, PUT valid name,
PUT then GET round-trip), edge cases (whitespace-padded name, exactly
200 chars), and failure cases (empty name, over 200 chars, invalid JSON,
missing table, missing event_id) using moto to mock DynamoDB.

Event_Config_Table uses event_id as PK (multi-tenancy).
"""

import json

import boto3
import pytest
from moto import mock_aws

from backend.handlers.event_config_handler import handler
from backend.models import DEFAULT_DOMAINS

_TEST_EVENT_ID = "evt-aaa-111"
_TEST_EVENT_ID_2 = "evt-bbb-222"

_DEFAULT_DOMAIN_NAMES: list[str] = [d["name"] for d in DEFAULT_DOMAINS]


@pytest.fixture(autouse=True)
def _aws_env(monkeypatch):
    """Set up AWS environment variables for mock DynamoDB."""
    monkeypatch.setenv("EVENT_CONFIG_TABLE_NAME", "EventConfigTable")
    monkeypatch.setenv("AWS_DEFAULT_REGION", "us-east-1")
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "testing")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "testing")
    monkeypatch.setenv("AWS_SECURITY_TOKEN", "testing")
    monkeypatch.setenv("AWS_SESSION_TOKEN", "testing")
    monkeypatch.setenv("POWERTOOLS_LOG_LEVEL", "DEBUG")


def _create_table() -> None:
    """Create mock EventConfigTable with event_id as PK."""
    dynamodb = boto3.resource("dynamodb", region_name="us-east-1")
    dynamodb.create_table(
        TableName="EventConfigTable",
        KeySchema=[{"AttributeName": "event_id", "KeyType": "HASH"}],
        AttributeDefinitions=[
            {"AttributeName": "event_id", "AttributeType": "S"},
        ],
        BillingMode="PAY_PER_REQUEST",
    )


def _set_event_config(event_id: str, event_name: str) -> None:
    """Set the event name in the mock EventConfigTable for a given event_id."""
    table = boto3.resource("dynamodb", region_name="us-east-1").Table(
        "EventConfigTable"
    )
    table.put_item(
        Item={"event_id": event_id, "event_name": event_name},
    )


def _set_event_config_with_domains(
    event_id: str,
    event_name: str,
    domains: list[dict[str, str]],
) -> None:
    """Set event config with custom domains in the mock EventConfigTable."""
    table = boto3.resource("dynamodb", region_name="us-east-1").Table(
        "EventConfigTable"
    )
    table.put_item(
        Item={
            "event_id": event_id,
            "event_name": event_name,
            "domains": domains,
        },
    )


def _make_get_event(event_id: str | None = None) -> dict:
    """Build a minimal API Gateway GET event with optional event_id query param."""
    evt: dict = {"httpMethod": "GET"}
    if event_id is not None:
        evt["queryStringParameters"] = {"event_id": event_id}
    return evt


def _make_put_event(body: str | dict | None = None) -> dict:
    """Build a minimal API Gateway PUT event.

    Args:
        body: Request body — dict is JSON-serialized, str used as-is,
            None omits the body key.
    """
    event: dict = {"httpMethod": "PUT"}
    if isinstance(body, dict):
        event["body"] = json.dumps(body)
    elif body is not None:
        event["body"] = body
    return event


# ---------------------------------------------------------------------------
# Expected-use tests
# ---------------------------------------------------------------------------


class TestEventConfigExpectedUse:
    """Tests for expected GET and PUT /event-config flows."""

    @mock_aws
    def test_get_returns_default_when_no_config(self) -> None:
        """It should return default event name and DEFAULT_DOMAINS when no config exists."""
        _create_table()

        result = handler(_make_get_event(_TEST_EVENT_ID), None)

        assert result["statusCode"] == 200
        body = json.loads(result["body"])
        assert body["event_name"] == "Anda's Coffee Chat Matcher"
        assert body["domains"] == DEFAULT_DOMAINS
        assert body["domain_names"] == _DEFAULT_DOMAIN_NAMES

    @mock_aws
    def test_get_returns_configured_event_name(self) -> None:
        """It should return the stored event name and DEFAULT_DOMAINS when no custom domains."""
        _create_table()
        _set_event_config(_TEST_EVENT_ID, "AWS Summit Paris")

        result = handler(_make_get_event(_TEST_EVENT_ID), None)

        assert result["statusCode"] == 200
        body = json.loads(result["body"])
        assert body["event_name"] == "AWS Summit Paris"
        assert body["domains"] == DEFAULT_DOMAINS
        assert body["domain_names"] == _DEFAULT_DOMAIN_NAMES

    @mock_aws
    def test_put_valid_name_returns_200(self) -> None:
        """It should store and return the event name on valid PUT."""
        _create_table()

        result = handler(
            _make_put_event({
                "event_id": _TEST_EVENT_ID,
                "event_name": "re:Invent 2025",
            }),
            None,
        )

        assert result["statusCode"] == 200
        body = json.loads(result["body"])
        assert body["message"] == "Event name updated"
        assert body["event_name"] == "re:Invent 2025"

    @mock_aws
    def test_put_then_get_round_trip(self) -> None:
        """It should return the same name via GET after a successful PUT."""
        _create_table()

        handler(
            _make_put_event({
                "event_id": _TEST_EVENT_ID,
                "event_name": "DevDay Berlin",
            }),
            None,
        )
        result = handler(_make_get_event(_TEST_EVENT_ID), None)

        assert result["statusCode"] == 200
        body = json.loads(result["body"])
        assert body["event_name"] == "DevDay Berlin"

    @mock_aws
    def test_response_includes_cors_headers(self) -> None:
        """It should include CORS headers in the response."""
        _create_table()

        result = handler(_make_get_event(_TEST_EVENT_ID), None)

        assert result["headers"]["Access-Control-Allow-Origin"] == "*"
        assert result["headers"]["Access-Control-Allow-Headers"] == "Content-Type"
        assert result["headers"]["Access-Control-Allow-Methods"] == "OPTIONS,GET,PUT"


# ---------------------------------------------------------------------------
# Edge-case tests
# ---------------------------------------------------------------------------


class TestEventConfigEdgeCases:
    """Tests for edge cases in event config handling."""

    @mock_aws
    def test_put_trims_whitespace_padded_name(self) -> None:
        """It should trim leading/trailing whitespace from event name."""
        _create_table()

        result = handler(
            _make_put_event({
                "event_id": _TEST_EVENT_ID,
                "event_name": "  Summit Tokyo  ",
            }),
            None,
        )

        assert result["statusCode"] == 200
        body = json.loads(result["body"])
        assert body["event_name"] == "Summit Tokyo"

        # Verify stored value is also trimmed
        get_result = handler(_make_get_event(_TEST_EVENT_ID), None)
        get_body = json.loads(get_result["body"])
        assert get_body["event_name"] == "Summit Tokyo"

    @mock_aws
    def test_put_exactly_200_chars_succeeds(self) -> None:
        """It should accept an event name of exactly 200 characters."""
        _create_table()
        name_200 = "A" * 200

        result = handler(
            _make_put_event({
                "event_id": _TEST_EVENT_ID,
                "event_name": name_200,
            }),
            None,
        )

        assert result["statusCode"] == 200
        body = json.loads(result["body"])
        assert body["event_name"] == name_200
        assert len(body["event_name"]) == 200

    @mock_aws
    def test_put_overwrites_existing_config(self) -> None:
        """It should overwrite the previous event name on subsequent PUT."""
        _create_table()
        _set_event_config(_TEST_EVENT_ID, "Old Event")

        handler(
            _make_put_event({
                "event_id": _TEST_EVENT_ID,
                "event_name": "New Event",
            }),
            None,
        )
        result = handler(_make_get_event(_TEST_EVENT_ID), None)

        body = json.loads(result["body"])
        assert body["event_name"] == "New Event"

    @mock_aws
    def test_unsupported_method_returns_405(self) -> None:
        """It should return 405 for unsupported HTTP methods."""
        _create_table()

        result = handler({"httpMethod": "DELETE"}, None)

        assert result["statusCode"] == 405
        body = json.loads(result["body"])
        assert body["error"] == "Method not allowed"

    @mock_aws
    def test_method_from_request_context(self) -> None:
        """It should read httpMethod from requestContext if top-level missing."""
        _create_table()
        _set_event_config(_TEST_EVENT_ID, "Context Event")

        event = {
            "requestContext": {"httpMethod": "GET"},
            "queryStringParameters": {"event_id": _TEST_EVENT_ID},
        }
        result = handler(event, None)

        assert result["statusCode"] == 200
        body = json.loads(result["body"])
        assert body["event_name"] == "Context Event"

    @mock_aws
    def test_event_isolation_different_events(self) -> None:
        """It should return different configs for different event_ids."""
        _create_table()
        _set_event_config(_TEST_EVENT_ID, "Event Alpha")
        _set_event_config(_TEST_EVENT_ID_2, "Event Beta")

        result_1 = handler(_make_get_event(_TEST_EVENT_ID), None)
        result_2 = handler(_make_get_event(_TEST_EVENT_ID_2), None)

        body_1 = json.loads(result_1["body"])
        body_2 = json.loads(result_2["body"])
        assert body_1["event_name"] == "Event Alpha"
        assert body_2["event_name"] == "Event Beta"


# ---------------------------------------------------------------------------
# Failure-case tests
# ---------------------------------------------------------------------------


class TestEventConfigFailures:
    """Tests for error handling in event config handler."""

    @mock_aws
    def test_get_missing_event_id_returns_400(self) -> None:
        """It should return 400 when event_id query param is missing on GET."""
        _create_table()

        result = handler(_make_get_event(), None)

        assert result["statusCode"] == 400
        body = json.loads(result["body"])
        assert "event_id" in body["error"]

    @mock_aws
    def test_get_empty_event_id_returns_400(self) -> None:
        """It should return 400 when event_id query param is empty on GET."""
        _create_table()

        result = handler(_make_get_event(""), None)

        assert result["statusCode"] == 400
        body = json.loads(result["body"])
        assert "event_id" in body["error"]

    @mock_aws
    def test_put_missing_event_id_returns_400(self) -> None:
        """It should return 400 when event_id is missing from PUT body."""
        _create_table()

        result = handler(
            _make_put_event({"event_name": "Test Event"}), None,
        )

        assert result["statusCode"] == 400
        body = json.loads(result["body"])
        assert "event_id" in body["error"]

    @mock_aws
    def test_put_empty_name_returns_400(self) -> None:
        """It should return 400 when event name is empty."""
        _create_table()

        result = handler(
            _make_put_event({
                "event_id": _TEST_EVENT_ID,
                "event_name": "",
            }),
            None,
        )

        assert result["statusCode"] == 400
        body = json.loads(result["body"])
        assert body["error"] == (
            "Event name must be a non-empty string "
            "of at most 200 characters"
        )

    @mock_aws
    def test_put_whitespace_only_name_returns_400(self) -> None:
        """It should return 400 when event name is whitespace only."""
        _create_table()

        result = handler(
            _make_put_event({
                "event_id": _TEST_EVENT_ID,
                "event_name": "   ",
            }),
            None,
        )

        assert result["statusCode"] == 400
        body = json.loads(result["body"])
        assert "non-empty" in body["error"]

    @mock_aws
    def test_put_name_over_200_chars_returns_400(self) -> None:
        """It should return 400 when event name exceeds 200 characters."""
        _create_table()
        name_201 = "B" * 201

        result = handler(
            _make_put_event({
                "event_id": _TEST_EVENT_ID,
                "event_name": name_201,
            }),
            None,
        )

        assert result["statusCode"] == 400
        body = json.loads(result["body"])
        assert "200 characters" in body["error"]

    @mock_aws
    def test_put_invalid_json_body_returns_400(self) -> None:
        """It should return 400 when the request body is not valid JSON."""
        _create_table()

        result = handler(_make_put_event("not-json{{{"), None)

        assert result["statusCode"] == 400
        body = json.loads(result["body"])
        assert body["error"] == "Invalid request body"

    @mock_aws
    def test_put_missing_event_name_field_returns_400(self) -> None:
        """It should return 400 when event_name field is missing from body."""
        _create_table()

        result = handler(
            _make_put_event({
                "event_id": _TEST_EVENT_ID,
                "other_field": "value",
            }),
            None,
        )

        assert result["statusCode"] == 400
        body = json.loads(result["body"])
        assert "non-empty" in body["error"]

    @mock_aws
    def test_put_non_string_event_name_returns_400(self) -> None:
        """It should return 400 when event_name is not a string."""
        _create_table()

        result = handler(
            _make_put_event({
                "event_id": _TEST_EVENT_ID,
                "event_name": 12345,
            }),
            None,
        )

        assert result["statusCode"] == 400
        body = json.loads(result["body"])
        assert "non-empty" in body["error"]

    @mock_aws
    def test_get_returns_500_when_table_missing(self) -> None:
        """It should return 500 when EventConfigTable does not exist."""
        result = handler(_make_get_event(_TEST_EVENT_ID), None)

        assert result["statusCode"] == 500
        body = json.loads(result["body"])
        assert "error" in body

    @mock_aws
    def test_put_returns_500_when_table_missing(self) -> None:
        """It should return 500 when EventConfigTable does not exist."""
        result = handler(
            _make_put_event({
                "event_id": _TEST_EVENT_ID,
                "event_name": "Test",
            }),
            None,
        )

        assert result["statusCode"] == 500
        body = json.loads(result["body"])
        assert "error" in body


# ---------------------------------------------------------------------------
# Domain-related GET tests (Task 2.1)
# ---------------------------------------------------------------------------


class TestEventConfigGetDomains:
    """Tests for GET /event-config domain fields (Requirements 3.1, 3.2, 3.6)."""

    @mock_aws
    def test_get_returns_custom_domains_when_stored(self) -> None:
        """It should return stored domains when event has custom domains configured."""
        _create_table()
        custom_domains = [
            {"name": "Cloud", "emoji": "☁️"},
            {"name": "Security", "emoji": "🔒"},
        ]
        _set_event_config_with_domains(
            _TEST_EVENT_ID, "Custom Event", custom_domains,
        )

        result = handler(_make_get_event(_TEST_EVENT_ID), None)

        assert result["statusCode"] == 200
        body = json.loads(result["body"])
        assert body["domains"] == custom_domains
        assert body["domain_names"] == ["Cloud", "Security"]

    @mock_aws
    def test_get_returns_defaults_when_domains_absent(self) -> None:
        """It should return DEFAULT_DOMAINS when event has no domains attribute."""
        _create_table()
        _set_event_config(_TEST_EVENT_ID, "No Domains Event")

        result = handler(_make_get_event(_TEST_EVENT_ID), None)

        assert result["statusCode"] == 200
        body = json.loads(result["body"])
        assert body["domains"] == DEFAULT_DOMAINS
        assert body["domain_names"] == _DEFAULT_DOMAIN_NAMES

    @mock_aws
    def test_get_domain_names_matches_domains_order(self) -> None:
        """It should return domain_names in the same order as domains."""
        _create_table()
        custom_domains = [
            {"name": "Zebra", "emoji": "🦓"},
            {"name": "Alpha", "emoji": "🅰️"},
            {"name": "Middle", "emoji": ""},
        ]
        _set_event_config_with_domains(
            _TEST_EVENT_ID, "Ordered Event", custom_domains,
        )

        result = handler(_make_get_event(_TEST_EVENT_ID), None)

        body = json.loads(result["body"])
        assert body["domain_names"] == ["Zebra", "Alpha", "Middle"]

    @mock_aws
    def test_get_returns_defaults_when_no_item_exists(self) -> None:
        """It should return DEFAULT_DOMAINS when no item exists for event_id."""
        _create_table()

        result = handler(_make_get_event(_TEST_EVENT_ID), None)

        assert result["statusCode"] == 200
        body = json.loads(result["body"])
        assert body["domains"] == DEFAULT_DOMAINS
        assert body["domain_names"] == _DEFAULT_DOMAIN_NAMES


# ---------------------------------------------------------------------------
# Domain-related PUT tests (Task 2.2)
# ---------------------------------------------------------------------------


class TestEventConfigPutDomains:
    """Tests for PUT /event-config domain support (Requirements 3.3, 3.4, 3.5)."""

    @mock_aws
    def test_put_with_valid_domains_stores_and_get_returns_them(self) -> None:
        """It should store valid domains on PUT and return them on GET."""
        _create_table()
        domains = [
            {"name": "Cloud", "emoji": "☁️"},
            {"name": "Security", "emoji": "🔒"},
            {"name": "DevOps", "emoji": "🔄"},
        ]

        put_result = handler(
            _make_put_event({
                "event_id": _TEST_EVENT_ID,
                "event_name": "Domain Event",
                "domains": domains,
            }),
            None,
        )
        assert put_result["statusCode"] == 200

        get_result = handler(_make_get_event(_TEST_EVENT_ID), None)
        body = json.loads(get_result["body"])
        assert body["domains"] == domains
        assert body["domain_names"] == ["Cloud", "Security", "DevOps"]

    @mock_aws
    def test_put_without_domains_preserves_existing_domains(self) -> None:
        """It should preserve existing domains when PUT body omits domains field."""
        _create_table()
        original_domains = [
            {"name": "AI", "emoji": "🤖"},
            {"name": "Data", "emoji": "📊"},
        ]
        _set_event_config_with_domains(
            _TEST_EVENT_ID, "Original Event", original_domains,
        )

        # PUT without domains — should only update event_name
        put_result = handler(
            _make_put_event({
                "event_id": _TEST_EVENT_ID,
                "event_name": "Updated Name",
            }),
            None,
        )
        assert put_result["statusCode"] == 200

        get_result = handler(_make_get_event(_TEST_EVENT_ID), None)
        body = json.loads(get_result["body"])
        assert body["event_name"] == "Updated Name"
        assert body["domains"] == original_domains

    @mock_aws
    def test_put_with_domains_then_put_without_preserves(self) -> None:
        """It should preserve domains across a PUT-with then PUT-without sequence."""
        _create_table()
        domains = [
            {"name": "Serverless", "emoji": "⚡"},
            {"name": "Containers", "emoji": "📦"},
        ]

        # First PUT: set domains
        handler(
            _make_put_event({
                "event_id": _TEST_EVENT_ID,
                "event_name": "Event V1",
                "domains": domains,
            }),
            None,
        )

        # Second PUT: update name only, no domains
        handler(
            _make_put_event({
                "event_id": _TEST_EVENT_ID,
                "event_name": "Event V2",
            }),
            None,
        )

        get_result = handler(_make_get_event(_TEST_EVENT_ID), None)
        body = json.loads(get_result["body"])
        assert body["event_name"] == "Event V2"
        assert body["domains"] == domains

    @mock_aws
    def test_put_fewer_than_2_domains_returns_400(self) -> None:
        """It should return 400 when domains list has fewer than 2 items."""
        _create_table()

        result = handler(
            _make_put_event({
                "event_id": _TEST_EVENT_ID,
                "event_name": "Bad Event",
                "domains": [{"name": "Only One", "emoji": ""}],
            }),
            None,
        )

        assert result["statusCode"] == 400
        body = json.loads(result["body"])
        assert "2 domains" in body["error"]

    @mock_aws
    def test_put_more_than_20_domains_returns_400(self) -> None:
        """It should return 400 when domains list exceeds 20 items."""
        _create_table()
        too_many = [
            {"name": f"Domain {i}", "emoji": ""} for i in range(21)
        ]

        result = handler(
            _make_put_event({
                "event_id": _TEST_EVENT_ID,
                "event_name": "Too Many",
                "domains": too_many,
            }),
            None,
        )

        assert result["statusCode"] == 400
        body = json.loads(result["body"])
        assert "20 domains" in body["error"]

    @mock_aws
    def test_put_duplicate_domain_names_returns_400(self) -> None:
        """It should return 400 when domains list contains duplicate names."""
        _create_table()

        result = handler(
            _make_put_event({
                "event_id": _TEST_EVENT_ID,
                "event_name": "Dup Event",
                "domains": [
                    {"name": "Same", "emoji": ""},
                    {"name": "Same", "emoji": "🔄"},
                ],
            }),
            None,
        )

        assert result["statusCode"] == 400
        body = json.loads(result["body"])
        assert "unique" in body["error"].lower()

    @mock_aws
    def test_put_empty_domain_name_returns_400(self) -> None:
        """It should return 400 when a domain name is empty."""
        _create_table()

        result = handler(
            _make_put_event({
                "event_id": _TEST_EVENT_ID,
                "event_name": "Empty Name",
                "domains": [
                    {"name": "", "emoji": ""},
                    {"name": "Valid", "emoji": ""},
                ],
            }),
            None,
        )

        assert result["statusCode"] == 400
        body = json.loads(result["body"])
        assert "empty" in body["error"].lower()

    @mock_aws
    def test_put_domain_name_over_50_chars_returns_400(self) -> None:
        """It should return 400 when a domain name exceeds 50 characters."""
        _create_table()

        result = handler(
            _make_put_event({
                "event_id": _TEST_EVENT_ID,
                "event_name": "Long Name",
                "domains": [
                    {"name": "A" * 51, "emoji": ""},
                    {"name": "Valid", "emoji": ""},
                ],
            }),
            None,
        )

        assert result["statusCode"] == 400
        body = json.loads(result["body"])
        assert "50 characters" in body["error"]
