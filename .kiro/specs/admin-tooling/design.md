# Design Document: Admin Tooling for Coffee Chat Matcher

## Overview

Admin Tooling extends the existing Coffee Chat Matcher with five capabilities that turn it from a single-use prototype into a reusable event tool:

1. A standalone Python script generates 200 realistic test attendees as a JSON file.
2. The admin page imports that file via bulk parallel POST /signup requests with a progress indicator.
3. Match results can be exported as CSV from the admin or results page, backed by a new GET /export-matches endpoint.
4. A reset flow archives current matches to a Match_History_Table, clears Signup_Table and Match_Table, and exposes GET /history for viewing past events.
5. A configurable event name replaces the hardcoded "AWS Summit Paris" branding everywhere — signup banner, emails, match history — stored in an Event_Config_Table and managed via GET/PUT /event-config endpoints.

All new backend resources (2 DynamoDB tables, 5 Lambda functions, 5 API routes) are added to the existing CDK stack so deployment remains a single `cdk deploy` command.

```mermaid
flowchart LR
    subgraph Frontend
        AP[Admin Page]
        RP[Results Page]
        SF[Signup Form]
    end

    subgraph New API Endpoints
        EX["GET /export-matches"]
        RS["POST /reset"]
        HI["GET /history"]
        GC["GET /event-config"]
        PC["PUT /event-config"]
    end

    subgraph Existing API
        PS["POST /signup"]
        GS["GET /signups"]
        PM["POST /match"]
        GR["GET /results"]
    end

    subgraph Storage
        ST[(Signup_Table)]
        MT[(Match_Table)]
        MH[(Match_History_Table)]
        EC[(Event_Config_Table)]
    end

    AP -->|Bulk Import| PS
    AP -->|Export CSV| EX
    AP -->|Reset| RS
    AP -->|History| HI
    AP -->|Config| GC
    AP -->|Config| PC
    RP -->|Export CSV| EX
    SF -->|Event Name| GC

    EX --> ST
    EX --> MT
    RS --> MT
    RS --> MH
    RS --> ST
    HI --> MH
    GC --> EC
    PC --> EC
```

## Architecture

### New API Endpoints

| Method | Path              | Lambda Handler            | Description                                      |
|--------|-------------------|---------------------------|--------------------------------------------------|
| GET    | /export-matches   | export_matches_handler    | Return match results with full attendee details   |
| POST   | /reset            | reset_handler             | Archive matches to history, clear signup + match  |
| GET    | /history          | history_handler           | List past events from Match_History_Table         |
| GET    | /event-config     | event_config_handler      | Return current event name                         |
| PUT    | /event-config     | event_config_handler      | Update event name                                 |

The GET and PUT /event-config routes share a single Lambda with method-based dispatch, following the pattern of keeping related config operations together while keeping distinct domain operations in separate functions.

### Design Decisions

1. **Single Lambda for event-config GET/PUT** — both operations touch the same table and share validation logic; splitting them would duplicate code for no isolation benefit.
2. **Client-side CSV generation for export** — the export handler returns JSON with full attendee details; the browser generates the CSV file. This avoids Lambda needing to produce file downloads and keeps the API consistent (JSON in, JSON out). The frontend fetches from GET /export-matches and builds the CSV locally.
3. **Batch delete via scan-and-delete for reset** — DynamoDB has no "truncate table" operation. The reset handler scans each table and deletes items in batches of 25 using `batch_writer()`. For the expected scale (≤200 attendees, ≤100 matches), this completes well within the 30s Lambda timeout.
4. **Match_History_Table uses composite key (event_name + timestamp)** — this allows querying all history for a specific event and sorting by time, while also supporting a full scan for the history list view.
5. **Event_Config_Table with a single "current" item** — uses a fixed partition key `config_key = "current_event"` to store the active event name. Simple and sufficient for a single-tenant tool.
6. **Test data generator as a standalone script** — not a Lambda function. It runs locally and produces a JSON file that the organizer uploads through the admin page. No cloud resources needed.
7. **Parallel import with concurrency cap** — the frontend uses `Promise.allSettled` with batched concurrency (e.g., 10 at a time) to avoid overwhelming API Gateway throttling limits while still being fast.

