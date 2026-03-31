# Implementation Plan: Admin Tooling for Coffee Chat Matcher

## Overview

Extend the Coffee Chat Matcher with admin capabilities: test data generation, bulk import, match export, event reset with history, configurable event name, and multi-tenancy for parallel events. New backend handlers follow existing patterns (Powertools logging, CORS, error handling). New DynamoDB tables and Lambda functions are added to the existing CDK stack. Frontend changes extend admin.html/admin.js, results.js, signup.js, match.js. All data is partitioned by event_id for multi-tenancy.

## Tasks

- [x] 1. Add new data models and event config validation
  - [x] 1.1 Add EventConfig, MatchHistoryRecord, and ExportMatchRecord models to `backend/models.py`
    - Add `EventConfig` Pydantic model with `config_key` (str) and `event_name` (str, 1-200 chars) with field validator
    - Add `MatchHistoryRecord` model with event_name, timestamp, match_id, attendee names/emails, shared_domains
    - Add `ExportMatchRecord` model with match_id, attendee names/emails, shared_domains
    - _Requirements: 5.9, 4.4, 3.2_

  - [ ]* 1.2 Write property test for event name validation (Property 10)
    - **Property 10: Event name validation**
    - Generate random strings (including empty, whitespace-only, long strings) with hypothesis; verify the EventConfig validator accepts non-empty strings ≤200 chars after trimming and rejects all others
    - **Validates: Requirements 5.9**

- [x] 2. Create test data generator script
  - [x] 2.1 Create `scripts/generate_test_data.py`
    - Implement `generate_attendees(count=200)` returning list of dicts with name, email, domains
    - Use predefined first/last name lists for realistic names
    - Guarantee email uniqueness via zero-padded index in local part
    - Assign 2-8 random Interest_Domains from VALID_DOMAINS per attendee
    - Implement `main()` entry point: parse optional output path arg, write JSON file
    - _Requirements: 1.1, 1.2, 1.3, 1.4, 1.5, 1.6, 1.7_

  - [ ]* 2.2 Write property test for test data generation (Property 1)
    - **Property 1: Test data generation structural validity**
    - Generate test data with random count via hypothesis; verify output has exactly N attendees, unique emails, non-empty names, 2-8 valid domains per attendee, and valid JSON round-trip
    - **Validates: Requirements 1.1, 1.2, 1.4, 1.5, 1.7**

- [x] 3. Checkpoint - Verify models and test data generator
  - Ensure all tests pass, ask the user if questions arise.

