# Design Document: Community Coffee Chat Matcher

## Overview

The Community Coffee Chat Matcher is a serverless web application that pairs conference attendees for coffee chats based on shared interest domains. The system consists of a static frontend hosted on S3, a REST API via API Gateway backed by Lambda functions, DynamoDB for persistence, and Amazon SES for email notifications. All infrastructure is defined in a single AWS CDK v2 (Python) stack with full teardown support.

The application flow is:
1. Attendees register via a mobile-friendly signup form, selecting at least 2 of 8 interest domains.
2. An organizer views all signups on an admin page with avatar pictograms.
3. The organizer triggers matching, which pairs attendees by shared interests.
4. A match animation reveals pairs on screen with staggered coffee-cup reveals.
5. Each attendee receives an email with their partner's info and shared domains.
6. A results page shows anonymized match pairs (avatars only, no PII).

```mermaid
flowchart LR
    A[Attendee] -->|Signup Form| B[API Gateway]
    B --> C[Signup Lambda]
    C --> D[(Signup_Table)]
    E[Organizer] -->|Admin Page| B
    B --> F[Match Lambda]
    F --> D
    F --> G[(Match_Table)]
    F --> H[SES Email]
    B --> I[Results Lambda]
    I --> G
```

## Architecture

### System Architecture

The application follows a serverless, single-stack architecture pattern:

```mermaid
graph TB
    subgraph Frontend["S3 Static Website"]
        SF[Signup Form]
        AP[Admin Page]
        RP[Results Page]
    end

    subgraph API["API Gateway REST API"]
        POST_SIGNUP["POST /signup"]
        GET_SIGNUPS["GET /signups"]
        POST_MATCH["POST /match"]
        GET_RESULTS["GET /results"]
    end

    subgraph Lambdas["Lambda Functions"]
        SL[signup_handler]
        GL[get_signups_handler]
        ML[match_handler]
        RL[get_results_handler]
    end

    subgraph Storage["DynamoDB"]
        ST[(Signup_Table)]
        MT[(Match_Table)]
    end

    subgraph Email["Amazon SES"]
        ES[Email Service]
    end

    SF --> POST_SIGNUP --> SL --> ST
    AP --> GET_SIGNUPS --> GL --> ST
    AP --> POST_MATCH --> ML --> ST
    ML --> MT
    ML --> ES
    RP --> GET_RESULTS --> RL --> MT
```

### API Endpoints

| Method | Path       | Lambda Handler        | Description                        |
|--------|------------|-----------------------|------------------------------------|
| POST   | /signup    | signup_handler        | Register a new attendee            |
| GET    | /signups   | get_signups_handler   | List all registered attendees      |
| POST   | /match     | match_handler         | Trigger matching and send emails   |
| GET    | /results   | get_results_handler   | Retrieve anonymized match results  |

### Design Decisions

1. **Single Lambda per endpoint** rather than a monolithic handler — keeps each function focused and independently deployable within the single stack.
2. **DynamoDB over RDS** — no schema migrations, pay-per-request pricing, and instant teardown with `RemovalPolicy.DESTROY`.
3. **Static frontend on S3** — no server-side rendering needed; simple HTML/CSS/JS keeps the prototype lightweight.
4. **Matching runs synchronously in Lambda** — attendee counts at a conference session are small (tens to low hundreds), so the matching algorithm completes well within Lambda timeout.
5. **SES for email** — native AWS integration, no third-party dependencies. Requires verified sender identity (domain or email) before deployment.


## Components and Interfaces

### Backend Components

#### 1. `signup_handler` Lambda (Python)

Handles attendee registration. Validates and sanitizes input, checks for duplicate emails, and stores the record.

```python
# POST /signup
# Request body:
{
    "name": str,        # 1-100 chars, stripped, HTML-free
    "email": str,       # valid email, max 254 chars, stripped, HTML-free
    "domains": list[str] # 2-8 items from VALID_DOMAINS
}

# Success response: 201
{
    "message": "Signup successful",
    "attendee_id": str  # UUID
}

# Error responses: 400 (validation), 409 (duplicate email)
```

#### 2. `get_signups_handler` Lambda (Python)

Returns all registered attendees for the admin page.

```python
# GET /signups
# Response: 200
{
    "attendees": [
        {
            "attendee_id": str,
            "name": str,
            "domains": list[str]
        }
    ]
}
```

