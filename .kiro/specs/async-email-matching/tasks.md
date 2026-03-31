# Implementation Plan: Async Email Matching Bugfix

## Overview

Fix the `match_handler` 504 timeout for large events by splitting email sending into an async `email_sender` Lambda. Add DynamoDB query pagination to `reset_handler`, and frontend 504/502 fallback polling in `triggerMatch()`.

## Tasks

- [x] 1. Write bug condition exploration test
  - **Property 1: Bug Condition** - Synchronous Email Sending Blocks match_handler
  - **CRITICAL**: This test MUST FAIL on unfixed code — failure confirms the bug exists
  - **DO NOT attempt to fix the test or the code when it fails**
  - **NOTE**: This test encodes the expected behavior — it will validate the fix when it passes after implementation
  - **GOAL**: Surface counterexamples that demonstrate the bug exists
  - **Scoped PBT Approach**: Generate attendee lists of size 2–300 using hypothesis; for lists where `isBugCondition(attendees)` is true (≥100 attendees), assert that `send_match_emails` is NOT called directly within the handler and that `lambda_client.invoke` IS called with `InvocationType='Event'`
  - Mock DynamoDB (moto), SES, and `boto3.client('lambda')` — call `match_handler.handler()` with a valid event body
  - Assert `response.statusCode == 200` and `response.body.matches` is non-empty
  - Assert `send_match_emails` was NOT called inline (patch it and check `call_count == 0`)
  - Assert `lambda_client.invoke` was called with `InvocationType='Event'` and payload containing matches + attendees_map
  - Run test on UNFIXED code
  - **EXPECTED OUTCOME**: Test FAILS (send_match_emails IS called synchronously, lambda invoke IS NOT called — confirms the bug)
  - Document counterexamples found (e.g., "200 attendees: send_match_emails called inline, no async invoke")
  - Mark task complete when test is written, run, and failure is documented
  - Test file: `tests/test_async_email_bug_condition.py`
  - Use `@settings(max_examples=100)`
  - _Requirements: 1.1, 1.2, 2.1, 2.2_

- [x] 2. Write preservation property tests (BEFORE implementing fix)
  - **Property 2: Preservation** - Match Results and Error Responses Unchanged
  - **IMPORTANT**: Follow observation-first methodology
  - Observe on UNFIXED code: for any attendee list (2–50), `match_handler` returns 200 with match pairs containing correct structure (`match_id`, `attendee_1`, `attendee_2`, `shared_domains`)
  - Observe on UNFIXED code: for invalid inputs (missing event_id, <2 attendees), handler returns 400 with expected error messages
  - Observe on UNFIXED code: event status is updated to "matched" in Event_Config_Table after successful matching
  - Write property-based test: for all attendee lists of size 2–50, the handler returns 200 with `len(matches) == ceil(len(attendees) / 2)` and each match has the expected keys
  - Write property-based test: for invalid inputs, the handler returns the same 400 error responses
  - Verify tests PASS on UNFIXED code
  - **EXPECTED OUTCOME**: Tests PASS (confirms baseline behavior to preserve)
  - Mark task complete when tests are written, run, and passing on unfixed code
  - Test file: `tests/test_async_email_preservation.py`
  - Use `@settings(max_examples=100)`
  - _Requirements: 3.1, 3.2, 3.4, 3.5_