- [x] 4. Implement new backend handlers
  - [x] 4.1 Implement `backend/handlers/export_matches_handler.py`
    - Create `handler(event, context)` for GET /export-matches
    - Scan Match_Table and Signup_Table, fetch event name from Event_Config_Table
    - Return JSON with event_name and matches array containing match_id, attendee names/emails, shared_domains
    - Use "Unknown" for name and empty string for email if attendee record missing
    - Follow existing handler patterns: Powertools logger, CORS headers, ClientError handling
    - _Requirements: 3.6, 3.2_

  - [x] 4.2 Write property test for export completeness (Property 5)
    - **Property 5: Export endpoint returns complete match data**
    - Use moto to mock DynamoDB; generate matches + attendees, call export handler, verify one record per match with correct names/emails/domains and no missing fields
    - **Validates: Requirements 3.6**

  - [x] 4.3 Implement `backend/handlers/reset_handler.py`
    - Create `handler(event, context)` for POST /reset
    - Read event name from Event_Config_Table (default: "Coffee Chat Matcher")
    - Scan Match_Table + Signup_Table to build full match records with attendee details
    - Archive to Match_History_Table with event_name + ISO timestamp (sort key: timestamp#match_id)
    - Scan and batch-delete all items from Signup_Table and Match_Table
    - Return archived_matches, deleted_signups, deleted_matches counts
    - If archive fails, return 500 and leave data intact
    - _Requirements: 4.3, 4.4, 4.5, 4.6, 4.9_

  - [ ]* 4.4 Write property test for reset archival (Property 6)
    - **Property 6: Reset archives all matches with complete data**
    - Use moto to mock DynamoDB; generate matches + attendees, call reset handler, verify Match_History_Table contains one record per original match with event_name, valid timestamp, and full match data
    - **Validates: Requirements 4.3, 4.4**

  - [ ]* 4.5 Write property test for reset table clearing (Property 7)
    - **Property 7: Reset clears both tables**
    - Use moto to mock DynamoDB; generate signups + matches, call reset handler, verify Signup_Table and Match_Table scans return zero items
    - **Validates: Requirements 4.5, 4.6**

  - [x] 4.6 Implement `backend/handlers/history_handler.py`
    - Create `handler(event, context)` for GET /history
    - List mode: scan Match_History_Table, group by (event_name, timestamp), return events list with event_name, timestamp, match_count
    - Detail mode: accept event_name + timestamp query params, query by PK with sort key begins_with, return full match records
    - Follow existing handler patterns
    - _Requirements: 4.10, 4.13_

  - [ ]* 4.7 Write property test for history summaries (Property 8)
    - **Property 8: History endpoint returns correct event summaries**
    - Use moto to mock DynamoDB; generate archived events, call history handler, verify one entry per unique (event_name, timestamp) with correct match_count
    - **Validates: Requirements 4.10**

  - [x] 4.8 Implement `backend/handlers/event_config_handler.py`
    - Create `handler(event, context)` handling both GET and PUT /event-config via method dispatch
    - GET: return event_name from Event_Config_Table, default "Coffee Chat Matcher" if not found
    - PUT: validate event_name (non-empty, ≤200 chars after trim), store in Event_Config_Table
    - Return 400 for invalid input, 200 on success
    - _Requirements: 5.1, 5.2, 5.3, 5.4, 5.9, 5.10_

  - [ ]* 4.9 Write property test for event config round-trip (Property 9)
    - **Property 9: Event config round-trip**
    - Use moto to mock DynamoDB; generate random valid event names (1-200 chars), PUT then GET, verify round-trip returns same name
    - **Validates: Requirements 5.2**

- [x] 5. Checkpoint - Verify backend handlers
  - Ensure all tests pass, ask the user if questions arise.

- [x] 6. Modify existing components for event name integration
  - [x] 6.1 Update `backend/email_service.py` to accept event_name parameter
    - Add `event_name: str = "Coffee Chat Matcher"` parameter to `send_match_emails`
    - Update `_build_email_body` to use the configured event name instead of hardcoded "AWS Summit Paris"
    - Update email subject line to use event_name
    - _Requirements: 5.6_

  - [ ]* 6.2 Write property test for email event name (Property 11)
    - **Property 11: Email body contains configured event name**
    - Generate random event names + match pairs with hypothesis; verify email body contains the configured event name and does not contain "AWS Summit Paris" when a different name is configured
    - **Validates: Requirements 5.6**

  - [x] 6.3 Update `backend/handlers/match_handler.py` to read event name
    - Fetch event name from Event_Config_Table before calling `send_match_emails`
    - Pass event_name to `send_match_emails`
    - Add EVENT_CONFIG_TABLE_NAME to environment variables
    - _Requirements: 5.6, 5.7_

- [x] 7. Checkpoint - Verify event name integration
  - Ensure all tests pass, ask the user if questions arise.

- [x] 8. Update CDK infrastructure stack
  - [x] 8.1 Add new DynamoDB tables to `cdk/infrastructure/coffee_chat_stack.py`
    - Add Match_History_Table with composite key (event_name PK, timestamp SK), PAY_PER_REQUEST, DESTROY, PITR enabled
    - Add Event_Config_Table with config_key PK, PAY_PER_REQUEST, DESTROY, PITR enabled
    - _Requirements: 6.1, 6.2_

  - [x] 8.2 Add new Lambda functions and API routes
    - Add export_matches_fn, reset_fn, history_fn, event_config_fn Lambda functions with 30s timeout and 256MB memory
    - Add environment variables for all table names to new and updated Lambdas
    - Add EVENT_CONFIG_TABLE_NAME to existing match_fn environment
    - Grant appropriate IAM permissions per design (read/write/delete as specified)
    - Add API routes: GET /export-matches, POST /reset, GET /history, GET /event-config, PUT /event-config
    - Add CORS preflight for new routes
    - _Requirements: 6.3, 6.4, 6.5, 6.6_

- [x] 9. Checkpoint - Verify CDK stack updates
  - Ensure all tests pass, ask the user if questions arise.

- [x] 10. Update frontend - Admin page enhancements
  - [x] 10.1 Add new DOM sections to `frontend/admin.html`
    - Add event config section with editable name field and save button
    - Add import section with file input and progress bar
    - Add export CSV button alongside match results
    - Add reset section with button and confirmation dialog
    - Add match history section with table of past events
    - _Requirements: 2.1, 3.1, 4.1, 4.11, 5.1_

  - [x] 10.2 Implement bulk import in `frontend/admin.js`
    - Add Import JSON button handler: file input, JSON parsing, validation
    - Send parallel POST /signup requests with batched concurrency (10 at a time) using Promise.allSettled
    - Display progress indicator (e.g. "42/200 imported")
    - On completion, refresh attendee list and show failure summary if any
    - Show error for invalid JSON files
    - _Requirements: 2.1, 2.2, 2.3, 2.4, 2.5, 2.6, 2.7_

  - [x] 10.3 Implement CSV export in `frontend/admin.js`
    - Fetch GET /export-matches, build CSV client-side with header row
    - Trigger browser download with filename containing event name and date
    - Show export button only when matches exist
    - _Requirements: 3.1, 3.2, 3.3_

  - [x] 10.4 Implement reset flow in `frontend/admin.js`
    - Add three-choice confirmation dialog: "Archive & Reset", "Reset Without Archiving", "Cancel"
    - On "Archive & Reset", call POST /reset with archive=true; on "Reset Without Archiving", call with archive=false
    - On success, refresh page to show empty state and re-enable match button
    - On failure, display error message from API
    - _Requirements: 4.1, 4.2, 4.7, 4.8, 4.17, 4.18_

  - [x] 10.5 Implement match history display in `frontend/admin.js`
    - Fetch GET /history and render table of past events (event_name, timestamp, match_count)
    - Add "View" link on each archived event card that navigates to results.html with event_name and timestamp query params
    - Add "CSV" button on each archived event card to export archived match data
    - _Requirements: 4.10, 4.11, 4.12, 4.16_

  - [x] 10.6 Implement event config management in `frontend/admin.js`
    - Fetch GET /event-config on load and populate editable field
    - Save button calls PUT /event-config with validation (non-empty, ≤200 chars)
    - Show inline validation errors and save failure messages
    - _Requirements: 5.1, 5.2, 5.9, 5.10_

- [x] 11. Update frontend - Signup and Results pages
  - [x] 11.1 Update `frontend/signup.js` for dynamic event banner
    - On load, fetch GET /event-config and update banner text
    - Fall back to "Coffee Chat Matcher" if no configured name
    - _Requirements: 5.5, 5.8_

  - [x] 11.2 Add export button and archived event viewing to `frontend/results.js`
    - Add Export CSV button that fetches GET /export-matches and triggers browser CSV download
    - Detect archived event query params (event_name, timestamp) and load match data from GET /history detail endpoint
    - Display archived event name with "(Archived)" label in the event banner when viewing archived data
    - Use dedicated archived match card rendering for history records
    - _Requirements: 3.4, 3.5, 4.14, 4.15_

- [x] 12. Checkpoint - Verify frontend changes
  - Ensure all tests pass, ask the user if questions arise.

- [x] 13. Integration wiring and final tests
  - [x] 13.1 Write integration tests for new admin tooling flows
    - Test export flow: create signups + matches in mocked DynamoDB, call GET /export-matches, verify complete data
    - Test reset flow: create signups + matches, call POST /reset, verify tables cleared and history populated
    - Test event config flow: PUT event name, GET event name, verify round-trip
    - Test history flow: archive multiple events, call GET /history, verify summaries
    - Use moto for AWS service mocking
    - _Requirements: 3.6, 4.3, 4.5, 4.6, 4.10, 5.2_

- [x] 14. Final checkpoint - Ensure all tests pass
  - Ensure all tests pass, ask the user if questions arise.

- [x] 15. Multi-tenancy: Update DynamoDB table schemas
  - [x] 15.1 Update CDK stack to use composite keys for Signup_Table and Match_Table
    - Signup_Table: PK `event_id` (S), SK `email` (S) — replaces single PK `email`
    - Match_Table: PK `event_id` (S), SK `match_id` (S) — replaces single PK `match_id`
    - Event_Config_Table: PK `event_id` (S) — replaces PK `config_key`, add `status` and `created_at` attributes
    - _Requirements: 7.2, 7.3, 7.4, 6.7, 6.8_

- [x] 16. Multi-tenancy: Create events handler
  - [x] 16.1 Create `backend/handlers/events_handler.py`
    - POST /events: generate UUID event_id, accept event_name in body, store in Event_Config_Table with status="active" and created_at timestamp, return event_id
    - GET /events: scan Event_Config_Table, return list of all events with event_id, event_name, status, created_at
    - Follow existing handler patterns
    - _Requirements: 7.1, 7.12, 7.13_
  - [x] 16.2 Add events Lambda and API routes to CDK stack
    - Add events_fn Lambda with EVENT_CONFIG_TABLE_NAME env var
    - Grant read_write on Event_Config_Table
    - Add POST /events and GET /events API routes with CORS
    - _Requirements: 6.3, 6.6_
  - [x] 16.3 Write unit tests for events handler
    - Test POST creates event with UUID and returns it
    - Test GET lists all events
    - Test POST with missing event_name returns 400

- [x] 17. Multi-tenancy: Update existing handlers for event_id scoping
  - [x] 17.1 Update `backend/handlers/signup_handler.py`
    - Extract event_id from request body, return 400 if missing
    - Use composite key {event_id, email} for duplicate check and put_item
    - _Requirements: 7.6_
  - [x] 17.2 Update `backend/handlers/get_signups_handler.py`
    - Extract event_id from query params, return 400 if missing
    - Replace scan() with query(KeyConditionExpression=Key("event_id").eq(event_id))
    - _Requirements: 7.7_
  - [x] 17.3 Update `backend/handlers/match_handler.py`
    - Extract event_id from request body, return 400 if missing
    - Query signups by event_id, store matches with event_id PK, clear only that event's matches before re-matching
    - Update event status to "matched" in Event_Config_Table after successful matching
    - _Requirements: 7.8_
  - [x] 17.4 Update `backend/handlers/get_results_handler.py`
    - Extract event_id from query params, return 400 if missing
    - Replace scan() with query by event_id
    - _Requirements: 7.9_
  - [x] 17.5 Update `backend/handlers/export_matches_handler.py`
    - Extract event_id from query params, return 400 if missing
    - Replace scan() with query by event_id, get event name from Event_Config_Table by event_id
    - _Requirements: 7.10_
  - [x] 17.6 Update `backend/handlers/reset_handler.py`
    - Extract event_id from request body, return 400 if missing
    - Query and delete only that event's signups and matches (using event_id PK)
    - _Requirements: 7.11_
  - [x] 17.7 Update `backend/handlers/event_config_handler.py`
    - GET: extract event_id from query params, return config for that event
    - PUT: extract event_id from body, update config for that event
    - Return 400 if event_id missing
    - _Requirements: 7.5_

- [x] 18. Checkpoint - Verify multi-tenancy backend
  - Run all handler tests, ensure all pass with new composite key schemas.

- [x] 19. Multi-tenancy: Update frontend
  - [x] 19.1 Update `frontend/admin.html` and `frontend/admin.js`
    - Fetch GET /events to list all active events with status
    - "Create Event" button calls POST /events, refreshes list
    - Each event card shows status (signups open, matched) and links to signup/match/results pages with event_id
    - Event detail view shows signup count, match count, and contextual action buttons
    - _Requirements: 7.12, 7.13_
  - [x] 19.2 Update `frontend/signup.html` and `frontend/signup.js`
    - Read event_id from URL param (signup.html?event_id=abc123)
    - Include event_id in POST /signup body
    - Fetch event name from GET /event-config?event_id=X for banner
    - Show error if no event_id in URL
    - On load, check GET /results?event_id=X; if matches exist, hide form and show thank-you message with link to contact Anda
    - _Requirements: 7.14, 7.15, 16.1, 16.2, 16.3, 16.4_
  - [x] 19.3 Update `frontend/match.html` and `frontend/match.js`
    - Read event_id from URL param
    - Include event_id in GET /signups and POST /match calls
    - _Requirements: 7.16_
  - [x] 19.4 Update `frontend/results.html` and `frontend/results.js`
    - Read event_id from URL param
    - Include event_id in GET /results and GET /export-matches calls
    - _Requirements: 7.16_

- [x] 20. Multi-tenancy: Update all tests
  - [x] 20.1 Update all test helpers to create tables with new composite key schemas
  - [x] 20.2 Update all test data insertion helpers to include event_id
  - [x] 20.3 Update all handler test calls to include event_id in request body or query params
  - [x] 20.4 Write integration test for multi-event isolation (two events don't see each other's data)
    - Test signups are isolated between events
    - Test results and export are isolated between events
    - Test reset only clears target event data
    - _Requirements: 7.1, 7.2, 7.3_

- [x] 21. Final checkpoint - Multi-tenancy
  - Run full test suite, ensure all pass.

- [x] 22. HTTPS and Custom Domain
  - [x] 22.1 Update CDK stack for CloudFront + ACM
    - Add ACM certificate for `coffee.pucci.ai` with DNS validation
    - Add CloudFront distribution with S3 OAC origin, HTTPS redirect, custom domain, and error responses
    - Make S3 bucket private (remove public access and website hosting config)
    - Update BucketDeployment to invalidate CloudFront cache on deploy
    - Add stack outputs: CloudFrontDomain, CertificateArn, updated WebsiteUrl
    - Add `domain_name` parameter to stack constructor (default: `coffee.pucci.ai`)
    - _Requirements: 11.1, 11.2, 11.3, 11.4, 11.5, 11.6, 11.7, 11.8, 11.9, 11.10_
  - [ ] 22.2 Deploy and configure DNS at Infomaniak
    - Run `cdk deploy`, retrieve ACM validation CNAME from AWS Console
    - Add ACM validation CNAME in Infomaniak DNS for `pucci.ai`
    - Wait for certificate validation
    - Add CNAME `coffee` → CloudFront distribution domain in Infomaniak DNS
    - Verify `https://coffee.pucci.ai` serves the frontend
    - _Requirements: 11.7, 11.9_

- [x] 23. Match page state detection
  - [x] 23.1 Update `frontend/match.js` to detect existing matches on load
    - On init, fetch GET /results?event_id=X before showing signup grid
    - If matches exist, render them directly and show disabled "Matched ✓" button
    - If no matches, fall through to normal signup loading flow
    - _Requirements: 8.1, 8.2, 8.3_

- [x] 24. Navigation event picker
  - [x] 24.1 Create `frontend/nav.js` shared event picker script
    - Intercept Match and Results nav link clicks when no event_id is active
    - Fetch GET /events and show dropdown with event name, status icon, and creation date
    - Navigate to target page with ?event_id=X on selection
    - Close dropdown on outside click
    - Skip picker if already on page with active event_id
    - _Requirements: 9.1, 9.2, 9.3, 9.4, 9.5, 9.6_
  - [x] 24.2 Add nav.js to admin.html, match.html, and results.html
  - [x] 24.3 Add dropdown CSS styles to styles.css

- [x] 25. Email consent checkbox on signup form
  - [x] 25.1 Add consent checkbox to `frontend/signup.html`
    - Checkbox with French consent message before submit button
    - Error div for validation message
    - _Requirements: 10.1_
  - [x] 25.2 Add consent validation to `frontend/signup.js`
    - Add consentCheckbox and consentError DOM references
    - Add validateConsent() function returning French error message
    - Block form submission if checkbox unchecked
    - Clear consent error in clearAllErrors()
    - _Requirements: 10.2, 10.3_
  - [x] 25.3 Add consent checkbox CSS to styles.css

## Notes

- Tasks marked with `*` are optional and can be skipped for faster MVP
- Each task references specific requirements for traceability
- Property tests use `hypothesis` with minimum 100 examples per test
- All DynamoDB interactions in tests use `moto` for mocking
- Checkpoints ensure incremental validation between major phases
- Python backend follows PEP8, type hints, Black formatting, Google-style docstrings
- Frontend uses vanilla HTML/CSS/JS with 2-space indentation and camelCase naming
- All new Lambda handlers follow existing patterns: aws_lambda_powertools Logger, _build_response helper, CORS headers, try/except ClientError