## Components and Interfaces

### Test Data Generator

`scripts/generate_test_data.py` — standalone CLI script.

```python
"""Generate a JSON file with 200 realistic test attendees."""

def generate_attendees(count: int = 200) -> list[dict]:
    """Generate test attendee records.

    Args:
        count: Number of attendees to generate.

    Returns:
        list[dict]: Each dict has "name" (str), "email" (str),
            "domains" (list[str]) with 2-8 items.
    """

def main() -> None:
    """Entry point: parse args, generate, write JSON file."""
```

Output format:
```json
[
  {
    "name": "Marie Dupont",
    "email": "marie.dupont.001@test-coffeechat.example",
    "domains": ["Serverless", "AI/ML", "Security"]
  }
]
```

Uses `random` module with predefined first/last name lists. Email uniqueness is guaranteed by appending a zero-padded index to the local part.

### New Backend Handlers

#### 1. `export_matches_handler` Lambda

Returns match data with full attendee details (names, emails) for CSV export.

```python
# GET /export-matches
# Response: 200
{
    "event_name": str,
    "matches": [
        {
            "match_id": str,
            "attendee_1_name": str,
            "attendee_1_email": str,
            "attendee_2_name": str,
            "attendee_2_email": str,
            "shared_domains": list[str]
        }
    ]
}
```

Reads from Match_Table and Signup_Table. Fetches event name from Event_Config_Table for the filename.

#### 2. `reset_handler` Lambda

Archives current matches, then clears both tables.

```python
# POST /reset
# Request body: (none required)
# Response: 200
{
    "message": "Reset complete",
    "archived_matches": int,
    "deleted_signups": int,
    "deleted_matches": int
}
# Error: 500
{
    "error": "Reset failed: {details}"
}
```

Steps:
1. Read current event name from Event_Config_Table (default: "Coffee Chat Matcher").
2. Scan Match_Table and Signup_Table to build full match records with attendee details.
3. Write archived records to Match_History_Table with event_name + ISO timestamp.
4. Scan and batch-delete all items from Signup_Table.
5. Scan and batch-delete all items from Match_Table.

If archiving succeeds but deletion fails, the handler returns an error and leaves data intact (the archive is idempotent — re-running will just add another archive entry).

#### 3. `history_handler` Lambda

Returns a summary of past events, or full match records for a specific archived event.

```python
# GET /history (no query params — list mode)
# Response: 200
{
    "events": [
        {
            "event_name": str,
            "timestamp": str,  # ISO 8601
            "match_count": int
        }
    ]
}

# GET /history?event_name=X&timestamp=Y (detail mode)
# Response: 200
{
    "event_name": str,
    "timestamp": str,
    "matches": [
        {
            "match_id": str,
            "attendee_1_name": str,
            "attendee_1_email": str,
            "attendee_2_name": str,
            "attendee_2_email": str,
            "shared_domains": list[str]
        }
    ]
}
```

In list mode, scans Match_History_Table and groups by (event_name, timestamp) to produce the summary. In detail mode, queries by event_name (PK) with sort key beginning with the timestamp prefix to return all match records for that specific archived event.

#### 4. `event_config_handler` Lambda

Handles both GET and PUT for event configuration.

```python
# GET /event-config
# Response: 200
{
    "event_name": str  # "Coffee Chat Matcher" if not configured
}

# PUT /event-config
# Request body:
{
    "event_name": str  # 1-200 chars, non-empty
}
# Response: 200
{
    "message": "Event name updated",
    "event_name": str
}
# Error: 400
{
    "error": "Event name must be a non-empty string of at most 200 characters"
}
```

Uses a fixed key `config_key = "current_event"` in Event_Config_Table.

### Modified Existing Components

#### `email_service.py` — Event Name Integration

The `send_match_emails` function gains an `event_name` parameter. The email body replaces the hardcoded "AWS Summit Paris" with the configured event name. The match_handler reads the event name from Event_Config_Table before calling `send_match_emails`.