Note: Email addresses are excluded from this response to protect attendee privacy on the admin display.

#### 3. `match_handler` Lambda (Python)

Runs the matching algorithm, stores results, and triggers email notifications.

```python
# POST /match
# Response: 200
{
    "matches": [
        {
            "match_id": str,
            "attendee_1": {"attendee_id": str, "name": str, "domains": list[str]},
            "attendee_2": {"attendee_id": str, "name": str, "domains": list[str]},
            "shared_domains": list[str]
        }
    ]
}
```

#### 4. `get_results_handler` Lambda (Python)

Returns anonymized match results (avatar data only, no names or emails).

```python
# GET /results
# Response: 200
{
    "matches": [
        {
            "match_id": str,
            "attendee_1": {"attendee_id": str, "initials": str, "color": str, "domains": list[str]},
            "attendee_2": {"attendee_id": str, "initials": str, "color": str, "domains": list[str]},
            "shared_domains": list[str]
        }
    ]
}
```

### Shared Backend Modules

#### `validation.py`

Centralized input validation and sanitization logic used by Lambda handlers.

```python
VALID_DOMAINS: list[str] = [
    "Serverless", "Containers", "AI/ML", "Security",
    "DevOps/CI-CD", "Data & Analytics", "Community Building", "Career Growth"
]

def validate_signup(data: dict) -> SignupRequest:
    """Validate and sanitize signup input using pydantic."""

def sanitize_string(value: str) -> str:
    """Strip whitespace and remove HTML tags."""

def validate_email(email: str) -> str:
    """Validate email format and length."""
```

#### `matcher.py`

The interest-based matching algorithm.

```python
def match_attendees(attendees: list[Attendee], organizer: Attendee) -> list[MatchPair]:
    """
    Match attendees by shared interest domains.

    Algorithm:
    1. Build a similarity score for each possible pair (count of shared domains).
    2. Sort candidate pairs by score descending (greedy approach).
    3. Greedily assign pairs: pick the highest-scoring unmatched pair, mark both as matched.
    4. Any remaining unmatched attendees with no shared-domain partner are paired randomly.
    5. If odd count remains, pair the last attendee with the organizer (wildcard).
    """
```

#### `avatar.py`

Avatar pictogram generation utilities.

```python
def get_initials(name: str) -> str:
    """Extract up to 2 initials from a name."""

def name_to_color(name: str) -> str:
    """Derive a hex color from a deterministic hash of the name."""

DOMAIN_EMOJI_MAP: dict[str, str] = {
    "Serverless": "⚡", "Containers": "📦", "AI/ML": "🤖",
    "Security": "🔒", "DevOps/CI-CD": "🔄", "Data & Analytics": "📊",
    "Community Building": "🤝", "Career Growth": "🚀"
}
```

#### `email_service.py`

SES email sending with error logging. Emails are written in French and mention the AWS Summit Paris event context.

```python
def send_match_emails(matches: list[MatchPair]) -> list[EmailResult]:
    """Send notification emails in French to all matched pairs.
    
    Emails include:
    - Partner's name, email, and shared domains
    - Mention that they signed up during the AWS Summit Paris
    - Subject line in French
    """
```

### Frontend Components

#### `config.js`

Shared configuration for all frontend pages.

```javascript
window.COFFEE_CHAT_API_URL = "https://REPLACE_WITH_API_GATEWAY_URL/prod";
window.SHOW_EVENT_BANNER = true; // Toggle event banner on signup page
```

#### `signup.html` / `signup.js`

- Responsive signup form (320px–1440px)
- Tappable domain chips (min 44×44px tap targets)
- Single-column layout below 600px
- Client-side validation (name, email format, min 2 domains)
- Displays confirmation or error messages from API responses
- Confirmation message includes session details (DEV212, Developer Community Zone, 14h)
- No navigation links to admin or results pages (participant-facing only)
- Optional event banner ("AWS Summit Paris — Coffee Chat Matcher") controlled by `SHOW_EVENT_BANNER` flag in config.js

#### `auth.js`

- Shared client-side passphrase gate for admin and results pages
- Prompts for passphrase on page load; redirects to signup on failure
- Stores authentication state in `sessionStorage` for the browser session
- Loaded before page-specific JS on admin.html and results.html

