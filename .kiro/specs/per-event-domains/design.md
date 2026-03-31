# Design Document: Per-Event Domains for Coffee Chat Matcher

## Overview

Per-Event Domains replaces the hardcoded `VALID_DOMAINS` constant with a configurable domain list stored per event in the existing `Event_Config_Table`. Each event can have its own set of interest domains (with optional emoji), managed through a Domain Editor on the admin page. The signup form dynamically loads domains from the API, and backend validation checks attendee selections against the event's configured list. When no custom domains are configured, the system falls back to the current 8 default domains.

The change touches four layers:
1. **Data layer** — a new `domains` attribute (list of maps) on the existing Event_Config_Table item.
2. **API layer** — GET/PUT `/event-config` extended to read/write domains; POST `/events` optionally accepts initial domains; POST `/signup` validates against event-specific domains.
3. **Frontend** — signup.js fetches domains from API instead of using hardcoded array; admin.js gains a Domain Editor; match.js and results.js build emoji maps from API data.
4. **Tooling** — `generate_test_data.py` accepts an optional `--domains` parameter.

No new DynamoDB tables or Lambda functions are required. No CDK changes are needed.

```mermaid
flowchart LR
    subgraph Admin Page
        DE[Domain Editor]
    end

    subgraph API
        EC_PUT["PUT /event-config"]
        EC_GET["GET /event-config"]
        EV_POST["POST /events"]
        SIGNUP["POST /signup"]
    end

    subgraph Storage
        ECT[(Event_Config_Table)]
    end

    subgraph Signup Page
        SF[Signup Form]
    end

    DE -->|save domains| EC_PUT
    EC_PUT -->|write domains attr| ECT
    EV_POST -->|write initial domains| ECT
    SF -->|load domains| EC_GET
    EC_GET -->|read domains attr| ECT
    SIGNUP -->|fetch event domains for validation| ECT
```

## Architecture

### Design Decisions

1. **Store domains as a DynamoDB list-of-maps attribute** — The `Event_Config_Table` already stores per-event config (event_name, status, created_at). Adding a `domains` attribute (type `L` — list of maps `{name: S, emoji: S}`) keeps all event config in one item. No new table or GSI needed.

2. **No schema migration** — Existing events simply won't have a `domains` attribute. All read paths treat a missing `domains` attribute as "use defaults." This is backward-compatible with zero migration effort.

3. **Signup handler fetches event config at validation time** — The signup handler already receives `event_id` in the request body. It will make one additional `get_item` call to `Event_Config_Table` to retrieve the event's domain list for validation. This adds ~5ms latency, which is negligible for a signup operation.

4. **`DEFAULT_DOMAINS` constant as single source of truth** — A new constant in `backend/models.py` replaces the current `VALID_DOMAINS` list. It stores objects with `name` and `emoji` fields. The existing `VALID_DOMAINS` is derived from it for backward compatibility. Frontend default fallback uses the same list shape.

5. **Frontend emoji map built dynamically** — Instead of hardcoded `DOMAIN_EMOJI_MAP` objects in match.js and results.js, these pages fetch the event's domain config from GET `/event-config` and build the emoji map at runtime. This eliminates the need to keep frontend constants in sync with backend data.

6. **PUT /event-config validates domains server-side** — Domain list validation (2-20 items, unique names, name length ≤50 chars, emoji format) happens in the backend handler. The admin frontend also validates client-side for immediate feedback, but the backend is the authority.

7. **POST /events optionally accepts domains** — When creating a new event, the organizer can pass an initial `domains` array. If omitted, no `domains` attribute is stored, and the event uses defaults.

### Modified Endpoints

| Method | Path           | Change                                                                 |
|--------|----------------|------------------------------------------------------------------------|
| GET    | /event-config  | Response adds `domains` (list of `{name, emoji}`) and `domain_names` (flat list of strings) |
| PUT    | /event-config  | Request body accepts optional `domains` field; validates if present     |
| POST   | /events        | Request body accepts optional `domains` field; stores if present        |
| POST   | /signup        | Fetches event's domain list from Event_Config_Table for validation      |