```python
def send_match_emails(
    matches: list[MatchPair],
    attendees_map: dict[str, Attendee],
    event_name: str = "Coffee Chat Matcher",
) -> list[dict]:
    """Send notification emails using the configured event name."""
```

#### `frontend/signup.js` — Dynamic Event Banner

On load, fetches GET /event-config and updates the banner text. Falls back to "Coffee Chat Matcher" if the endpoint returns no configured name.

#### `frontend/admin.js` — New UI Sections

Adds:
- Import JSON button + file input + progress indicator
- Export CSV button (visible when matches exist)
- Reset button with confirmation dialog
- Match History section showing past events
- Event Name editable field with save button

#### `frontend/admin.html` — New DOM Elements

New sections added to the existing admin page structure:
- Event config section (editable name field)
- Import section (file input + progress bar)
- Export button (alongside match results)
- Reset section (button + confirmation)
- History section (table of past events)

#### `frontend/results.js` — Export Button

Adds an Export CSV button that fetches GET /export-matches and triggers a browser download.

#### `frontend/match.js` — Match State Detection

On load, before showing the signup grid, fetches GET /results?event_id=X to check if matches already exist. If matches are found, skips the signup grid and renders the existing match pairs directly with a disabled "Matched ✓" button. If no matches exist, falls through to the normal signup loading flow.

#### `frontend/nav.js` — Navigation Event Picker

A shared script included on admin, match, and results pages. Intercepts clicks on the Match and Results nav links (when no event_id is active) and shows a dropdown listing all events fetched from GET /events. Each item displays the event name, a status icon (● active, ✓ matched), and the creation date. Selecting an event navigates to the target page with `?event_id=X`. The dropdown closes on outside click. If the user is already on a page with an active event_id, the nav link works normally without the picker.

### Shared Patterns

All new Lambda handlers follow the existing patterns:
- `aws_lambda_powertools.Logger` for structured logging
- `_build_response(status_code, body)` helper with CORS headers
- `try/except ClientError` around every DynamoDB operation
- Top-level `try/except Exception` with traceback logging
- Type hints on all function signatures
- Email addresses masked in logs via `_mask_email()`

## Data Models

### New Pydantic Models

```python
class EventConfig(BaseModel):
    """Event configuration record."""
    config_key: str       # Fixed: "current_event"
    event_name: str       # 1-200 chars

    @field_validator("event_name")
    @classmethod
    def event_name_must_be_valid(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("Event name must not be empty")
        if len(v) > 200:
            raise ValueError("Event name must be at most 200 characters")
        return v


class MatchHistoryRecord(BaseModel):
    """Archived match record for history."""
    event_name: str
    timestamp: str            # ISO 8601
    match_id: str
    attendee_1_name: str
    attendee_1_email: str
    attendee_2_name: str
    attendee_2_email: str
    shared_domains: list[str]


class ExportMatchRecord(BaseModel):
    """Match record with full attendee details for CSV export."""
    match_id: str
    attendee_1_name: str
    attendee_1_email: str
    attendee_2_name: str
    attendee_2_email: str
    shared_domains: list[str]
```

### New DynamoDB Table Schemas

#### Match_History_Table

| Attribute          | Type | Key | Description                                    |
|--------------------|------|-----|------------------------------------------------|
| event_name         | S    | PK  | Event name at time of archival                 |
| timestamp          | S    | SK  | ISO 8601 timestamp of the archive operation    |
| match_id           | S    |     | Original match pair UUID                       |
| attendee_1_name    | S    |     | First attendee's name                          |
| attendee_1_email   | S    |     | First attendee's email                         |
| attendee_2_name    | S    |     | Second attendee's name                         |
| attendee_2_email   | S    |     | Second attendee's email                        |
| shared_domains     | L    |     | List of shared interest domains                |

Note: Multiple match records from the same archive operation share the same event_name + timestamp. The sort key is `timestamp#match_id` to ensure uniqueness within a partition.

#### Event_Config_Table

| Attribute   | Type | Key | Description                              |
|-------------|------|-----|------------------------------------------|
| config_key  | S    | PK  | Fixed value: "current_event"             |
| event_name  | S    |     | Current event name (1-200 chars)         |

### CDK Stack Additions

