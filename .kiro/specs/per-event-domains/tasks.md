# Implementation Plan: Per-Event Domains for Coffee Chat Matcher

## Overview

Replace the hardcoded `VALID_DOMAINS` constant with a configurable domain list stored per event in `Event_Config_Table`. Each event can have its own set of interest domains (with optional emoji), managed through a Domain Editor on the admin page. The signup form dynamically loads domains from the API, and backend validation checks attendee selections against the event's configured list. When no custom domains are configured, the system falls back to the current 8 default domains. Changes span backend models, four Lambda handlers, CDK permissions, three frontend pages, and the test data generator.

## Tasks

- [x] 1. Add domain models and DEFAULT_DOMAINS constant
  - [x] 1.1 Add `DEFAULT_DOMAINS`, `InterestDomain`, and `DomainList` to `backend/models.py`
    - Add `DEFAULT_DOMAINS` list of dicts with `name` and `emoji` keys (the current 8 domains)
    - Redefine `VALID_DOMAINS` as derived: `[d["name"] for d in DEFAULT_DOMAINS]`
    - Add `InterestDomain` Pydantic model with `name` (str, non-empty, ≤50 chars after trim) and `emoji` (str, default "", ≤2 Unicode code points)
    - Add `DomainList` Pydantic model with `domains` list validator: 2-20 items, unique names
    - _Requirements: 1.1, 1.3, 1.4, 1.5, 1.6_

  - [ ]* 1.2 Write property test for domain list validation (Property 3)
    - **Property 3: Domain list validation accepts valid and rejects invalid lists**
    - Generate random domain lists (valid and invalid) with hypothesis; verify `DomainList` accepts lists with 2-20 items, non-empty names ≤50 chars, optional emoji ≤2 code points, unique names; verify it rejects all others with descriptive errors
    - **Validates: Requirements 1.3, 1.4, 1.5, 1.6, 3.4, 3.5**

- [x] 2. Update event_config_handler for domain support
  - [x] 2.1 Update GET handler in `backend/handlers/event_config_handler.py`
    - After fetching the item, read the `domains` attribute
    - If `domains` is present and is a list, return it as-is in the response
    - If `domains` is absent, return `DEFAULT_DOMAINS` from `backend/models.py`
    - Add `domain_names` field to response: flat list of domain name strings derived from `domains`
    - Import `DEFAULT_DOMAINS` from `backend.models`
    - _Requirements: 3.1, 3.2, 3.6_

  - [x] 2.2 Update PUT handler in `backend/handlers/event_config_handler.py`
    - If request body contains a `domains` field, validate using `DomainList` model
    - On valid domains, store the validated list in the DynamoDB item alongside event_name
    - On invalid domains, return HTTP 400 with descriptive error from Pydantic
    - If `domains` is not in the request body, preserve existing domains (use update expression instead of put_item overwrite)
    - Import `InterestDomain`, `DomainList` from `backend.models`
    - _Requirements: 3.3, 3.4, 3.5_

  - [ ]* 2.3 Write property test for domain configuration round-trip (Property 1)
    - **Property 1: Domain configuration round-trip**
    - Generate random valid domain lists (2-20 domains, unique names ≤50 chars, optional emoji) with hypothesis; PUT via mocked handler then GET with same event_id; verify returned `domains` array matches in content and order
    - **Validates: Requirements 1.1, 3.1, 3.3**

  - [ ]* 2.4 Write property test for default domain fallback (Property 2)
    - **Property 2: Default domain fallback**
    - Create events without `domains` attribute in mocked DynamoDB; call GET handler; verify response `domains` equals `DEFAULT_DOMAINS` and `domain_names` equals `[d["name"] for d in DEFAULT_DOMAINS]`
    - **Validates: Requirements 1.2, 3.2**

  - [ ]* 2.5 Write property test for domain_names derivation (Property 4)
    - **Property 4: domain_names field is derived from domains**
    - Generate random valid domain lists with hypothesis; store via PUT, call GET; verify `domain_names` equals `[d["name"] for d in response["domains"]]` in same order
    - **Validates: Requirements 3.6**