### No New Infrastructure

All changes fit within existing resources:
- `Event_Config_Table` — new attribute on existing items (schemaless DynamoDB)
- `event_config_handler` Lambda — already has read/write access to Event_Config_Table
- `events_handler` Lambda — already has read/write access to Event_Config_Table
- `signup_handler` Lambda — needs **new** read access to Event_Config_Table (CDK change: `event_config_table.grant_read_data(signup_fn)`)

The only CDK change is granting the signup Lambda read access to Event_Config_Table and passing `EVENT_CONFIG_TABLE_NAME` as an environment variable.

## Components and Interfaces

### Backend Changes

#### 1. `backend/models.py` — New Constants and Model

```python
DEFAULT_DOMAINS: list[dict[str, str]] = [
    {"name": "Serverless", "emoji": "⚡"},
    {"name": "Conteneurs", "emoji": "📦"},
    {"name": "AI/ML", "emoji": "🤖"},
    {"name": "Sécurité", "emoji": "🔒"},
    {"name": "DevOps & CI/CD", "emoji": "🔄"},
    {"name": "Données & analytique", "emoji": "📊"},
    {"name": "Community Building", "emoji": "🤝"},
    {"name": "Développement de carrière", "emoji": "🚀"},
]

# Derived for backward compatibility
VALID_DOMAINS: list[str] = [d["name"] for d in DEFAULT_DOMAINS]
```

New Pydantic model for domain validation:

```python
class InterestDomain(BaseModel):
    """A single interest domain with name and optional emoji."""
    name: str
    emoji: str = ""

    @field_validator("name")
    @classmethod
    def name_must_be_valid(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("Domain name must not be empty")
        if len(v) > 50:
            raise ValueError("Domain name must be at most 50 characters")
        return v

    @field_validator("emoji")
    @classmethod
    def emoji_must_be_valid(cls, v: str) -> str:
        if v and len(v) > 2:
            raise ValueError("Emoji must be a single emoji character")
        return v


class DomainList(BaseModel):
    """Validated list of interest domains for an event."""
    domains: list[InterestDomain]

    @field_validator("domains")
    @classmethod
    def domains_must_be_valid(cls, v: list[InterestDomain]) -> list[InterestDomain]:
        if len(v) < 2:
            raise ValueError("At least 2 domains required")
        if len(v) > 20:
            raise ValueError("At most 20 domains allowed")
        names = [d.name for d in v]
        if len(names) != len(set(names)):
            raise ValueError("Domain names must be unique")
        return v
```

#### 2. `backend/handlers/event_config_handler.py` — Extended GET/PUT

**GET changes:**
- After fetching the item, read the `domains` attribute.
- If `domains` is present, return it as-is in the response along with a `domain_names` flat list.
- If `domains` is absent, return `DEFAULT_DOMAINS` and derive `domain_names` from it.

```python
def _handle_get(event_config_table, event):
    # ... existing event_id extraction and get_item ...
    item = response.get("Item")
    event_name = item.get("event_name", _DEFAULT_EVENT_NAME) if item else _DEFAULT_EVENT_NAME

    # Domain list: use stored or fall back to defaults
    raw_domains = item.get("domains") if item else None
    if raw_domains and isinstance(raw_domains, list):
        domains = raw_domains
    else:
        domains = DEFAULT_DOMAINS

    domain_names = [d["name"] for d in domains]

    return _build_response(200, {
        "event_name": event_name,
        "domains": domains,
        "domain_names": domain_names,
    })
```

**PUT changes:**
- If the request body contains a `domains` field, validate it using the `DomainList` model.
- Store the validated domains list in the DynamoDB item alongside event_name.
- If `domains` is not in the request body, leave the existing domains attribute unchanged (only update event_name).