```python
# New tables
match_history_table = dynamodb.Table(
    "MatchHistoryTable",
    partition_key=Attribute(name="event_name", type=STRING),
    sort_key=Attribute(name="timestamp", type=STRING),
    billing_mode=PAY_PER_REQUEST,
    removal_policy=RemovalPolicy.DESTROY,
    point_in_time_recovery=True,
)

event_config_table = dynamodb.Table(
    "EventConfigTable",
    partition_key=Attribute(name="config_key", type=STRING),
    billing_mode=PAY_PER_REQUEST,
    removal_policy=RemovalPolicy.DESTROY,
    point_in_time_recovery=True,
)

# New Lambda functions (all with timeout=30s, memory_size=256)
export_matches_fn = Function("ExportMatchesHandler", ...)
reset_fn = Function("ResetHandler", ...)
history_fn = Function("HistoryHandler", ...)
event_config_fn = Function("EventConfigHandler", ...)

# IAM permissions
signup_table.grant_read_data(export_matches_fn)
match_table.grant_read_data(export_matches_fn)
event_config_table.grant_read_data(export_matches_fn)

match_table.grant_read_data(reset_fn)
match_table.grant_read_write_data(reset_fn)  # needs delete
signup_table.grant_read_write_data(reset_fn)  # needs delete
match_history_table.grant_read_write_data(reset_fn)
event_config_table.grant_read_data(reset_fn)

match_history_table.grant_read_data(history_fn)

event_config_table.grant_read_write_data(event_config_fn)

# New API routes on existing API Gateway
api.root.add_resource("export-matches").add_method("GET", LambdaIntegration(export_matches_fn))
reset_resource = api.root.add_resource("reset")
reset_resource.add_method("POST", LambdaIntegration(reset_fn))
history_resource = api.root.add_resource("history")
history_resource.add_method("GET", LambdaIntegration(history_fn))
event_config_resource = api.root.add_resource("event-config")
event_config_resource.add_method("GET", LambdaIntegration(event_config_fn))
event_config_resource.add_method("PUT", LambdaIntegration(event_config_fn))
```


## Correctness Properties

*A property is a characteristic or behavior that should hold true across all valid executions of a system — essentially, a formal statement about what the system should do. Properties serve as the bridge between human-readable specifications and machine-verifiable correctness guarantees.*

### Property 1: Test data generation structural validity

*For any* invocation of the test data generator with a requested count N, the output should contain exactly N attendee objects, each with a unique email address, a non-empty name string, an email string, and a domains list of 2–8 items where every item is a member of the predefined VALID_DOMAINS list. The output should be valid JSON that round-trips through `json.loads(json.dumps(...))`.

**Validates: Requirements 1.1, 1.2, 1.4, 1.5, 1.7**

### Property 2: Bulk import request count matches input

*For any* valid JSON array of attendee objects, the import logic should produce exactly one POST /signup request per element in the array. The total number of requests initiated should equal the length of the input array.

**Validates: Requirements 2.2**

### Property 3: Bulk import resilience to individual failures

*For any* set of import requests where a subset fails (due to duplicates, validation errors, or server errors), the import logic should still process all remaining requests to completion. The total count of successes plus failures should equal the total input count, and the failure summary should contain exactly the failed entries.

**Validates: Requirements 2.6**

### Property 4: CSV export structure and filename

*For any* non-empty list of match export records and any valid event name, the generated CSV should contain a header row with columns `match_id,attendee_1_name,attendee_1_email,attendee_2_name,attendee_2_email,shared_domains`, followed by exactly one data row per match record. The generated filename should contain the event name (with spaces replaced by underscores) and a date string.

**Validates: Requirements 3.2, 3.3**

### Property 5: Export endpoint returns complete match data

*For any* set of match pairs in the Match_Table with corresponding attendee records in the Signup_Table, the GET /export-matches endpoint should return one record per match containing the correct match_id, both attendees' names and email addresses, and the shared domains list. No fields should be missing or empty when the source data exists.

**Validates: Requirements 3.6**

### Property 6: Reset archives all matches with complete data