- [x] 3. Update events_handler for optional initial domains
  - [x] 3.1 Update `_handle_post` in `backend/handlers/events_handler.py`
    - Accept optional `domains` field in request body
    - If present, validate using `DomainList` model; on invalid, return 400
    - If valid, store validated domains list in the new event's DynamoDB item
    - If absent, create event without `domains` attribute (uses defaults on read)
    - Import `InterestDomain`, `DomainList` from `backend.models`
    - _Requirements: 1.1, 3.3_

  - [ ]* 3.2 Write unit tests for events_handler domain support
    - Test POST with valid `domains` stores them in the item
    - Test POST without `domains` creates event without domains attribute
    - Test POST with invalid `domains` (e.g. <2 items, duplicate names) returns 400
    - _Requirements: 1.1, 1.3_

- [x] 4. Checkpoint - Verify backend domain models and config handlers
  - Ensure all tests pass, ask the user if questions arise.

- [x] 5. Update signup_handler for event-specific domain validation
  - [x] 5.1 Update `backend/validation.py` to accept dynamic domain list
    - Add `valid_domains: list[str] | None = None` parameter to `validate_signup`
    - When `valid_domains` is provided, use `SignupRequest.model_validate(data, context={"valid_domains": valid_domains})`
    - When `valid_domains` is None, use existing `SignupRequest(**data)` behavior
    - _Requirements: 5.2, 5.3_

  - [x] 5.2 Update `SignupRequest.domains_must_be_valid` in `backend/models.py`
    - Change validator signature to accept `info` parameter (Pydantic `ValidationInfo`)
    - Read `allowed` from `(info.context or {}).get("valid_domains", VALID_DOMAINS)`
    - Validate submitted domains against `allowed` instead of hardcoded `VALID_DOMAINS`
    - _Requirements: 5.2, 5.3, 5.4_

  - [x] 5.3 Update `backend/handlers/signup_handler.py` to fetch event domains
    - Read `EVENT_CONFIG_TABLE_NAME` from `os.environ`
    - After parsing body and extracting `event_id`, call `get_item` on Event_Config_Table
    - If item has `domains` attribute, extract `valid_domains = [d["name"] for d in item["domains"]]`
    - If item has no `domains` or item not found, set `valid_domains = None` (falls back to defaults)
    - Pass `valid_domains` to `validate_signup(body, valid_domains=valid_domains)`
    - Handle DynamoDB `ClientError` on the config fetch with 500 response
    - _Requirements: 5.1, 5.2, 5.3, 5.4, 5.5_

  - [x] 5.4 Update CDK stack for signup handler permissions
    - In `cdk/infrastructure/coffee_chat_stack.py`, add `event_config_table.grant_read_data(signup_fn)`
    - Add `EVENT_CONFIG_TABLE_NAME: event_config_table.table_name` to signup_fn environment variables
    - _Requirements: 5.1_

  - [ ]* 5.5 Write property test for signup validation against event-specific domains (Property 5)
    - **Property 5: Signup validates against event-specific domains**
    - Generate events with custom domain lists and signup requests with random domain selections using hypothesis; call signup handler via moto-mocked DynamoDB; verify signup accepted iff every submitted domain is in the event's list; verify 400 with invalid domain names listed when submitting unknown domains
    - **Validates: Requirements 5.2, 5.3, 5.4**

- [x] 6. Checkpoint - Verify signup validation with event-specific domains
  - Ensure all tests pass, ask the user if questions arise.

- [x] 7. Update frontend signup page for dynamic domain loading
  - [x] 7.1 Update `frontend/signup.js` to fetch domains from API
    - Add `DEFAULT_DOMAINS` constant (same 8 defaults with name/emoji) as fallback
    - Replace hardcoded `DOMAINS` array with `var DOMAINS = [];` initialized empty
    - Add `async function loadDomains()` that fetches GET `/event-config?event_id=X`
    - On success, set `DOMAINS = data.domains || DEFAULT_DOMAINS`
    - On failure, set `DOMAINS = DEFAULT_DOMAINS`
    - Show loading indicator in domain chips area while fetching
    - Call `renderDomainChips()` after domains are loaded
    - Call `loadDomains()` on init instead of `renderDomainChips()` directly
    - _Requirements: 4.1, 4.2, 4.3, 4.4, 4.5_