```python
def _handle_put(event_config_table, raw_body):
    # ... existing event_name validation ...

    # Optional domains update
    domains_data = body.get("domains")
    update_item = {"event_id": event_id, "event_name": event_name}

    if domains_data is not None:
        try:
            validated = DomainList(domains=[InterestDomain(**d) for d in domains_data])
            update_item["domains"] = [
                {"name": d.name, "emoji": d.emoji} for d in validated.domains
            ]
        except (ValidationError, TypeError) as exc:
            return _build_response(400, {"error": str(exc)})

    event_config_table.put_item(Item=update_item)
    # ...
```

#### 3. `backend/handlers/events_handler.py` — Optional Initial Domains

The `_handle_post` function is extended to accept an optional `domains` field in the request body. If present, it is validated using the same `DomainList` model and stored in the new event's config item.

```python
def _handle_post(event_config_table, raw_body):
    # ... existing event_name validation ...

    item = {
        "event_id": event_id,
        "event_name": event_name,
        "status": "active",
        "created_at": created_at,
    }

    # Optional initial domains
    domains_data = body.get("domains")
    if domains_data is not None:
        validated = DomainList(domains=[InterestDomain(**d) for d in domains_data])
        item["domains"] = [{"name": d.name, "emoji": d.emoji} for d in validated.domains]

    event_config_table.put_item(Item=item)
    # ...
```

#### 4. `backend/handlers/signup_handler.py` — Event-Specific Validation

The signup handler is modified to:
1. Fetch the event's config from `Event_Config_Table` using the `event_id`.
2. Extract the `domain_names` list (or fall back to `VALID_DOMAINS`).
3. Pass the valid domain names to the validation function.

```python
def handler(event, context):
    # ... existing body parsing and event_id extraction ...

    # Fetch event's domain list
    event_config_table_name = os.environ["EVENT_CONFIG_TABLE_NAME"]
    event_config_table = dynamodb.Table(event_config_table_name)
    config_response = event_config_table.get_item(Key={"event_id": event_id})
    config_item = config_response.get("Item")

    if config_item and config_item.get("domains"):
        valid_domains = [d["name"] for d in config_item["domains"]]
    else:
        valid_domains = VALID_DOMAINS

    # Validate signup with event-specific domains
    signup = validate_signup(body, valid_domains=valid_domains)
    # ...
```

#### 5. `backend/validation.py` — Accept Dynamic Domain List

The `validate_signup` function is updated to accept an optional `valid_domains` parameter:

```python
def validate_signup(data: dict, valid_domains: list[str] | None = None) -> SignupRequest:
    """Validate and sanitize signup input.

    Args:
        data: Raw signup payload.
        valid_domains: Optional list of valid domain names for this event.
            If None, uses the global VALID_DOMAINS constant.

    Returns:
        A validated SignupRequest instance.
    """
    if valid_domains is not None:
        # Temporarily override the class-level domain validation
        return SignupRequest.model_validate(data, context={"valid_domains": valid_domains})
    return SignupRequest(**data)
```

The `SignupRequest.domains_must_be_valid` validator is updated to check `info.context` for a custom domain list:

```python
@field_validator("domains")
@classmethod
def domains_must_be_valid(cls, v: list[str], info) -> list[str]:
    if len(v) < 2:
        raise ValueError("At least 2 domains required")
    if len(v) > 8:
        raise ValueError("At most 8 domains allowed")
    allowed = (info.context or {}).get("valid_domains", VALID_DOMAINS)
    invalid = [d for d in v if d not in allowed]
    if invalid:
        raise ValueError(f"Invalid domain(s): {', '.join(invalid)}")
    return v
```

### Frontend Changes

#### 1. `frontend/signup.js` — Dynamic Domain Loading

Replace the hardcoded `DOMAINS` array with an API fetch:

```javascript
var DOMAINS = []; // populated from API

async function loadDomains() {
    var chipsContainer = document.getElementById("domainChips");
    chipsContainer.innerHTML = '<p class="loading-text">Loading domains…</p>';

    try {
        var url = API_BASE_URL + "/event-config?event_id=" + encodeURIComponent(eventId);
        var response = await fetch(url);
        if (!response.ok) throw new Error("HTTP " + response.status);
        var data = await response.json();
        DOMAINS = data.domains || DEFAULT_DOMAINS;
    } catch (err) {
        DOMAINS = DEFAULT_DOMAINS;
    }

    renderDomainChips();
}
```

