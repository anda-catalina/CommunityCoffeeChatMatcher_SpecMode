# Design Document: Customizable Email Templates

## Overview

This feature makes match notification emails customizable per event. Currently, `backend/email_service.py` hardcodes a French email subject and body using `_build_email_body()`. This design adds an `email_template` attribute (with `subject` and `body` fields containing placeholder variables) to the existing `Event_Config_Table` item, a Pydantic `EmailTemplate` model for validation, a `render_template()` function for placeholder substitution, and a Template Editor UI section on the admin page.

The change touches four layers:
1. **Data layer** — a new `email_template` attribute (map with `subject` and `body` strings) on the existing Event_Config_Table item.
2. **API layer** — GET/PUT `/event-config` extended to read/write `email_template`.
3. **Backend logic** — new `render_template()` function in `email_service.py`; `send_match_emails()` accepts an optional template parameter; `match_handler.py` fetches and passes the template.
4. **Frontend** — admin.js gains a Template Editor section (following the Domain Editor pattern) with live preview, placeholder reference, and reset-to-defaults.

No new DynamoDB tables, Lambda functions, or CDK changes are required. The match handler already has read access to Event_Config_Table and already fetches the event config item.

```mermaid
flowchart LR
    subgraph Admin Page
        TE[Template Editor]
    end

    subgraph API
        EC_PUT["PUT /event-config"]
        EC_GET["GET /event-config"]
    end

    subgraph Storage
        ECT[(Event_Config_Table)]
    end

    subgraph Match Flow
        MH[match_handler]
        ES[email_service]
        SES[Amazon SES]
    end

    TE -->|save email_template| EC_PUT
    EC_PUT -->|write email_template attr| ECT
    EC_GET -->|read email_template attr| ECT
    TE -->|load template| EC_GET
    MH -->|fetch email_template| ECT
    MH -->|pass template to| ES
    ES -->|render + send| SES
```

## Architecture

### Design Decisions

1. **Store template as a DynamoDB map attribute** — The `Event_Config_Table` already stores per-event config (event_name, status, domains). Adding an `email_template` attribute (type `M` — map with `subject: S` and `body: S`) keeps all event config in one item. No new table or GSI needed.

2. **No schema migration** — Existing events won't have an `email_template` attribute. All read paths treat a missing attribute as "use the default template." This is backward-compatible, following the same pattern used for the `domains` attribute.

3. **Default template derived from current hardcoded text** — The current `_build_email_body()` output and subject line become the `DEFAULT_EMAIL_TEMPLATE` constant. This ensures zero behavioral change for events without a custom template.

4. **Template rendering via Python `str.format_map()`** — The `render_template()` function uses `str.format_map()` with a custom dict subclass that returns `{key}` for unknown keys. This safely handles the five supported placeholders while leaving unsupported `{...}` tokens unchanged. No regex needed.

5. **`send_match_emails()` accepts optional template** — Rather than having the email service fetch config itself, the match handler passes the template. This keeps the email service stateless and testable without DynamoDB mocking.

6. **PUT /event-config preserves template when omitted** — Uses DynamoDB `update_item` with conditional SET expression, same pattern as the existing domains handling. Omitting `email_template` from the PUT body leaves the stored template unchanged.

7. **Frontend Template Editor follows Domain Editor pattern** — Built dynamically in JS, appended to the event detail section after the Domain Editor. Uses the same save/error/success UX patterns.

### Modified Components

| Component | Change |
|-----------|--------|
| `backend/models.py` | New `EmailTemplate` Pydantic model, `DEFAULT_EMAIL_TEMPLATE` constant |
| `backend/email_service.py` | New `render_template()` function; `_build_email_body()` updated to use it; `send_match_emails()` accepts optional `email_template` param |
| `backend/handlers/event_config_handler.py` | GET returns `email_template`; PUT validates and stores optional `email_template` |
| `backend/handlers/match_handler.py` | Fetches `email_template` from config and passes to `send_match_emails()` |
| `frontend/admin.js` | New Template Editor section with live preview |
| `frontend/admin.html` | No changes needed (Template Editor is built dynamically in JS) |

### No New Infrastructure

All changes fit within existing resources:
- `Event_Config_Table` — new attribute on existing items (schemaless DynamoDB)
- `event_config_handler` Lambda — already has read/write access to Event_Config_Table
- `match_handler` Lambda — already fetches from Event_Config_Table (Step 7 in current code)
- No CDK changes required

## Components and Interfaces

### Backend Changes

#### 1. `backend/models.py` — New EmailTemplate Model and Default Constant

