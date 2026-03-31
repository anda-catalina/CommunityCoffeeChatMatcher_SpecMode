# Implementation Plan: Community Coffee Chat Matcher

## Overview

Incrementally build the Coffee Chat Matcher as a single AWS CDK v2 (Python) stack with Lambda-backed REST API, DynamoDB storage, SES email notifications, and a static S3-hosted frontend. Each task builds on the previous, starting with shared backend modules, then Lambda handlers, CDK infrastructure, and finally the frontend.

## Tasks

- [x] 1. Create shared backend modules and data models
  - [x] 1.1 Create Pydantic data models and constants
    - Create `backend/models.py` with `SignupRequest`, `Attendee`, `MatchPair`, `AvatarData` Pydantic models
    - Define `VALID_DOMAINS` constant list with all 8 interest domains
    - Include field validators for name (1-100 chars), email (max 254 chars), and domains (2-8 from valid list)
    - _Requirements: 1.1, 1.3, 2.1, 2.2, 2.3_

  - [x] 1.2 Implement validation and sanitization module
    - Create `backend/validation.py` with `sanitize_string()` (strip whitespace, remove HTML tags) and `validate_signup()` functions
    - `validate_signup()` should parse input through `SignupRequest` model and return validated data or raise descriptive errors
    - _Requirements: 2.1, 2.2, 2.3, 2.4, 2.5_

  - [x] 1.3 Write property test for signup validation (Property 1)
    - **Property 1: Valid signup acceptance and invalid signup rejection**
    - Generate random signup dicts with hypothesis; verify accept/reject matches the rules (non-empty name ≤100 chars, valid email ≤254 chars, 2-8 valid domains)
    - **Validates: Requirements 1.3, 2.1, 2.2, 2.3, 2.5**

  - [ ]* 1.4 Write property test for sanitization idempotence (Property 2)
    - **Property 2: Sanitization idempotence**
    - Generate random strings with hypothesis; verify `sanitize_string` applied twice equals applied once, and output has no leading/trailing whitespace or HTML tags
    - **Validates: Requirements 2.4**

  - [x] 1.5 Implement avatar utility module
    - Create `backend/avatar.py` with `get_initials(name)` returning 1-2 uppercase chars, `name_to_color(name)` returning a 7-char hex color string, and `DOMAIN_EMOJI_MAP` dict
    - _Requirements: 4.2, 4.3_

  - [x] 1.6 Write property test for avatar determinism (Property 5)
    - **Property 5: Avatar determinism and correctness**
    - Generate random names with hypothesis; verify `get_initials` returns 1-2 uppercase chars, `name_to_color` returns valid hex color, and both are deterministic across calls
    - **Validates: Requirements 4.2**

  - [x] 1.7 Implement matching algorithm module
    - Create `backend/matcher.py` with `match_attendees(attendees, organizer)` function
    - Implement greedy shared-domain matching: build similarity scores, sort descending, greedily assign pairs, randomly pair remainders, wildcard organizer for odd count
    - _Requirements: 5.1, 5.2, 5.3, 5.4_

  - [x] 1.8 Write property test for matching completeness (Property 6)
    - **Property 6: Matching completeness invariant**
    - Generate random attendee lists (even/odd sizes) with hypothesis; verify every attendee appears in exactly one pair and pair count equals `len/2` (even) or `(len+1)/2` (odd with organizer)
    - **Validates: Requirements 5.3, 5.4**

  - [x] 1.9 Write property test for matching shared-domain preference (Property 7)
    - **Property 7: Matching shared-domain preference**
    - Generate attendee lists with known shared domains; verify shared-domain pairs are preferred over random pairing
    - **Validates: Requirements 5.1, 5.2**

  - [x] 1.10 Implement email service module
    - Create `backend/email_service.py` with `send_match_emails(matches, attendees_map)` using boto3 SES client
    - Include error handling: log failures with attendee identifier and error details, do not raise on individual send failures
    - Use environment variable for sender email address
    - _Requirements: 8.1, 8.2, 8.3_

  - [x] 1.11 Write property test for email notification completeness (Property 10)
    - **Property 10: Email notification completeness and content**
    - Generate match pairs with hypothesis; verify email count = 2× pairs and each email contains partner's name, email, and shared domains
    - **Validates: Requirements 8.1, 8.2**

  - [x] 1.12 Write property test for email failure logging (Property 11)
    - **Property 11: Email failure logging**
    - Simulate SES failures; verify log entries match failure count with correct attendee identifiers and error details
    - **Validates: Requirements 8.3**