#### `admin.html` / `admin.js`

- Protected by passphrase gate (auth.js)
- Fetches and displays all signups as avatar pictograms
- "Match" button triggers POST /match
- Match animation: floating avatar pool → staggered pair reveal with coffee cup icons
- Navigation to results page after animation completes

#### `results.html` / `results.js`

- Protected by passphrase gate (auth.js)
- Fetches and displays anonymized match pairs
- Avatar pictograms only (colored circles with initials + domain emojis)
- No names or emails displayed

#### `styles.css`

- Shared responsive styles
- CSS custom properties for theming
- Media queries for mobile breakpoints


## Data Models

### Pydantic Models (Backend)

```python
from pydantic import BaseModel, EmailStr, field_validator
from typing import Optional
import uuid


VALID_DOMAINS = [
    "Serverless", "Containers", "AI/ML", "Security",
    "DevOps/CI-CD", "Data & Analytics", "Community Building", "Career Growth",
]


class SignupRequest(BaseModel):
    """Validated signup form input."""
    name: str           # 1-100 chars, sanitized
    email: EmailStr     # max 254 chars, sanitized
    domains: list[str]  # 2-8 items, each in VALID_DOMAINS

    @field_validator("name")
    @classmethod
    def name_not_empty(cls, v: str) -> str:
        v = sanitize_string(v)
        if not v or len(v) > 100:
            raise ValueError("Name must be 1-100 characters")
        return v

    @field_validator("domains")
    @classmethod
    def domains_valid(cls, v: list[str]) -> list[str]:
        if len(v) < 2:
            raise ValueError("At least 2 domains required")
        if not all(d in VALID_DOMAINS for d in v):
            raise ValueError("Invalid domain selected")
        return v


class Attendee(BaseModel):
    """Stored attendee record."""
    attendee_id: str    # UUID
    name: str
    email: str
    domains: list[str]


class MatchPair(BaseModel):
    """A matched pair of attendees."""
    match_id: str       # UUID
    attendee_1_id: str
    attendee_2_id: str
    shared_domains: list[str]


class AvatarData(BaseModel):
    """Anonymized avatar for public display."""
    attendee_id: str
    initials: str       # 1-2 characters
    color: str          # hex color, e.g. "#A3C4F3"
    domains: list[str]
```

### DynamoDB Table Schemas

#### Signup_Table

| Attribute     | Type   | Key  | Description                          |
|---------------|--------|------|--------------------------------------|
| email         | S      | PK   | Attendee email (ensures uniqueness)  |
| attendee_id   | S      |      | UUID identifier                      |
| name          | S      |      | Sanitized attendee name              |
| domains       | L      |      | List of selected interest domains    |
| created_at    | S      |      | ISO 8601 timestamp                   |

Using `email` as the partition key naturally enforces uniqueness and enables O(1) duplicate checks via `GetItem` before writing.

#### Match_Table

| Attribute       | Type   | Key  | Description                          |
|-----------------|--------|------|--------------------------------------|
| match_id        | S      | PK   | UUID identifier for the match pair   |
| attendee_1_id   | S      |      | First attendee's UUID                |
| attendee_2_id   | S      |      | Second attendee's UUID               |
| shared_domains  | L      |      | List of shared interest domains      |
| created_at      | S      |      | ISO 8601 timestamp                   |

### CDK Stack Resources

```python
# Pseudocode for the single CDK stack
class CoffeeChatStack(Stack):
    def __init__(self, scope, construct_id, **kwargs):
        # DynamoDB tables (RemovalPolicy.DESTROY)
        signup_table = Table("SignupTable", partition_key="email", ...)
        match_table = Table("MatchTable", partition_key="match_id", ...)

        # Lambda functions (Python runtime)
        signup_fn = Function("SignupHandler", handler="signup_handler.handler", ...)
        get_signups_fn = Function("GetSignupsHandler", ...)
        match_fn = Function("MatchHandler", ...)
        get_results_fn = Function("GetResultsHandler", ...)

        # API Gateway REST API
        api = RestApi("CoffeeChatApi", ...)
        # POST /signup, GET /signups, POST /match, GET /results

        # S3 bucket for frontend (auto_delete_objects=True, RemovalPolicy.DESTROY)
        frontend_bucket = Bucket("FrontendBucket", ...)

        # CfnOutputs
        CfnOutput("ApiUrl", value=api.url)
        CfnOutput("WebsiteUrl", value=frontend_bucket.bucket_website_url)
```