A `DEFAULT_DOMAINS` constant remains in the frontend as a fallback:

```javascript
var DEFAULT_DOMAINS = [
    { name: "Serverless", emoji: "⚡" },
    { name: "Conteneurs", emoji: "📦" },
    // ... same 8 defaults ...
];
```

#### 2. `frontend/admin.js` — Domain Editor

A new Domain Editor section is added to the event management detail view. When an event is selected, the editor:
1. Fetches the current domain list from GET `/event-config?event_id=X`.
2. Renders an editable list with drag-to-reorder, inline name/emoji editing, and remove buttons.
3. Provides "Add Domain" and "Reset to Defaults" buttons.
4. On save, calls PUT `/event-config` with the updated `domains` array.

Client-side validation:
- 2-20 domains
- No duplicate names
- Name ≤50 chars, non-empty
- Emoji optional (single character)

#### 3. `frontend/match.js` and `frontend/results.js` — Dynamic Emoji Map

Replace the hardcoded `DOMAIN_EMOJI_MAP` with a dynamically built map from the event config:

```javascript
var DOMAIN_EMOJI_MAP = {};

async function loadDomainEmojiMap() {
    if (!eventId) return;
    try {
        var url = API_BASE_URL + "/event-config?event_id=" + encodeURIComponent(eventId);
        var resp = await fetch(url);
        if (!resp.ok) throw new Error();
        var data = await resp.json();
        var domains = data.domains || [];
        domains.forEach(function(d) {
            if (d.emoji) DOMAIN_EMOJI_MAP[d.name] = d.emoji;
        });
    } catch (err) {
        // Fall back to defaults
        DOMAIN_EMOJI_MAP = { /* ... default map ... */ };
    }
}
```

The `loadDomainEmojiMap()` call is made before rendering any avatars or match results.

#### 5. UI/UX Improvements (Post-Implementation)

The following improvements were applied across the frontend after the core per-event-domains feature was implemented:

**Visual Theme Overhaul (`frontend/styles.css`):**
- Replaced the original light coffee theme with a warm, professional design inspired by premium coffee brands
- Warm cream/white background (`#faf7f2`), earthy brown text (`#3e2723`), orange/caramel accents (`#bf6c2a`)
- Orange gradient event banner, uppercase nav links, warm selected chip styling
- Consistent border and shadow treatment across cards, inputs, and dropdowns

**Signup Page (`frontend/signup.html`, `frontend/signup.js`):**
- All user-facing text translated to French (labels, placeholders, error messages, button text)
- HTML `lang` attribute set to `fr`
- Removed duplicate "☕ Coffee Chat Matcher" heading — nav bar is the single title, page shows only the subtitle
- Event banner starts with "Chargement…" placeholder to prevent flash of default text
- When no `event_id` is in the URL, shows a friendly info message (not an error) telling users to contact their event organizer for a signup link; event banner is hidden
- Speaker card in confirmation message links to LinkedIn profile with inline LinkedIn icon

**Navigation (`frontend/nav.js`):**
- Event picker dropdown widened from 220px to 320px, event name truncation increased to 280px
- Removed the guard that skipped the click handler when already on a page with an event_id — Match/Results nav links now always show the event picker

**Auth Gate (`frontend/auth.js`):**
- Replaced browser `prompt()` with an inline password form overlay
- Password input is masked by default with a 👁/🙈 toggle button to show/hide
- All text in French ("Accès Admin", "Mot de passe", "Accéder")
- Pages using auth (`admin.html`, `match.html`, `results.html`) have `body.auth-pending` class with `visibility: hidden` in a `<style>` tag in `<head>` to prevent content flash before auth completes