*For any* non-empty set of matches in the Match_Table with corresponding attendees in the Signup_Table, after a successful POST /reset, the Match_History_Table should contain one archived record per original match. Each archived record should include the event_name, a valid ISO 8601 timestamp, and the full match pair data (match_id, both attendee names, both attendee emails, shared domains).

**Validates: Requirements 4.3, 4.4**

### Property 7: Reset clears both tables

*For any* pre-existing set of signups and matches, after a successful POST /reset, scanning the Signup_Table should return zero items and scanning the Match_Table should return zero items.

**Validates: Requirements 4.5, 4.6**

### Property 8: History endpoint returns correct event summaries

*For any* set of archived events in the Match_History_Table, the GET /history endpoint should return one entry per unique (event_name, timestamp) combination. Each entry should include the event_name, timestamp, and a match_count equal to the number of archived match records for that event+timestamp.

**Validates: Requirements 4.10**

### Property 9: Event config round-trip

*For any* valid event name (non-empty string of 1–200 characters), storing it via PUT /event-config and then retrieving it via GET /event-config should return the same event name.

**Validates: Requirements 5.2**

### Property 10: Event name validation

*For any* string, the event name validator should accept it if and only if, after trimming whitespace, it is non-empty and at most 200 characters. Empty strings, whitespace-only strings, and strings exceeding 200 characters after trimming should be rejected.

**Validates: Requirements 5.9**

### Property 11: Email body contains configured event name

*For any* valid event name and any match pair with attendee details, the generated email body should contain the configured event name string. The email should not contain the hardcoded "AWS Summit Paris" text when a different event name is configured.

**Validates: Requirements 5.6**

## Error Handling

### New Backend Error Handling

| Scenario                              | HTTP Status | Response Body                                                        |
|---------------------------------------|-------------|----------------------------------------------------------------------|
| Export with no matches                 | 200         | `{"event_name": "...", "matches": []}`                               |
| Reset archive failure (DynamoDB)       | 500         | `{"error": "Reset failed: unable to archive matches"}`               |
| Reset delete failure (DynamoDB)        | 500         | `{"error": "Reset failed: unable to clear tables"}`                  |
| Event name empty or too long           | 400         | `{"error": "Event name must be a non-empty string of at most 200 characters"}` |
| Event config not found (GET)           | 200         | `{"event_name": "Coffee Chat Matcher"}`  (returns default)           |
| Invalid JSON body on PUT /event-config | 400         | `{"error": "Invalid request body"}`                                  |
| DynamoDB read/write failure            | 500         | `{"error": "Internal server error"}`                                 |
| Malformed request body                 | 400         | `{"error": "Invalid request body"}`                                  |

### Error Handling Strategy

- **Reset is atomic at the archive level**: if archiving fails, no deletion occurs and the handler returns 500. If archiving succeeds but deletion fails, the handler returns 500 but the archive is preserved (idempotent — re-running is safe).
- **Export with missing attendees**: if an attendee record is missing from Signup_Table (e.g., data inconsistency), the export handler uses "Unknown" for name and empty string for email, and logs a warning. It does not fail the entire export.
- **Event config default**: GET /event-config returns "Coffee Chat Matcher" when no config item exists, rather than returning an error. This ensures the signup page always has a banner value.
- **Bulk import errors**: handled entirely on the frontend. Each individual POST /signup response is checked; failures are collected and summarized. The backend signup handler is unchanged.

### Frontend Error Handling

- Import: invalid JSON file shows "Invalid file format. Please select a valid JSON file." before any requests are sent.
- Import: per-request failures are collected and shown as a summary (e.g., "3 of 200 failed: 2 duplicates, 1 validation error").
- Export: if GET /export-matches fails, show "Unable to export matches. Please try again."
- Reset: confirmation dialog with "This will permanently clear all current signups and matches. Continue?" before calling POST /reset.
- Reset failure: show the error message from the API response.
- Event config: validation error shown inline if name is empty or >200 chars. Save failure shows "Unable to update event name."

## Testing Strategy

### Testing Framework

- **Backend**: pytest with `hypothesis` for property-based testing, `moto` for AWS mocking
- **Frontend**: Manual testing (static HTML/JS — no framework-level test tooling)
- **Infrastructure**: CDK assertion tests using `aws_cdk.assertions`
- **Test data generator**: pytest unit tests + hypothesis property tests