## Correctness Properties

*A property is a characteristic or behavior that should hold true across all valid executions of a system — essentially, a formal statement about what the system should do. Properties serve as the bridge between human-readable specifications and machine-verifiable correctness guarantees.*

### Property 1: Valid signup acceptance and invalid signup rejection

*For any* signup input, the validation function should accept it if and only if the name is a non-empty string of at most 100 characters, the email conforms to standard email format and is at most 254 characters, and at least 2 domains are selected from the predefined list of 8. All other inputs should be rejected with a descriptive error.

**Validates: Requirements 1.3, 2.1, 2.2, 2.3, 2.5**

### Property 2: Sanitization idempotence

*For any* string input, applying the sanitize function twice should produce the same result as applying it once. Additionally, the sanitized output should contain no leading/trailing whitespace and no HTML tags.

**Validates: Requirements 2.4**

### Property 3: Signup persistence round-trip

*For any* valid signup request, after storing the attendee record, retrieving all attendees should include a record with the same attendee_id, name, and domains as the original submission.

**Validates: Requirements 1.6, 4.1**

### Property 4: Duplicate email prevention

*For any* email address that already exists in the Signup_Table, submitting a second signup with the same email should be rejected with a 409 status, and the total number of attendees should remain unchanged.

**Validates: Requirements 3.1**

### Property 5: Avatar determinism and correctness

*For any* attendee name, `get_initials` should return a string of 1–2 uppercase characters, `name_to_color` should return a valid 7-character hex color string (e.g. `#A3C4F3`), and calling both functions multiple times with the same name should always produce the same results.

**Validates: Requirements 4.2**

### Property 6: Matching completeness invariant

*For any* list of attendees (with an organizer for odd counts), the matcher should produce a set of pairs where every attendee appears in exactly one pair. If the attendee count is even, the number of pairs should equal `len(attendees) / 2`. If odd, the number of pairs should equal `(len(attendees) + 1) / 2` with the organizer filling the last spot.

**Validates: Requirements 5.3, 5.4**

### Property 7: Matching shared-domain preference

*For any* list of attendees where at least one pair shares a common interest domain, the matcher should produce pairs such that every pair that could have been matched by shared domain is matched by shared domain — i.e., no pair is randomly matched if a shared-domain pairing was available for either member.

**Validates: Requirements 5.1, 5.2**

### Property 8: Match persistence round-trip

*For any* set of match pairs produced by the matcher, after storing them in the Match_Table, retrieving all matches should return the same set of match_ids, attendee pairs, and shared domains.

**Validates: Requirements 5.5, 7.1**

### Property 9: Results page excludes PII

*For any* match result returned by the GET /results endpoint, the response should contain only attendee_id, initials, color, and domains for each attendee — never the attendee's name or email address.

**Validates: Requirements 7.2**

### Property 10: Email notification completeness and content

*For any* set of match pairs, the email service should attempt to send exactly one email per attendee (2 emails per pair). Each email body should contain the matched partner's name, email address, and the list of shared interest domains.

**Validates: Requirements 8.1, 8.2**

### Property 11: Email failure logging

*For any* email send failure, the system should log an entry containing the target attendee's identifier and the error details. The number of log entries should equal the number of failed sends.

**Validates: Requirements 8.3**


## Error Handling

### Backend Error Handling

| Scenario                        | HTTP Status | Response Body                                      |
|---------------------------------|-------------|----------------------------------------------------|
| Invalid signup data             | 400         | `{"error": "Descriptive validation message"}`      |
| Duplicate email                 | 409         | `{"error": "Email already registered"}`            |
| No attendees to match           | 400         | `{"error": "Not enough attendees to match"}`       |
| SES email send failure          | N/A         | Logged; matching still succeeds (best-effort email)|
| DynamoDB read/write failure     | 500         | `{"error": "Internal server error"}`               |
| Malformed JSON request body     | 400         | `{"error": "Invalid request body"}`                |

### Error Handling Strategy