**Typo Fix:**
- Corrected "Securité" → "Sécurité" across all source files (backend models, avatar module, frontend JS, test data generator, test files)

#### 4. `scripts/generate_test_data.py` — Optional Domains Parameter

```python
def generate_attendees(
    count: int = 200,
    domains: list[str] | None = None,
) -> list[dict[str, Any]]:
    """Generate test attendee records.

    Args:
        count: Number of attendees to generate.
        domains: Optional custom domain list. Defaults to VALID_DOMAINS.
    """
    domain_list = domains or VALID_DOMAINS
    max_domains = min(8, len(domain_list))
    # ... rest of generation using domain_list and max_domains ...
```

CLI accepts `--domains` as a comma-separated list:
```
python scripts/generate_test_data.py --domains "AI,Security,Cloud" output.json
```

### CDK Change

One addition to `cdk/infrastructure/coffee_chat_stack.py`:

```python
# Grant signup handler read access to event config (for domain validation)
event_config_table.grant_read_data(signup_fn)

# Add EVENT_CONFIG_TABLE_NAME to signup handler environment
signup_fn = self._create_lambda(
    "SignupHandler",
    handler="backend.handlers.signup_handler.handler",
    environment={
        **lambda_env,
        "EVENT_CONFIG_TABLE_NAME": event_config_table.table_name,
    },
)
```

## Data Models

### Event_Config_Table — Updated Schema

| Attribute   | Type | Key | Description                                                    |
|-------------|------|-----|----------------------------------------------------------------|
| event_id    | S    | PK  | Event UUID                                                     |
| event_name  | S    |     | Event display name (1-200 chars)                               |
| status      | S    |     | Event status ("active", "matched", "archived")                 |
| created_at  | S    |     | ISO 8601 creation timestamp                                    |
| **domains** | **L**|     | **NEW** — List of maps: `[{name: S, emoji: S}, ...]`. Optional. |

Each element in the `domains` list is a DynamoDB map (type `M`) with:
- `name` (S): Domain name, 1-50 chars, unique within the list
- `emoji` (S): Optional emoji character, 0-2 Unicode code points

When `domains` is absent from the item, all consumers fall back to `DEFAULT_DOMAINS`.

### DynamoDB Storage Example

```json
{
    "event_id": {"S": "abc-123"},
    "event_name": {"S": "AWS Summit Paris 2025"},
    "status": {"S": "active"},
    "created_at": {"S": "2025-01-15T10:00:00+00:00"},
    "domains": {"L": [
        {"M": {"name": {"S": "Serverless"}, "emoji": {"S": "⚡"}}},
        {"M": {"name": {"S": "AI/ML"}, "emoji": {"S": "🤖"}}},
        {"M": {"name": {"S": "Custom Topic"}, "emoji": {"S": ""}}}
    ]}
}
```

### New Pydantic Models (in `backend/models.py`)

```python
class InterestDomain(BaseModel):
    """A single interest domain with name and optional emoji."""
    name: str
    emoji: str = ""

class DomainList(BaseModel):
    """Validated list of interest domains for an event."""
    domains: list[InterestDomain]
```

### API Response Shapes

**GET /event-config response (updated):**
```json
{
    "event_name": "AWS Summit Paris 2025",
    "domains": [
        {"name": "Serverless", "emoji": "⚡"},
        {"name": "AI/ML", "emoji": "🤖"}
    ],
    "domain_names": ["Serverless", "AI/ML"]
}
```

**PUT /event-config request body (updated):**
```json
{
    "event_id": "abc-123",
    "event_name": "AWS Summit Paris 2025",
    "domains": [
        {"name": "Serverless", "emoji": "⚡"},
        {"name": "AI/ML", "emoji": "🤖"}
    ]
}
```

**POST /events request body (updated):**
```json
{
    "event_name": "New Event",
    "domains": [
        {"name": "Topic A", "emoji": "🎯"},
        {"name": "Topic B", "emoji": ""}
    ]
}
```


## Correctness Properties