- [x] 8. Update frontend admin page with Domain Editor
  - [x] 8.1 Add Domain Editor to `frontend/admin.js`
    - When `selectEvent(evt)` is called, fetch GET `/event-config?event_id=X` to get current domains
    - Render a Domain Editor section in the event detail view with:
      - Editable list of domains (name input + emoji input per row)
      - Remove button per domain row
      - "Add Domain" button to append a new empty row
      - "Reset to Defaults" button that restores `DEFAULT_DOMAINS`
      - "Save Domains" button that calls PUT `/event-config` with updated `domains` array
    - Client-side validation: 2-20 domains, no duplicate names, name ≤50 chars non-empty, emoji optional
    - Show validation errors inline
    - Pre-populate with `DEFAULT_DOMAINS` when event has no custom domains
    - _Requirements: 2.1, 2.2, 2.3, 2.4, 2.5, 2.6, 2.7, 2.8, 2.9_

- [x] 9. Update frontend match and results pages for dynamic emoji maps
  - [x] 9.1 Update `frontend/match.js` for dynamic emoji map
    - Replace hardcoded `DOMAIN_EMOJI_MAP` with `var DOMAIN_EMOJI_MAP = {};`
    - Add `async function loadDomainEmojiMap()` that fetches GET `/event-config?event_id=X`
    - Build `DOMAIN_EMOJI_MAP` from `data.domains` array (name → emoji)
    - Fall back to default map on fetch failure
    - Call `loadDomainEmojiMap()` before `loadSignups()` and `checkExistingMatches()`
    - _Requirements: 6.3, 6.4_

  - [x] 9.2 Update `frontend/results.js` for dynamic emoji map
    - Replace hardcoded `DOMAIN_EMOJI_MAP` with `var DOMAIN_EMOJI_MAP = {};`
    - Add `async function loadDomainEmojiMap()` that fetches GET `/event-config?event_id=X`
    - Build `DOMAIN_EMOJI_MAP` from `data.domains` array (name → emoji)
    - Fall back to default map on fetch failure
    - Call `loadDomainEmojiMap()` before `loadResults()`
    - _Requirements: 6.3, 6.4_

- [x] 10. Checkpoint - Verify frontend changes
  - Ensure all tests pass, ask the user if questions arise.

- [x] 11. Update test data generator for optional domains parameter
  - [x] 11.1 Update `scripts/generate_test_data.py`
    - Add `domains: list[str] | None = None` parameter to `generate_attendees`
    - When provided, use `domain_list = domains`; otherwise use `VALID_DOMAINS`
    - Set `max_domains = min(8, len(domain_list))` for random selection
    - Add `--domains` CLI argument accepting comma-separated domain names
    - Pass parsed domains to `generate_attendees` when provided
    - _Requirements: 7.1, 7.2, 7.3_

  - [ ]* 11.2 Write property test for test data generator (Property 6)
    - **Property 6: Test data generator respects provided domain list**
    - Generate random domain lists (≥2 items) with hypothesis; call `generate_attendees` with custom domains; verify each attendee has 2-min(8, len(domains)) domains and every domain is in the provided list; verify default behavior uses `VALID_DOMAINS`
    - **Validates: Requirements 7.1, 7.2, 7.3**

- [x] 12. Final checkpoint - Ensure all tests pass
  - Ensure all tests pass, ask the user if questions arise.

## Notes

- Tasks marked with `*` are optional and can be skipped for faster MVP
- Each task references specific requirements for traceability
- Property tests use `hypothesis` with minimum 100 examples per test
- All DynamoDB interactions in tests use `moto` for mocking
- Checkpoints ensure incremental validation between major phases
- Python backend follows PEP8, type hints, Black formatting, Google-style docstrings
- Frontend uses vanilla HTML/CSS/JS with 2-space indentation and camelCase naming
- All handler changes follow existing patterns: aws_lambda_powertools Logger, _build_response helper, CORS headers, try/except ClientError
- The only CDK change is granting signup Lambda read access to Event_Config_Table and adding the env var