- **Validation errors** are caught at the pydantic model layer and returned as 400 responses with specific field-level messages.
- **Duplicate emails** are detected via a DynamoDB `GetItem` before `PutItem` (using email as PK makes this a single read).
- **Email failures** are non-blocking: the match_handler logs failures but returns the match results regardless. This ensures the animation and results page work even if SES has issues.
- **Unhandled exceptions** in Lambda are caught by a top-level try/except that returns a generic 500 response and logs the full traceback.

### Frontend Error Handling

- Display user-friendly error messages for 400 and 409 responses.
- Show a generic "Something went wrong" message for 500 responses.
- Disable the submit button during API calls to prevent double-submission.
- Disable the "Match" button after triggering to prevent duplicate match runs.

### CORS Configuration

- API Gateway enables CORS for the S3 website origin.
- All responses include appropriate `Access-Control-Allow-Origin` headers.

## Testing Strategy

### Testing Framework

- **Backend**: pytest with `hypothesis` for property-based testing
- **Frontend**: Manual testing (static HTML/JS prototype — no framework-level test tooling)
- **Infrastructure**: CDK assertion tests using `aws_cdk.assertions`

### Unit Tests

Place tests in `/tests` directory mirroring the source structure. Each module should have:
- 1 expected-use test
- 1 edge-case test
- 1 failure-case test

Key unit test targets:
- `validation.py`: Test specific valid/invalid inputs, boundary values (empty name, 100-char name, 101-char name, 254-char email, malformed emails, invalid domains)
- `matcher.py`: Test specific matching scenarios (2 attendees with shared domain, 2 with no shared domain, odd count with organizer wildcard, single attendee)
- `avatar.py`: Test specific names for expected initials and color output
- `email_service.py`: Test email body construction with mock SES client, test failure logging with simulated SES errors
- CDK stack: Assert resource counts, removal policies, and CfnOutputs using `aws_cdk.assertions.Template`

### Property-Based Tests

Use `hypothesis` (Python) with a minimum of 100 examples per property test. Each test must reference its design property with a comment tag.

| Property | Test Description | Tag |
|----------|-----------------|-----|
| 1 | Generate random signup dicts, verify accept/reject matches rules | `Feature: coffee-chat-matcher, Property 1: Valid signup acceptance and invalid signup rejection` |
| 2 | Generate random strings, verify sanitize is idempotent and strips whitespace/HTML | `Feature: coffee-chat-matcher, Property 2: Sanitization idempotence` |
| 3 | Generate valid signups, store and retrieve, verify round-trip | `Feature: coffee-chat-matcher, Property 3: Signup persistence round-trip` |
| 4 | Generate attendees, insert, re-insert same email, verify rejection | `Feature: coffee-chat-matcher, Property 4: Duplicate email prevention` |
| 5 | Generate random names, verify initials length/case, color format, determinism | `Feature: coffee-chat-matcher, Property 5: Avatar determinism and correctness` |
| 6 | Generate random attendee lists (even/odd sizes), verify every attendee in exactly one pair | `Feature: coffee-chat-matcher, Property 6: Matching completeness invariant` |
| 7 | Generate attendee lists with known shared domains, verify shared-domain pairs are preferred | `Feature: coffee-chat-matcher, Property 7: Matching shared-domain preference` |
| 8 | Generate match pairs, store and retrieve, verify round-trip | `Feature: coffee-chat-matcher, Property 8: Match persistence round-trip` |
| 9 | Generate match results, verify response schema excludes name/email fields | `Feature: coffee-chat-matcher, Property 9: Results page excludes PII` |
| 10 | Generate match pairs, verify email count = 2× pairs and each email contains partner info | `Feature: coffee-chat-matcher, Property 10: Email notification completeness and content` |
| 11 | Simulate SES failures, verify log entries match failure count with correct identifiers | `Feature: coffee-chat-matcher, Property 11: Email failure logging` |

### Test Configuration

```python
# conftest.py
from hypothesis import settings

# Register a profile for CI with more examples
settings.register_profile("ci", max_examples=500)
settings.register_profile("default", max_examples=100)
settings.load_profile("default")
```

### Mocking Strategy

- **DynamoDB**: Use `moto` library to mock DynamoDB tables in tests
- **SES**: Use `moto` to mock SES, or inject a mock email client for unit tests
- **Lambda context**: Use a simple mock object for the Lambda context parameter