- [x] 2. Checkpoint - Verify shared modules
  - Ensure all tests pass, ask the user if questions arise.

- [x] 3. Implement Lambda handlers
  - [x] 3.1 Implement signup_handler Lambda
    - Create `backend/handlers/signup_handler.py` with `handler(event, context)` function
    - Parse JSON body, validate via `validate_signup()`, check duplicate email via DynamoDB `GetItem`, store with `PutItem`, return 201/400/409
    - Include top-level try/except returning 500 with logged traceback
    - Add CORS headers to all responses
    - _Requirements: 1.6, 2.5, 3.1_

  - [x] 3.2 Write property test for signup persistence round-trip (Property 3)
    - **Property 3: Signup persistence round-trip**
    - Use moto to mock DynamoDB; generate valid signups, store and retrieve, verify round-trip consistency of attendee_id, name, and domains
    - **Validates: Requirements 1.6, 4.1**

  - [x] 3.3 Write property test for duplicate email prevention (Property 4)
    - **Property 4: Duplicate email prevention**
    - Use moto to mock DynamoDB; insert attendee, re-insert same email, verify 409 rejection and attendee count unchanged
    - **Validates: Requirements 3.1**

  - [x] 3.4 Implement get_signups_handler Lambda
    - Create `backend/handlers/get_signups_handler.py` with `handler(event, context)` function
    - Scan Signup_Table, return attendee list with attendee_id, name, and domains (exclude email for privacy)
    - Add CORS headers and error handling
    - _Requirements: 4.1, 7.2_

  - [x] 3.5 Implement match_handler Lambda
    - Create `backend/handlers/match_handler.py` with `handler(event, context)` function
    - Fetch all attendees from Signup_Table, run `match_attendees()`, store results in Match_Table via `BatchWriteItem`, trigger `send_match_emails()`, return match results with avatar data
    - Add CORS headers and error handling (return 400 if fewer than 2 attendees)
    - _Requirements: 5.1, 5.2, 5.3, 5.4, 5.5, 8.1_

  - [ ]* 3.6 Write property test for match persistence round-trip (Property 8)
    - **Property 8: Match persistence round-trip**
    - Use moto to mock DynamoDB; generate match pairs, store and retrieve, verify round-trip of match_ids, attendee pairs, and shared domains
    - **Validates: Requirements 5.5, 7.1**

  - [x] 3.7 Implement get_results_handler Lambda
    - Create `backend/handlers/get_results_handler.py` with `handler(event, context)` function
    - Scan Match_Table, look up attendee names from Signup_Table to generate avatar data (initials, color, domains), return anonymized results (no names or emails)
    - Add CORS headers and error handling
    - _Requirements: 7.1, 7.2, 7.3_

  - [x] 3.8 Write property test for results PII exclusion (Property 9)
    - **Property 9: Results page excludes PII**
    - Generate match results with hypothesis; verify response contains only attendee_id, initials, color, and domains — never name or email
    - **Validates: Requirements 7.2**

- [x] 4. Checkpoint - Verify Lambda handlers
  - Ensure all tests pass, ask the user if questions arise.

- [x] 5. Create CDK infrastructure stack
  - [x] 5.1 Implement CDK stack with all resources
    - Create `infrastructure/coffee_chat_stack.py` with `CoffeeChatStack` class
    - Provision: Signup_Table (PK: email), Match_Table (PK: match_id) with `RemovalPolicy.DESTROY`
    - Provision: 4 Lambda functions (Python runtime) with environment variables for table names and SES sender
    - Provision: API Gateway REST API with POST /signup, GET /signups, POST /match, GET /results and CORS enabled
    - Provision: S3 bucket with `auto_delete_objects=True` and `RemovalPolicy.DESTROY` for frontend hosting
    - Grant appropriate IAM permissions (DynamoDB read/write, SES send)
    - Add `CfnOutput` for API URL and S3 website URL
    - _Requirements: 9.1, 9.2, 9.3, 9.4, 9.5, 9.6_

  - [x] 5.2 Create CDK app entry point
    - Create `app.py` with CDK app instantiation and stack
    - Create `cdk.json` with app command configuration
    - _Requirements: 9.1_

  - [ ]* 5.3 Write CDK assertion tests
    - Test resource counts (4 Lambdas, 2 DynamoDB tables, 1 S3 bucket, 1 REST API)
    - Test RemovalPolicy.DESTROY on tables and bucket
    - Test CfnOutput existence for API URL and website URL
    - _Requirements: 9.1, 9.2, 9.3, 9.4, 9.5_