*A property is a characteristic or behavior that should hold true across all valid executions of a system — essentially, a formal statement about what the system should do. Properties serve as the bridge between human-readable specifications and machine-verifiable correctness guarantees.*

### Property 1: Domain configuration round-trip

*For any* valid domain list (2-20 domains, each with a non-empty name ≤50 chars and optional emoji, no duplicate names), storing it via PUT /event-config and then retrieving it via GET /event-config with the same event_id should return a `domains` array with the same domain objects in the same order.

**Validates: Requirements 1.1, 3.1, 3.3**

### Property 2: Default domain fallback

*For any* event that has no custom `domains` attribute stored in Event_Config_Table, the GET /event-config endpoint should return the `DEFAULT_DOMAINS` list (the 8 hardcoded defaults with their emojis) in the `domains` field.

**Validates: Requirements 1.2, 3.2**

### Property 3: Domain list validation accepts valid and rejects invalid lists

*For any* list of domain objects, the `DomainList` validator should accept it if and only if: the list has between 2 and 20 items, every domain name is non-empty and at most 50 characters after trimming, every emoji is either empty or at most 2 Unicode code points, and no two domain names are identical. Invalid lists should produce a descriptive error.

**Validates: Requirements 1.3, 1.4, 1.5, 1.6, 3.4, 3.5**

### Property 4: domain_names field is derived from domains

*For any* GET /event-config response, the `domain_names` array should contain exactly the `name` field of each object in the `domains` array, in the same order.

**Validates: Requirements 3.6**

### Property 5: Signup validates against event-specific domains

*For any* event with a configured domain list and any signup request, the signup should be accepted if and only if every submitted domain name exists in the event's configured domain list (or the default list when no custom domains are configured). Submitting a domain not in the event's list should produce an HTTP 400 response listing the invalid domain(s).

**Validates: Requirements 5.2, 5.3, 5.4**

### Property 6: Test data generator respects provided domain list

*For any* non-empty domain list with at least 2 items, the test data generator should produce attendees where each attendee has between 2 and min(8, len(domains)) domains, and every assigned domain is a member of the provided list. When no domain list is provided, the generator should use `VALID_DOMAINS`.

**Validates: Requirements 7.1, 7.2, 7.3**

## Error Handling

### Backend Error Scenarios

| Scenario                                          | HTTP Status | Response Body                                                              |
|---------------------------------------------------|-------------|----------------------------------------------------------------------------|
| PUT /event-config with < 2 domains                | 400         | `{"error": "At least 2 domains required"}`                                |
| PUT /event-config with > 20 domains               | 400         | `{"error": "At most 20 domains allowed"}`                                 |
| PUT /event-config with empty domain name          | 400         | `{"error": "Domain name must not be empty"}`                              |
| PUT /event-config with domain name > 50 chars     | 400         | `{"error": "Domain name must be at most 50 characters"}`                  |
| PUT /event-config with duplicate domain names     | 400         | `{"error": "Domain names must be unique"}`                                |
| PUT /event-config with invalid emoji              | 400         | `{"error": "Emoji must be a single emoji character"}`                     |
| PUT /event-config with malformed domains field    | 400         | `{"error": "Invalid domain list format"}`                                 |
| POST /signup with domain not in event's list      | 400         | `{"error": "Invalid domain(s): X, Y"}`                                    |
| GET /event-config for event with no domains attr  | 200         | Returns `DEFAULT_DOMAINS` in `domains` field (not an error)               |
| DynamoDB read failure in signup handler            | 500         | `{"error": "Internal server error"}`                                      |

### Error Handling Strategy

