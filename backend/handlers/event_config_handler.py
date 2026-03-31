"""Lambda handler for GET/PUT /event-config — event configuration.

Handles both GET and PUT methods via dispatch:
- GET: returns the event name and domain list from Event_Config_Table
  for the given event_id (query parameter), defaulting to
  "Anda's Coffee Chat Matcher" and DEFAULT_DOMAINS if not configured.
- PUT: validates and stores a new event name (non-empty, ≤200 chars
  after trimming) and optional domain list for the given event_id
  (body field).  Uses update_item so omitting domains preserves
  any previously stored list.

Returns:
    200 on success, 400 on invalid input, 405 on unsupported method,
    500 on unexpected errors.

Requirements: 7.5, 3.3, 3.4, 3.5
"""

import json
import os
import traceback
from typing import Any

import boto3
from aws_lambda_powertools import Logger
from botocore.exceptions import ClientError
from pydantic import ValidationError

from backend.models import (
    DEFAULT_DOMAINS,
    DEFAULT_EMAIL_TEMPLATE,
    DomainList,
    EmailTemplate,
    InterestDomain,
)


logger = Logger(service="event_config_handler")

_CORS_HEADERS: dict[str, str] = {
    "Access-Control-Allow-Origin": "*",
    "Access-Control-Allow-Headers": "Content-Type",
    "Access-Control-Allow-Methods": "OPTIONS,GET,PUT",
}

_DEFAULT_EVENT_NAME: str = "Anda's Coffee Chat Matcher"
_MAX_EVENT_NAME_LENGTH: int = 200


def _build_response(status_code: int, body: dict) -> dict:
    """Build an API Gateway-compatible HTTP response dict.

    Args:
        status_code: HTTP status code for the response.
        body: Response payload to JSON-serialize.

    Returns:
        dict: API Gateway proxy response with CORS headers.
    """
    return {
        "statusCode": status_code,
        "headers": _CORS_HEADERS,
        "body": json.dumps(body),
    }


def _get_http_method(event: dict) -> str:
    """Extract the HTTP method from an API Gateway proxy event.

    Checks both top-level ``httpMethod`` and the nested
    ``requestContext.httpMethod`` for compatibility with different
    API Gateway event formats.

    Args:
        event: API Gateway proxy event dict.

    Returns:
        str: The HTTP method in uppercase, or empty string if not found.
    """
    method = event.get("httpMethod") or event.get(
        "requestContext", {},
    ).get("httpMethod", "")
    return method.upper() if method else ""


def _handle_get(event_config_table: Any, event: dict) -> dict:
    """Handle GET /event-config — return the event name for a given event_id.

    Extracts ``event_id`` from query string parameters and looks up the
    event configuration in Event_Config_Table.

    Args:
        event_config_table: DynamoDB Table resource for Event_Config_Table.
        event: API Gateway proxy event dict.

    Returns:
        dict: API Gateway proxy response with the event name.
    """
    # Extract event_id from query parameters
    params = event.get("queryStringParameters") or {}
    event_id: str | None = params.get("event_id")

    if not event_id or not isinstance(event_id, str) or not event_id.strip():
        logger.warning("Missing or empty event_id query parameter")
        return _build_response(
            400, {"error": "event_id query parameter is required"},
        )

    try:
        response = event_config_table.get_item(
            Key={"event_id": event_id},
        )
        item = response.get("Item")
        if item and item.get("event_name"):
            event_name = item["event_name"]
            logger.info("Returning configured event name for event_id=%s", event_id)
        else:
            event_name = _DEFAULT_EVENT_NAME
            logger.info(
                "No event config found for event_id=%s, returning default",
                event_id,
            )

        # Domain list: use stored or fall back to defaults
        raw_domains = item.get("domains") if item else None
        if raw_domains and isinstance(raw_domains, list):
            domains = raw_domains
        else:
            domains = DEFAULT_DOMAINS

        domain_names: list[str] = [d["name"] for d in domains]

        # Email template: use stored or fall back to default
        raw_template = item.get("email_template") if item else None
        if (
            raw_template
            and isinstance(raw_template, dict)
            and raw_template.get("subject")
            and raw_template.get("body")
        ):
            email_template = raw_template
        else:
            email_template = DEFAULT_EMAIL_TEMPLATE

    except ClientError as exc:
        logger.error(
            "DynamoDB GetItem failed on Event_Config_Table: %s",
            exc.response["Error"]["Message"],
        )
        return _build_response(500, {"error": "Internal server error"})

    return _build_response(200, {
        "event_name": event_name,
        "domains": domains,
        "domain_names": domain_names,
        "email_template": email_template,
    })