- [x] 6. Checkpoint - Verify CDK stack
  - Ensure all tests pass, ask the user if questions arise.

- [x] 7. Build static frontend
  - [x] 7.1 Create signup page
    - Create `frontend/signup.html` with responsive form layout (320px-1440px)
    - Create `frontend/signup.js` with form handling: tappable domain chips (min 44×44px tap targets), client-side validation (name, email, min 2 domains), API POST /signup call, confirmation/error display
    - Single-column layout on screens narrower than 600px
    - Handle 400 (validation error) and 409 (duplicate email) responses with user-friendly messages
    - _Requirements: 1.1, 1.2, 1.3, 1.4, 1.5, 1.7, 3.2, 10.1, 10.2, 10.3_

  - [x] 7.2 Create admin page
    - Create `frontend/admin.html` and `frontend/admin.js`
    - Fetch GET /signups and render attendees as avatar pictograms (colored circle with initials + domain emojis below)
    - Add "Match" button that triggers POST /match (disable after click to prevent duplicates)
    - Implement match animation: floating avatar pool → staggered pair reveal with coffee cup icon between pairs
    - Add navigation to results page after animation completes
    - _Requirements: 4.1, 4.2, 4.3, 4.4, 6.1, 6.2, 6.3, 6.4_

  - [x] 7.3 Create results page
    - Create `frontend/results.html` and `frontend/results.js`
    - Fetch GET /results and display match pairs as avatar pictograms only (colored circles with initials + domain emojis)
    - No names or emails displayed
    - _Requirements: 7.1, 7.2, 7.3_

  - [x] 7.4 Create shared styles
    - Create `frontend/styles.css` with responsive styles, CSS custom properties for theming, media queries for mobile breakpoints (600px)
    - Ensure minimum 44×44px tap targets for interactive elements
    - _Requirements: 10.1, 10.2, 10.3_

- [x] 8. Integration wiring and final verification
  - [x] 8.1 Wire frontend to API and configure deployment
    - Add API base URL configuration in frontend JS (read from environment or config)
    - Ensure all frontend files reference shared styles.css
    - Verify CORS headers work end-to-end between S3 origin and API Gateway
    - _Requirements: 9.1, 9.4, 9.5_

  - [x] 8.2 Write integration tests for critical paths
    - Test full signup flow: POST /signup → GET /signups includes new attendee
    - Test full match flow: POST /match → GET /results returns anonymized pairs
    - Test duplicate prevention: POST /signup twice with same email → 409
    - Use moto for AWS service mocking
    - _Requirements: 1.6, 3.1, 5.4, 7.2_

- [x] 9. Final checkpoint - Ensure all tests pass
  - Ensure all tests pass, ask the user if questions arise.

- [x] 10. AWS Summit Paris customizations
  - [x] 10.1 Update email service to send French emails with event context
    - Update `backend/email_service.py` to send match notification emails in French
    - Include mention that the attendee signed up during the AWS Summit Paris
    - Include partner's name, email, and shared domains in French
    - _Requirements: 8.1, 8.2, 8.3_

  - [x] 10.2 Update signup confirmation message with session details
    - Update `frontend/signup.js` confirmation message to include: session DEV212, "Des cartes perforées à l'IA : la nouvelle posture des développeurs", Developer Community Zone, 14h
    - _Requirements: 1.7_

  - [x] 10.3 Add toggleable event banner to signup page
    - Add `SHOW_EVENT_BANNER` flag to `frontend/config.js` (default: `true`)
    - Add event banner HTML to `frontend/signup.html` with "AWS Summit Paris — Coffee Chat Matcher" branding
    - Add banner styles to `frontend/styles.css`
    - Banner visibility controlled by the config flag in `frontend/signup.js`
    - _Requirements: 12.1, 12.2, 12.3_

- [ ] 11. Checkpoint - Verify AWS Summit customizations
  - Ensure all tests pass, ask the user if questions arise.

## Notes

- Tasks marked with `*` are optional and can be skipped for faster MVP
- Each task references specific requirements for traceability
- Property tests use `hypothesis` with minimum 100 examples per test
- All DynamoDB interactions in tests use `moto` for mocking
- Checkpoints ensure incremental validation between major phases
- Python backend follows PEP8, type hints, Black formatting, Google-style docstrings
- Frontend uses vanilla HTML/CSS/JS with 2-space indentation and camelCase naming