- **Fail fast on invalid domains in PUT** — The `DomainList` Pydantic validator runs before any DynamoDB write. If validation fails, the handler returns 400 immediately without touching the database.
- **Graceful fallback on missing domains** — All read paths (GET /event-config, signup validation, frontend) treat a missing `domains` attribute as "use defaults." This ensures backward compatibility with events created before this feature.
- **Signup handler DynamoDB failure** — If the `get_item` call to Event_Config_Table fails, the signup handler returns 500. It does not fall back to defaults on a read error, because that could allow invalid domains through.
- **PUT without domains field** — When the PUT body contains `event_name` but no `domains` field, only the event name is updated. The existing `domains` attribute is preserved via a conditional update expression (not a full item replacement).
- **Frontend fallback** — If the GET /event-config call fails on the signup page, the frontend renders the default domain list. This ensures the signup form is always usable even if the config endpoint is temporarily unavailable.

## Testing Strategy

### Testing Framework

- **Backend**: pytest with `hypothesis` for property-based testing, `moto` for AWS mocking
- **Frontend**: Manual testing (static HTML/JS — no framework-level test tooling)
- **Test data generator**: pytest unit tests + hypothesis property tests

### Unit Tests

Place tests in `/tests` directory. Each modified module should have:
- 1 expected-use test
- 1 edge-case test
- 1 failure-case test

Key unit test targets:
- `backend/models.py` (`InterestDomain`, `DomainList`): Test valid domain list, test boundary cases (exactly 2, exactly 20), test invalid inputs (empty name, long name, duplicates, too many)
- `backend/handlers/event_config_handler.py`: Test GET returns domains when stored, test GET returns defaults when no domains, test PUT with domains stores correctly, test PUT without domains preserves existing, test PUT with invalid domains returns 400
- `backend/handlers/events_handler.py`: Test POST with initial domains stores them, test POST without domains creates event without domains attribute
- `backend/handlers/signup_handler.py`: Test signup with valid event-specific domains succeeds, test signup with invalid domain for event returns 400, test signup falls back to defaults when event has no custom domains
- `backend/validation.py`: Test `validate_signup` with custom `valid_domains` parameter
- `scripts/generate_test_data.py`: Test with custom domains parameter, test default behavior, test domain count bounds

### Property-Based Tests

Use `hypothesis` (Python) with a minimum of 100 examples per property test. Each test must reference its design property with a comment tag.

| Property | Test Description | Tag |
|----------|-----------------|-----|
| 1 | Generate random valid domain lists, PUT then GET via mocked handler, verify round-trip | `Feature: per-event-domains, Property 1: Domain configuration round-trip` |
| 2 | Create events without domains attribute in mocked DynamoDB, call GET handler, verify defaults returned | `Feature: per-event-domains, Property 2: Default domain fallback` |
| 3 | Generate random domain lists (valid and invalid), run through DomainList validator, verify accept/reject matches criteria | `Feature: per-event-domains, Property 3: Domain list validation accepts valid and rejects invalid lists` |
| 4 | Generate random valid domain lists, call GET handler, verify domain_names equals [d.name for d in domains] | `Feature: per-event-domains, Property 4: domain_names field is derived from domains` |
| 5 | Generate events with custom domains and signup requests with random domain selections, call signup handler, verify accept/reject based on membership | `Feature: per-event-domains, Property 5: Signup validates against event-specific domains` |
| 6 | Generate random domain lists of various sizes, call generate_attendees, verify all attendees have correct domain count and membership | `Feature: per-event-domains, Property 6: Test data generator respects provided domain list` |

### Test Configuration

```python
# conftest.py (extend existing)
from hypothesis import settings

settings.register_profile("ci", max_examples=500)
settings.register_profile("default", max_examples=100)
settings.load_profile("default")
```

### Mocking Strategy

- **DynamoDB**: Use `moto` to mock Event_Config_Table and Signup_Table
- **Lambda context**: Simple mock object for the context parameter
- **Environment variables**: Set `EVENT_CONFIG_TABLE_NAME` and `SIGNUP_TABLE_NAME` via `os.environ` or `monkeypatch`

### Property-Based Testing Library

- Library: `hypothesis` (already in use by the existing test suite)
- Each property test runs a minimum of 100 iterations
- Each test is tagged with a comment: `# Feature: per-event-domains, Property {N}: {title}`
- Each correctness property is implemented by a single property-based test