### Unit Tests

Place tests in `/tests` directory. Each new module should have:
- 1 expected-use test
- 1 edge-case test
- 1 failure-case test

Key unit test targets:
- `scripts/generate_test_data.py`: Test output file creation, default path, specific attendee structure
- `export_matches_handler`: Test with matches present, test with no matches, test with missing attendee records
- `reset_handler`: Test successful reset flow, test archive failure leaves data intact, test with empty tables
- `history_handler`: Test with multiple events, test with no history, test grouping logic
- `event_config_handler`: Test GET with no config (default), test PUT valid name, test PUT invalid name (empty, too long)
- `email_service.py` (modified): Test email body contains custom event name, test default event name fallback
- CDK stack: Assert new table count (4 total), new Lambda count (8 total), new API routes, removal policies, PITR enabled

### Property-Based Tests

Use `hypothesis` (Python) with a minimum of 100 examples per property test. Each test must reference its design property with a comment tag.

| Property | Test Description | Tag |
|----------|-----------------|-----|
| 1 | Generate test data with random count, verify structure, uniqueness, domain validity | `Feature: admin-tooling, Property 1: Test data generation structural validity` |
| 2 | Generate random attendee arrays, verify request count equals array length | `Feature: admin-tooling, Property 2: Bulk import request count matches input` |
| 3 | Generate import batches with random failure indices, verify all processed and summary correct | `Feature: admin-tooling, Property 3: Bulk import resilience to individual failures` |
| 4 | Generate random match records and event names, verify CSV structure and filename | `Feature: admin-tooling, Property 4: CSV export structure and filename` |
| 5 | Generate matches + attendees in mocked DynamoDB, call export handler, verify completeness | `Feature: admin-tooling, Property 5: Export endpoint returns complete match data` |
| 6 | Generate matches + attendees in mocked DynamoDB, call reset handler, verify history records | `Feature: admin-tooling, Property 6: Reset archives all matches with complete data` |
| 7 | Generate signups + matches in mocked DynamoDB, call reset handler, verify tables empty | `Feature: admin-tooling, Property 7: Reset clears both tables` |
| 8 | Generate archived events in mocked DynamoDB, call history handler, verify summaries | `Feature: admin-tooling, Property 8: History endpoint returns correct event summaries` |
| 9 | Generate random valid event names, PUT then GET, verify round-trip | `Feature: admin-tooling, Property 9: Event config round-trip` |
| 10 | Generate random strings (including empty, whitespace, long), verify accept/reject | `Feature: admin-tooling, Property 10: Event name validation` |
| 11 | Generate random event names + match pairs, verify email body contains event name | `Feature: admin-tooling, Property 11: Email body contains configured event name` |

### Test Configuration

```python
# conftest.py (extend existing)
from hypothesis import settings

settings.register_profile("ci", max_examples=500)
settings.register_profile("default", max_examples=100)
settings.load_profile("default")
```

### Mocking Strategy

- **DynamoDB**: Use `moto` to mock all 4 tables (Signup_Table, Match_Table, Match_History_Table, Event_Config_Table)
- **SES**: Use `moto` or inject a mock client for email tests
- **Lambda context**: Simple mock object for the context parameter
- **File I/O**: Use `tmp_path` pytest fixture for test data generator file output tests

### Property-Based Testing Library

- Library: `hypothesis` (already in use by the existing test suite)
- Each property test runs a minimum of 100 iterations
- Each test is tagged with a comment: `# Feature: admin-tooling, Property {N}: {title}`
- Each correctness property is implemented by a single property-based test

## Multi-Tenancy Design (Requirement 7)

### Overview

The system supports multiple concurrent events from a single deployment. Each event is identified by a unique `event_id` (UUID). All data is partitioned by `event_id` in DynamoDB, and all API calls are scoped to a specific event.

### DynamoDB Schema Changes

#### Signup_Table (BREAKING CHANGE — table recreation required)