```python
DEFAULT_EMAIL_TEMPLATE: dict[str, str] = {
    "subject": "Coffee Chat Matcher @{event_name} — Votre coffee chat",
    "body": (
        "Bonjour {recipient_name},\n\n"
        "Suite à votre inscription au Coffee Chat Matcher @{event_name}, "
        "vous avez été mis(e) en relation pour un coffee chat !\n\n"
        "Votre partenaire :\n"
        "Nom : {partner_name}\n"
        "Email : {partner_email}\n"
        "Domaines en commun : {shared_domains}\n\n"
        "N'hésitez pas à prendre contact et profitez de votre coffee chat ! ☕\n"
    ),
}


class EmailTemplate(BaseModel):
    """Validated email template with subject and body."""

    subject: str
    body: str

    @field_validator("subject")
    @classmethod
    def subject_must_be_valid(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("Subject must not be empty")
        if len(v) > 200:
            raise ValueError("Subject must be at most 200 characters")
        return v

    @field_validator("body")
    @classmethod
    def body_must_be_valid(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("Body must not be empty")
        if len(v) > 5000:
            raise ValueError("Body must be at most 5000 characters")
        return v
```

#### 2. `backend/email_service.py` — Template Renderer and Updated Email Building

New `render_template()` function:

```python
from backend.models import DEFAULT_EMAIL_TEMPLATE


class _SafeFormatDict(dict):
    """Dict subclass that returns '{key}' for missing keys in format_map."""

    def __missing__(self, key: str) -> str:
        return "{" + key + "}"


def render_template(
    subject_template: str,
    body_template: str,
    recipient_name: str,
    partner_name: str,
    partner_email: str,
    shared_domains: list[str],
    event_name: str,
) -> tuple[str, str]:
    """Render an email template by substituting placeholder variables.

    Supported placeholders: {recipient_name}, {partner_name},
    {partner_email}, {shared_domains}, {event_name}.
    Unknown placeholders are left unchanged.

    Args:
        subject_template: Email subject with placeholders.
        body_template: Email body with placeholders.
        recipient_name: Name of the email recipient.
        partner_name: Name of the matched partner.
        partner_email: Email of the matched partner.
        shared_domains: List of shared interest domains.
        event_name: Name of the event.

    Returns:
        tuple[str, str]: Rendered (subject, body).
    """
    domains_str = ", ".join(shared_domains) if shared_domains else "Aucun"
    values = _SafeFormatDict(
        recipient_name=recipient_name,
        partner_name=partner_name,
        partner_email=partner_email,
        shared_domains=domains_str,
        event_name=event_name,
    )
    return subject_template.format_map(values), body_template.format_map(values)
```

Updated `send_match_emails()` signature:

```python
def send_match_emails(
    matches: list[MatchPair],
    attendees_map: dict[str, Attendee],
    event_name: str = "Coffee Chat Matcher",
    email_template: dict[str, str] | None = None,
) -> list[dict]:
```

Inside the loop, replace the current `_build_email_body()` + hardcoded subject with:

```python
template = email_template or DEFAULT_EMAIL_TEMPLATE
subject, body = render_template(
    subject_template=template["subject"],
    body_template=template["body"],
    recipient_name=recipient.name,
    partner_name=partner.name,
    partner_email=partner.email,
    shared_domains=match.shared_domains,
    event_name=event_name,
)
```

The existing `_build_email_body()` function is kept for backward compatibility but internally delegates to `render_template()` using `DEFAULT_EMAIL_TEMPLATE`.

#### 3. `backend/handlers/event_config_handler.py` — Extended GET/PUT

**GET changes** — After fetching the item, read the `email_template` attribute:

```python
# Email template: use stored or fall back to default
raw_template = item.get("email_template") if item else None
if (raw_template and isinstance(raw_template, dict)
        and raw_template.get("subject") and raw_template.get("body")):
    email_template = raw_template
else:
    email_template = DEFAULT_EMAIL_TEMPLATE

return _build_response(200, {
    "event_name": event_name,
    "domains": domains,
    "domain_names": domain_names,
    "email_template": email_template,
})
```

**PUT changes** — Validate optional `email_template` field:

```python
# Validate optional email_template field
template_data = body.get("email_template")
validated_template: dict[str, str] | None = None

if template_data is not None:
    try:
        tmpl = EmailTemplate(**template_data)
        validated_template = {"subject": tmpl.subject, "body": tmpl.body}
    except (ValidationError, TypeError, ValueError) as exc:
        logger.warning("Email template validation failed: %s", exc)
        return _build_response(400, {"error": str(exc)})

# Add to update expression if present
if validated_template is not None:
    update_expr += ", email_template = :et"
    expr_values[":et"] = validated_template
```

#### 4. `backend/handlers/match_handler.py` — Fetch and Pass Template