- [x] 3. Backend: Create email_sender_handler and update match_handler
  - [x] 3.1 Create `backend/handlers/email_sender_handler.py`
    - New Lambda handler that receives async invocation payload (matches, attendees_map, event_name, email_template)
    - Deserialize match dicts into `MatchPair` objects and attendee dicts into `Attendee` objects using Pydantic
    - Call existing `send_match_emails()` with reconstructed data
    - Use `aws_lambda_powertools.Logger` with service name `email_sender_handler`
    - Wrap in try/except with `ClientError` handling; log masked emails only
    - Handle malformed payloads gracefully (log error, return without crashing)
    - _Bug_Condition: isBugCondition(input) where estimated_email_time + overhead > 29s_
    - _Expected_Behavior: email_sender receives payload and calls send_match_emails() independently_
    - _Preservation: send_match_emails() called with identical parameters as before_
    - _Requirements: 2.3, 3.2_

  - [x] 3.2 Update `backend/handlers/match_handler.py` to invoke email_sender async
    - Remove direct `send_match_emails()` call (Step 8)
    - Add `EMAIL_SENDER_FUNCTION_NAME` env var read
    - After successful DynamoDB writes + event status update, invoke email_sender Lambda via `boto3.client('lambda').invoke(FunctionName=..., InvocationType='Event', Payload=json.dumps({matches, attendees_map, event_name, email_template}))`
    - Serialize `MatchPair` and `Attendee` objects to dicts for the payload
    - Wrap async invocation in try/except — log warning on failure but still return match results (best-effort emails)
    - Do NOT invoke email_sender if matching/DynamoDB steps fail
    - _Bug_Condition: isBugCondition(input) where send_match_emails blocks handler_
    - _Expected_Behavior: handler returns 200 before emails are sent; lambda invoke is async_
    - _Preservation: match results response body identical; error responses unchanged_
    - _Requirements: 2.1, 2.2, 3.1, 3.5_

  - [x] 3.3 Verify bug condition exploration test now passes
    - **Property 1: Expected Behavior** - Async Email Invocation
    - **IMPORTANT**: Re-run the SAME test from task 1 — do NOT write a new test
    - The test from task 1 encodes the expected behavior (no inline send_match_emails, async lambda invoke)
    - When this test passes, it confirms the expected behavior is satisfied
    - Run bug condition exploration test from step 1
    - **EXPECTED OUTCOME**: Test PASSES (confirms bug is fixed)
    - _Requirements: 2.1, 2.2_

  - [x] 3.4 Verify preservation tests still pass
    - **Property 2: Preservation** - Match Results and Error Responses Unchanged
    - **IMPORTANT**: Re-run the SAME tests from task 2 — do NOT write new tests
    - Run preservation property tests from step 2
    - **EXPECTED OUTCOME**: Tests PASS (confirms no regressions)
    - Confirm all tests still pass after fix (no regressions)

  - [x] 3.5 Write unit tests for email_sender_handler
    - Test correct deserialization of payload into MatchPair/Attendee objects
    - Test `send_match_emails()` called with correct parameters
    - Test malformed payload handling (missing keys, invalid types) — logs error, no crash
    - Test `ClientError` from SES is caught and logged
    - Test file: `tests/test_email_sender_handler.py`
    - _Requirements: 2.3, 3.2_

- [x] 4. Infrastructure and frontend updates
  - [x] 4.1 Update CDK stack for email_sender Lambda
    - Add `email_sender` Lambda with `_create_lambda()` but override timeout to `Duration.minutes(5)` and memory_size 256
    - Grant `ses:SendEmail` and `ses:SendRawEmail` to email_sender Lambda
    - Grant `lambda:InvokeFunction` on email_sender to match_handler Lambda
    - Pass `EMAIL_SENDER_FUNCTION_NAME` env var to match_handler
    - Pass `SENDER_EMAIL` env var to email_sender Lambda
    - _Requirements: 2.1, 2.3_

  - [x] 4.2 Add pagination to `reset_handler.py` DynamoDB queries
    - Replace single `table.query()` calls with a loop handling `LastEvaluatedKey` for both `signup_table` and `match_table`
    - Apply pagination to both `should_archive=True` and `should_archive=False` code paths
    - Write unit test: mock DynamoDB to return paginated results (with `LastEvaluatedKey`), verify all items across pages are processed
    - Test file: `tests/test_reset_pagination.py`
    - _Requirements: 2.4_

  - [x] 4.3 Add frontend 504/502 fallback polling in `triggerMatch()`
    - In `frontend/match.js`, update `triggerMatch()` catch/error handling
    - If HTTP status is 502 or 504, poll `GET /results?event_id=X` up to 3 times with 2-second intervals
    - If polling finds matches, proceed with animation as if POST succeeded
    - If polling finds no matches after retries, show error message
    - _Requirements: 2.5, 3.4_

- [x] 5. Checkpoint — Ensure all tests pass
  - Run all tests: `pytest tests/ -v` (using venv_linux)
  - Verify bug condition test (task 1) passes on fixed code
  - Verify preservation tests (task 2) pass on fixed code
  - Verify email_sender_handler unit tests pass
  - Verify reset pagination tests pass
  - Ensure no regressions in existing test suite
  - Ask the user if questions arise

## Notes

- Property-based tests use `hypothesis` with `@settings(max_examples=100)`
- All Lambdas follow team standards: explicit timeout, memory_size, structured logging, ClientError handling
- The email_sender Lambda gets a 5-minute timeout (not the standard 30s) since it runs outside API Gateway
- Frontend fallback polling is best-effort — if matches exist in DynamoDB, the user sees them despite the 504