def _handle_put(event_config_table: Any, raw_body: str | None) -> dict:
    """Handle PUT /event-config — update event name and optional domains.

    Parses the JSON body, validates the event_id and event_name fields,
    and optionally validates a ``domains`` list using the ``DomainList``
    model.  Uses DynamoDB ``update_item`` so that omitting ``domains``
    from the request preserves any previously stored domain list.

    Args:
        event_config_table: DynamoDB Table resource for Event_Config_Table.
        raw_body: The raw request body string from the API Gateway event.

    Returns:
        dict: API Gateway proxy response with 200 on success, 400 on
            validation failure, or 500 on DynamoDB errors.
    """
    # Parse request body
    try:
        body: dict = json.loads(raw_body or "{}")
    except (json.JSONDecodeError, TypeError):
        logger.warning("Malformed JSON body received")
        return _build_response(400, {"error": "Invalid request body"})

    # Extract and validate event_id
    event_id = body.get("event_id")
    if not event_id or not isinstance(event_id, str) or not event_id.strip():
        logger.warning("Missing or empty event_id in request body")
        return _build_response(
            400, {"error": "event_id is required"},
        )

    # Validate event_name
    event_name = body.get("event_name")
    if not isinstance(event_name, str):
        logger.warning("event_name is not a string or is missing")
        return _build_response(
            400,
            {
                "error": "Event name must be a non-empty string "
                "of at most 200 characters",
            },
        )

    event_name = event_name.strip()
    if not event_name or len(event_name) > _MAX_EVENT_NAME_LENGTH:
        logger.warning(
            "event_name validation failed: length=%d after trim",
            len(event_name),
        )
        return _build_response(
            400,
            {
                "error": "Event name must be a non-empty string "
                "of at most 200 characters",
            },
        )

    # Validate optional domains field
    domains_data = body.get("domains")
    validated_domains: list[dict[str, str]] | None = None

    if domains_data is not None:
        try:
            domain_list = DomainList(
                domains=[InterestDomain(**d) for d in domains_data],
            )
            validated_domains = [
                {"name": d.name, "emoji": d.emoji}
                for d in domain_list.domains
            ]
        except (ValidationError, TypeError, ValueError) as exc:
            logger.warning("Domain validation failed: %s", exc)
            return _build_response(400, {"error": str(exc)})

    # Validate optional email_template field
    template_data = body.get("email_template")
    validated_template: dict[str, str] | None = None

    if template_data is not None:
        try:
            tmpl = EmailTemplate(**template_data)
            validated_template = {
                "subject": tmpl.subject,
                "body": tmpl.body,
            }
            if tmpl.body_html:
                validated_template["body_html"] = tmpl.body_html
        except (ValidationError, TypeError, ValueError) as exc:
            logger.warning("Email template validation failed: %s", exc)
            return _build_response(400, {"error": str(exc)})

    # Store in DynamoDB using update_item to preserve existing attributes
    try:
        update_expr = "SET event_name = :en"
        expr_values: dict[str, Any] = {":en": event_name}

        if validated_domains is not None:
            update_expr += ", domains = :dom"
            expr_values[":dom"] = validated_domains

        if validated_template is not None:
            update_expr += ", email_template = :et"
            expr_values[":et"] = validated_template

        event_config_table.update_item(
            Key={"event_id": event_id},
            UpdateExpression=update_expr,
            ExpressionAttributeValues=expr_values,
        )
    except ClientError as exc:
        logger.error(
            "DynamoDB UpdateItem failed on Event_Config_Table: %s",
            exc.response["Error"]["Message"],
        )
        return _build_response(500, {"error": "Internal server error"})

    logger.info("Event config updated for event_id=%s", event_id)
    return _build_response(200, {
        "message": "Event name updated",
        "event_name": event_name,
    })


def handler(event: dict, context: object) -> dict:
    """Handle GET and PUT /event-config requests.

    Dispatches to the appropriate sub-handler based on the HTTP method.
    Returns 405 for unsupported methods.

    Args:
        event: API Gateway proxy event dict.
        context: Lambda context object (unused but required by the runtime).

    Returns:
        dict: API Gateway proxy response with statusCode, headers, and body.
    """
    try:
        event_config_table_name: str = os.environ["EVENT_CONFIG_TABLE_NAME"]

        dynamodb = boto3.resource("dynamodb")
        event_config_table = dynamodb.Table(event_config_table_name)

        method = _get_http_method(event)
        logger.info("Received %s /event-config request", method)

        if method == "GET":
            return _handle_get(event_config_table, event)
        elif method == "PUT":
            return _handle_put(event_config_table, event.get("body"))
        else:
            logger.warning("Unsupported HTTP method: %s", method)
            return _build_response(405, {"error": "Method not allowed"})

    except Exception:
        logger.error(
            "Unhandled exception in event_config_handler:\n%s",
            traceback.format_exc(),
        )
        return _build_response(500, {"error": "Internal server error"})