In Step 7 (where event_name is already fetched from Event_Config_Table), also extract the template:

```python
# Step 7: Fetch event name and email template from Event_Config_Table
event_name: str = "Coffee Chat Matcher"
email_template: dict[str, str] | None = None
try:
    config_resp = event_config_table.get_item(Key={"event_id": event_id})
    if "Item" in config_resp:
        event_name = config_resp["Item"].get("event_name", "Coffee Chat Matcher")
        raw_template = config_resp["Item"].get("email_template")
        if (raw_template and isinstance(raw_template, dict)
                and raw_template.get("subject") and raw_template.get("body")):
            email_template = raw_template
    logger.info("Using event name: %s", event_name)
except ClientError as exc:
    logger.warning(
        "Failed to read event config, using defaults: %s",
        exc.response["Error"]["Message"],
    )

# Step 8: Send email notifications
try:
    email_results = send_match_emails(
        matches, attendees_map,
        event_name=event_name,
        email_template=email_template,
    )
```

### Frontend Changes

#### 1. `frontend/admin.js` — Template Editor

A new Template Editor section is appended to the event detail view after the Domain Editor. The pattern mirrors the Domain Editor exactly:

- `buildTemplateEditorSection()` — Creates the HTML structure with subject input, body textarea, placeholder reference, live preview panel, and action buttons (Save Template, Reset to Default).
- `loadTemplateEditor(eventId)` — Fetches GET `/event-config?event_id=X`, populates the editor fields. Falls back to `DEFAULT_EMAIL_TEMPLATE` on error.
- `renderTemplatePreview()` — Called on every input event on subject/body fields. Substitutes sample data into the template and renders the preview.
- `saveTemplate()` — Client-side validates (subject non-empty ≤200 chars, body non-empty ≤5000 chars), then calls PUT `/event-config` with the `email_template` field.
- `resetTemplateToDefault()` — Restores `DEFAULT_EMAIL_TEMPLATE` values in the editor fields.

The `DEFAULT_EMAIL_TEMPLATE` constant is duplicated in the frontend JS (same subject/body as the backend constant).

Sample data for live preview:
```javascript
var SAMPLE_PREVIEW_DATA = {
    recipient_name: "Alice Dupont",
    partner_name: "Bob Martin",
    partner_email: "bob@example.com",
    shared_domains: "Serverless, AI/ML",
    event_name: "AWS Summit Paris 2025",
};
```

The Template Editor is loaded in `selectEvent()` after `loadDomainEditor()`:
```javascript
await loadDomainEditor(evt.event_id);
await loadTemplateEditor(evt.event_id);
```

## Data Models

### Event_Config_Table — Updated Schema

| Attribute | Type | Key | Description |
|-----------|------|-----|-------------|
| event_id | S | PK | Event UUID |
| event_name | S | | Event display name (1-200 chars) |
| status | S | | Event status ("active", "matched", "archived") |
| created_at | S | | ISO 8601 creation timestamp |
| domains | L | | List of maps: `[{name: S, emoji: S}, ...]`. Optional. |
| **email_template** | **M** | | **NEW** — Map with `subject` (S) and `body` (S). Optional. |

When `email_template` is absent from the item, all consumers fall back to `DEFAULT_EMAIL_TEMPLATE`.

### DynamoDB Storage Example

```json
{
    "event_id": {"S": "abc-123"},
    "event_name": {"S": "AWS Summit Paris 2025"},
    "status": {"S": "active"},
    "email_template": {"M": {
        "subject": {"S": "Coffee Chat @{event_name} — Your match!"},
        "body": {"S": "Hello {recipient_name},\n\nYou have been matched with {partner_name} ({partner_email}).\nShared interests: {shared_domains}\n\nEnjoy your coffee chat! ☕\n"}
    }}
}
```

### New Pydantic Model (in `backend/models.py`)

```python
class EmailTemplate(BaseModel):
    """Validated email template with subject and body."""
    subject: str  # non-empty, ≤200 chars after trim
    body: str     # non-empty, ≤5000 chars after trim
```

### API Response Shapes

**GET /event-config response (updated):**
```json
{
    "event_name": "AWS Summit Paris 2025",
    "domains": [...],
    "domain_names": [...],
    "email_template": {
        "subject": "Coffee Chat Matcher @{event_name} — Votre coffee chat",
        "body": "Bonjour {recipient_name},\n\n..."
    }
}
```

**PUT /event-config request body (with optional email_template):**
```json
{
    "event_id": "abc-123",
    "event_name": "AWS Summit Paris 2025",
    "email_template": {
        "subject": "Custom subject with {event_name}",
        "body": "Custom body with {recipient_name} and {partner_name}..."
    }
}
```
