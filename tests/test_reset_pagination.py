"""Unit tests for DynamoDB query pagination in reset_handler.

Validates that the reset handler correctly processes all items across
multiple DynamoDB query pages when results exceed a single page (via
``LastEvaluatedKey`` continuation).  Covers both ``should_archive=True``
and ``should_archive=False`` code paths.

Requirements: 2.4
"""

import json
from typing import Any
from unittest.mock import MagicMock, patch

import pytest

from backend.handlers.reset_handler import handler, _query_all_items


TEST_EVENT_ID = "evt-pagination-001"


@pytest.fixture(autouse=True)
def _aws_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Set up AWS environment variables for the handler."""
    monkeypatch.setenv("SIGNUP_TABLE_NAME", "SignupTable")
    monkeypatch.setenv("MATCH_TABLE_NAME", "MatchTable")
    monkeypatch.setenv("MATCH_HISTORY_TABLE_NAME", "MatchHistoryTable")
    monkeypatch.setenv("EVENT_CONFIG_TABLE_NAME", "EventConfigTable")
    monkeypatch.setenv("AWS_DEFAULT_REGION", "us-east-1")
    monkeypatch.setenv("POWERTOOLS_LOG_LEVEL", "DEBUG")


def _build_event(event_id: str, archive: bool = True) -> dict:
    """Build an API Gateway proxy event with event_id in the body.

    Args:
        event_id: The event UUID.
        archive: Whether to include archive=True/False.

    Returns:
        dict: API Gateway proxy event dict.
    """
    body: dict[str, Any] = {"event_id": event_id}
    if not archive:
        body["archive"] = False
    return {"body": json.dumps(body)}


def _make_signup_item(event_id: str, index: int) -> dict[str, Any]:
    """Create a fake signup item dict.

    Args:
        event_id: Partition key value.
        index: Unique index for generating email/attendee_id.

    Returns:
        dict: A signup item dict.
    """
    return {
        "event_id": event_id,
        "email": f"user{index}@example.com",
        "attendee_id": f"att-{index}",
        "name": f"User {index}",
        "domains": ["Serverless"],
        "created_at": "2024-01-01T00:00:00.000000",
    }


def _make_match_item(event_id: str, index: int) -> dict[str, Any]:
    """Create a fake match item dict.

    Args:
        event_id: Partition key value.
        index: Unique index for generating match_id.

    Returns:
        dict: A match item dict.
    """
    return {
        "event_id": event_id,
        "match_id": f"match-{index}",
        "attendee_1_id": f"att-{index * 2}",
        "attendee_2_id": f"att-{index * 2 + 1}",
        "shared_domains": ["Serverless"],
        "created_at": "2024-01-01T00:00:00.000000",
    }


def _make_paginated_query_side_effect(
    items: list[dict[str, Any]],
    page_size: int,
) -> list[dict[str, Any]]:
    """Build a list of DynamoDB query responses that simulate pagination.

    Args:
        items: Full list of items to split across pages.
        page_size: Number of items per page.

    Returns:
        list[dict]: Sequence of DynamoDB query response dicts.
    """
    pages: list[dict[str, Any]] = []
    for i in range(0, len(items), page_size):
        page_items = items[i : i + page_size]
        response: dict[str, Any] = {"Items": page_items}
        if i + page_size < len(items):
            response["LastEvaluatedKey"] = {"event_id": items[i + page_size - 1]["event_id"]}
        pages.append(response)
    return pages


# ---------------------------------------------------------------------------
# _query_all_items unit tests
# ---------------------------------------------------------------------------


class TestQueryAllItems:
    """Tests for the _query_all_items pagination helper."""

    def test_it_should_return_all_items_from_single_page(self) -> None:
        """It should return items when query fits in one page."""
        # Arrange
        items = [_make_signup_item(TEST_EVENT_ID, i) for i in range(3)]
        mock_table = MagicMock()
        mock_table.query.return_value = {"Items": items}

        # Act
        result = _query_all_items(mock_table, TEST_EVENT_ID)

        # Assert
        assert len(result) == 3
        assert mock_table.query.call_count == 1

    def test_it_should_return_all_items_across_multiple_pages(self) -> None:
        """It should follow LastEvaluatedKey to collect all pages."""
        # Arrange
        items = [_make_signup_item(TEST_EVENT_ID, i) for i in range(5)]
        pages = _make_paginated_query_side_effect(items, page_size=2)
        mock_table = MagicMock()
        mock_table.query.side_effect = pages

        # Act
        result = _query_all_items(mock_table, TEST_EVENT_ID)

        # Assert
        assert len(result) == 5
        assert mock_table.query.call_count == 3  # 2+2+1

    def test_it_should_return_empty_list_when_no_items(self) -> None:
        """It should return an empty list when query returns no items."""
        # Arrange
        mock_table = MagicMock()
        mock_table.query.return_value = {"Items": []}

        # Act
        result = _query_all_items(mock_table, TEST_EVENT_ID)

        # Assert
        assert result == []
        assert mock_table.query.call_count == 1

    def test_it_should_pass_exclusive_start_key_on_subsequent_pages(self) -> None:
        """It should pass ExclusiveStartKey from LastEvaluatedKey."""
        # Arrange
        last_key = {"event_id": TEST_EVENT_ID, "email": "user1@example.com"}
        mock_table = MagicMock()
        mock_table.query.side_effect = [
            {"Items": [{"id": "1"}], "LastEvaluatedKey": last_key},
            {"Items": [{"id": "2"}]},
        ]

        # Act
        _query_all_items(mock_table, TEST_EVENT_ID)

        # Assert
        second_call_kwargs = mock_table.query.call_args_list[1][1]
        assert second_call_kwargs["ExclusiveStartKey"] == last_key


# ---------------------------------------------------------------------------
# Handler integration tests — archive path (should_archive=True)
# ---------------------------------------------------------------------------


class TestResetPaginationArchivePath:
    """Tests that paginated queries work in the archive code path."""

    @patch("backend.handlers.reset_handler.boto3")
    def test_it_should_archive_and_delete_all_items_across_pages(
        self, mock_boto3: MagicMock,
    ) -> None:
        """It should process all signups and matches from paginated queries when archiving."""
        # Arrange
        signup_items = [_make_signup_item(TEST_EVENT_ID, i) for i in range(6)]
        match_items = [_make_match_item(TEST_EVENT_ID, i) for i in range(4)]

        signup_pages = _make_paginated_query_side_effect(signup_items, page_size=2)
        match_pages = _make_paginated_query_side_effect(match_items, page_size=2)

        mock_signup_table = MagicMock()
        mock_signup_table.query.side_effect = signup_pages

        mock_match_table = MagicMock()
        mock_match_table.query.side_effect = match_pages

        mock_history_table = MagicMock()
        mock_history_batch = MagicMock()
        mock_history_table.batch_writer.return_value.__enter__ = MagicMock(
            return_value=mock_history_batch,
        )
        mock_history_table.batch_writer.return_value.__exit__ = MagicMock(
            return_value=False,
        )

        mock_event_config_table = MagicMock()
        mock_event_config_table.get_item.return_value = {
            "Item": {"event_id": TEST_EVENT_ID, "event_name": "Test Event"},
        }

        # Wire up batch_writer for delete tables
        mock_signup_batch = MagicMock()
        mock_signup_table.batch_writer.return_value.__enter__ = MagicMock(
            return_value=mock_signup_batch,
        )
        mock_signup_table.batch_writer.return_value.__exit__ = MagicMock(
            return_value=False,
        )

        mock_match_batch = MagicMock()
        mock_match_table.batch_writer.return_value.__enter__ = MagicMock(
            return_value=mock_match_batch,
        )
        mock_match_table.batch_writer.return_value.__exit__ = MagicMock(
            return_value=False,
        )

        def table_router(name: str) -> MagicMock:
            return {
                "SignupTable": mock_signup_table,
                "MatchTable": mock_match_table,
                "MatchHistoryTable": mock_history_table,
                "EventConfigTable": mock_event_config_table,
            }[name]

        mock_dynamodb = MagicMock()
        mock_dynamodb.Table.side_effect = table_router
        mock_boto3.resource.return_value = mock_dynamodb

        # Act
        result = handler(_build_event(TEST_EVENT_ID, archive=True), None)

        # Assert
        assert result["statusCode"] == 200
        body = json.loads(result["body"])
        assert body["archived_matches"] == 4
        assert body["deleted_signups"] == 6
        assert body["deleted_matches"] == 4

        # Verify all signup items were deleted
        assert mock_signup_batch.delete_item.call_count == 6
        # Verify all match items were deleted
        assert mock_match_batch.delete_item.call_count == 4
        # Verify all matches were archived
        assert mock_history_batch.put_item.call_count == 4


# ---------------------------------------------------------------------------
# Handler integration tests — no-archive path (should_archive=False)
# ---------------------------------------------------------------------------


class TestResetPaginationNoArchivePath:
    """Tests that paginated queries work in the non-archive code path."""

    @patch("backend.handlers.reset_handler.boto3")
    def test_it_should_delete_all_items_across_pages_without_archiving(
        self, mock_boto3: MagicMock,
    ) -> None:
        """It should process all signups and matches from paginated queries without archiving."""
        # Arrange
        signup_items = [_make_signup_item(TEST_EVENT_ID, i) for i in range(5)]
        match_items = [_make_match_item(TEST_EVENT_ID, i) for i in range(3)]

        signup_pages = _make_paginated_query_side_effect(signup_items, page_size=2)
        match_pages = _make_paginated_query_side_effect(match_items, page_size=2)

        mock_signup_table = MagicMock()
        mock_signup_table.query.side_effect = signup_pages

        mock_match_table = MagicMock()
        mock_match_table.query.side_effect = match_pages

        mock_history_table = MagicMock()
        mock_event_config_table = MagicMock()
        mock_event_config_table.get_item.return_value = {
            "Item": {"event_id": TEST_EVENT_ID, "event_name": "Test Event"},
        }

        # Wire up batch_writer for delete tables
        mock_signup_batch = MagicMock()
        mock_signup_table.batch_writer.return_value.__enter__ = MagicMock(
            return_value=mock_signup_batch,
        )
        mock_signup_table.batch_writer.return_value.__exit__ = MagicMock(
            return_value=False,
        )

        mock_match_batch = MagicMock()
        mock_match_table.batch_writer.return_value.__enter__ = MagicMock(
            return_value=mock_match_batch,
        )
        mock_match_table.batch_writer.return_value.__exit__ = MagicMock(
            return_value=False,
        )

        def table_router(name: str) -> MagicMock:
            return {
                "SignupTable": mock_signup_table,
                "MatchTable": mock_match_table,
                "MatchHistoryTable": mock_history_table,
                "EventConfigTable": mock_event_config_table,
            }[name]

        mock_dynamodb = MagicMock()
        mock_dynamodb.Table.side_effect = table_router
        mock_boto3.resource.return_value = mock_dynamodb

        # Act
        result = handler(_build_event(TEST_EVENT_ID, archive=False), None)

        # Assert
        assert result["statusCode"] == 200
        body = json.loads(result["body"])
        assert body["archived_matches"] == 0
        assert body["deleted_signups"] == 5
        assert body["deleted_matches"] == 3

        # Verify all signup items were deleted
        assert mock_signup_batch.delete_item.call_count == 5
        # Verify all match items were deleted
        assert mock_match_batch.delete_item.call_count == 3
        # Verify no archiving happened
        assert not mock_history_table.batch_writer.called