| Attribute    | Type | Key | Description                          |
|-------------|------|-----|--------------------------------------|
| event_id    | S    | PK  | Event UUID                           |
| email       | S    | SK  | Attendee email address               |
| attendee_id | S    |     | UUID identifier for the attendee     |
| name        | S    |     | Attendee name                        |
| domains     | L    |     | List of interest domains             |
| created_at  | S    |     | ISO 8601 timestamp                   |

Previous schema: PK was `email` only. New schema adds `event_id` as PK and moves `email` to SK. This enables efficient per-event queries and data isolation.

#### Match_Table (BREAKING CHANGE — table recreation required)

| Attribute      | Type | Key | Description                        |
|---------------|------|-----|------------------------------------|
| event_id      | S    | PK  | Event UUID                         |
| match_id      | S    | SK  | Match pair UUID                    |
| attendee_1_id | S    |     | First attendee's UUID              |
| attendee_2_id | S    |     | Second attendee's UUID             |
| shared_domains| L    |     | List of shared interest domains    |
| created_at    | S    |     | ISO 8601 timestamp                 |

Previous schema: PK was `match_id` only. New schema adds `event_id` as PK and moves `match_id` to SK.

#### Event_Config_Table (SCHEMA CHANGE)

| Attribute   | Type | Key | Description                              |
|-------------|------|-----|------------------------------------------|
| event_id    | S    | PK  | Event UUID (replaces config_key)         |
| event_name  | S    |     | Event display name (1-200 chars)         |
| status      | S    |     | Event status: "active", "matched", "archived" |
| created_at  | S    |     | ISO 8601 timestamp of event creation     |

Previous schema: PK was `config_key` with a single "current_event" item. New schema uses `event_id` as PK, one record per event. This supports multiple concurrent events.

#### Match_History_Table (NO CHANGE)

Schema remains the same — already supports multiple events via `event_name` PK.

### API Changes

All endpoints gain an `event_id` parameter:

| Method | Path              | event_id source          | Change description                    |
|--------|-------------------|--------------------------|---------------------------------------|
| POST   | /signup           | Request body             | Stores under event_id partition       |
| GET    | /signups          | Query param `?event_id=` | Queries by event_id instead of scan   |
| POST   | /match            | Request body             | Matches within event_id partition     |
| GET    | /results          | Query param `?event_id=` | Queries by event_id instead of scan   |
| GET    | /export-matches   | Query param `?event_id=` | Queries by event_id instead of scan   |
| POST   | /reset            | Request body             | Resets only the specified event        |
| GET    | /event-config     | Query param `?event_id=` | Returns config for specific event     |
| PUT    | /event-config     | Request body             | Updates config for specific event     |
| GET    | /history          | (unchanged)              | Still scans Match_History_Table       |
| POST   | /events           | Request body (new)       | Creates a new event, returns event_id |
| GET    | /events           | (none)                   | Lists all active events               |

New endpoint: `POST /events` creates a new event with a generated UUID and stores it in Event_Config_Table. `GET /events` lists all events from Event_Config_Table.

### Handler Changes

Every handler that touches Signup_Table or Match_Table changes from `table.scan()` to `table.query(KeyConditionExpression=Key("event_id").eq(event_id))`. This is more efficient and naturally isolates data per event.

Key changes per handler:
- **signup_handler**: Extract `event_id` from body, use composite key `{event_id, email}` for duplicate check and put_item
- **get_signups_handler**: Extract `event_id` from query params, query instead of scan
- **match_handler**: Extract `event_id` from body, query signups by event_id, store matches with event_id PK, clear only that event's matches before re-matching
- **get_results_handler**: Extract `event_id` from query params, query instead of scan
- **export_matches_handler**: Extract `event_id` from query params, query instead of scan
- **reset_handler**: Extract `event_id` from body, query and delete only that event's data
- **event_config_handler**: Use `event_id` as PK instead of fixed "current_event" key

New handler:
- **events_handler**: POST creates event (generates UUID, stores in Event_Config_Table), GET lists all events

### Frontend Changes

- **signup.html**: Reads `event_id` from URL param (`signup.html?event=abc123`), includes it in POST /signup body
- **match.html**: Reads `event_id` from URL param, includes it in POST /match body and GET /signups call
- **results.html**: Reads `event_id` from URL param, includes it in GET /results call
- **admin.html**: Lists all events from GET /events, each with status and action buttons. "Create Event" generates a new event via POST /events. Event-specific links include event_id in URL params.

### Migration Strategy

Since all DynamoDB tables have `RemovalPolicy.DESTROY`, the migration is:
1. Deploy the updated CDK stack — old tables are destroyed, new tables created with new schemas
2. All existing data is lost (acceptable for this tool)
3. No data migration needed

## HTTPS and Custom Domain (Requirement 8)

### Overview

The frontend is served over HTTPS via CloudFront with a custom domain (`coffee.pucci.ai`). DNS is managed externally at Infomaniak; the CDK stack provisions the ACM certificate and CloudFront distribution, and outputs the values needed for manual DNS configuration.

### Architecture

```mermaid
flowchart LR
    User["Browser"] -->|HTTPS| CF["CloudFront\ncoffee.pucci.ai"]
    CF -->|OAC| S3["S3 Bucket\n(private)"]
    CF -->|TLS| ACM["ACM Certificate\ncoffee.pucci.ai"]
    DNS["Infomaniak DNS\npucci.ai"] -->|CNAME| CF
    DNS -->|CNAME| ACM
```

- CloudFront sits in front of the private S3 bucket, serving static files over HTTPS.
- The ACM certificate is DNS-validated; the operator adds a CNAME record in Infomaniak for validation.
- A second CNAME record points `coffee.pucci.ai` to the CloudFront distribution domain.
- The API Gateway retains its default `execute-api` HTTPS domain (no custom API domain).

### CDK Changes

```python
# ACM certificate (must be in us-east-1 for CloudFront)
certificate = acm.Certificate(
    "SiteCertificate",
    domain_name="coffee.pucci.ai",
    validation=acm.CertificateValidation.from_dns(),
)

# CloudFront distribution
distribution = cloudfront.Distribution(
    "SiteDistribution",
    default_behavior=BehaviorOptions(
        origin=origins.S3BucketOrigin.with_origin_access_control(frontend_bucket),
        viewer_protocol_policy=ViewerProtocolPolicy.REDIRECT_TO_HTTPS,
    ),
    domain_names=["coffee.pucci.ai"],
    certificate=certificate,
    default_root_object="signup.html",
    error_responses=[
        ErrorResponse(http_status=403, response_page_path="/signup.html", response_http_status=200),
        ErrorResponse(http_status=404, response_page_path="/signup.html", response_http_status=200),
    ],
)

# S3 bucket becomes private (no public access, no website hosting)
frontend_bucket = s3.Bucket("FrontendBucket", auto_delete_objects=True, removal_policy=DESTROY)

# BucketDeployment invalidates CloudFront cache
s3deploy.BucketDeployment(
    "DeployFrontend",
    sources=[Source.asset("../frontend")],
    destination_bucket=frontend_bucket,
    distribution=distribution,
    distribution_paths=["/*"],
)
```

### Deployment Workflow

1. Run `cdk deploy` — the stack creates the ACM certificate and pauses waiting for DNS validation.
2. In the AWS Console, go to Certificate Manager, find the pending certificate, and copy the CNAME name/value.
3. In Infomaniak DNS for `pucci.ai`, add the CNAME record for ACM validation.
4. Wait for validation (typically 2-5 minutes).
5. The deploy continues and creates the CloudFront distribution.
6. From the stack outputs, copy the `CloudFrontDomain` value (e.g. `d1234abcdef.cloudfront.net`).
7. In Infomaniak DNS, add a CNAME: `coffee` → `d1234abcdef.cloudfront.net`.
8. `https://coffee.pucci.ai` is now live.

### Stack Outputs

| Output            | Description                                                    |
|-------------------|----------------------------------------------------------------|
| ApiUrl            | API Gateway URL (unchanged)                                    |
| WebsiteUrl        | `https://coffee.pucci.ai`                                      |
| CloudFrontDomain  | CloudFront distribution domain for DNS CNAME target            |
| CertificateArn    | ACM certificate ARN for checking validation status in console  |
