# Async Email Matching Bugfix Design

## Overview

The `match_handler` Lambda currently performs matching, DynamoDB writes, and SES email sending synchronously within a single invocation. For events with ≥100 attendees, the sequential email sending (~150ms per SES call × ~N emails) exceeds the API Gateway 29-second hard timeout, returning a 504 to the frontend even though match data was successfully persisted.

The fix splits email sending into a separate `email_sender` Lambda invoked asynchronously via `lambda_client.invoke(InvocationType='Event')`. The `match_handler` returns match results immediately after DynamoDB writes, and the `email_sender` runs independently with a 5-minute timeout. A secondary fix adds DynamoDB query pagination to the `reset_handler` for large record counts, and a frontend fallback that polls `GET /results` on 504/502 errors.

## Glossary

- **Bug_Condition (C)**: The condition where the number of attendees is large enough that synchronous email sending in `match_handler` exceeds the 29-second API Gateway timeout
- **Property (P)**: The `match_handler` returns 200 with match results within the timeout, and emails are sent asynchronously by a separate Lambda
- **Preservation**: Existing match algorithm results, email content/templates, reset behavior for small events, and frontend happy-path animation must remain unchanged
- **match_handler**: The Lambda in `backend/handlers/match_handler.py` that runs matching, stores results, and currently sends emails synchronously
- **email_sender**: The new Lambda that receives match data via async invocation and calls `send_match_emails()`
- **send_match_emails()**: The function in `backend/email_service.py` that iterates match pairs and sends SES emails
- **reset_handler**: The Lambda in `backend/handlers/reset_handler.py` that archives and deletes event data
- **triggerMatch()**: The function in `frontend/match.js` that calls `POST /match` and handles the response

## Bug Details

### Bug Condition

The bug manifests when an organizer triggers `POST /match` for an event with a large number of attendees (≥100). The `match_handler` completes matching and DynamoDB writes successfully, but then blocks on `send_match_emails()` which sends SES emails sequentially. With ~150ms per SES API call and ~N emails (2 per match pair, ~N/2 pairs ≈ N emails), the total handler execution time exceeds the API Gateway 29-second hard timeout.

A secondary condition exists in `reset_handler` where DynamoDB queries do not handle pagination (`LastEvaluatedKey`), which could fail silently or timeout for events with 300+ records exceeding a single query page.

**Formal Specification:**
```
FUNCTION isBugCondition(input)
  INPUT: input of type MatchRequest (event_id, attendee_count)
  OUTPUT: boolean

  email_count ← attendee_count  // ~2 emails per match pair, ~N/2 pairs ≈ N emails
  estimated_email_time_seconds ← email_count × 0.15  // ~150ms per SES send
  overhead_seconds ← 3  // query + match + DynamoDB write overhead
  total_time ← overhead_seconds + estimated_email_time_seconds

  RETURN total_time > 29
END FUNCTION
```

### Examples

- **100 attendees**: ~100 emails × 0.15s = 15s + 3s overhead = 18s → borderline, may succeed or fail depending on SES latency
- **200 attendees**: ~200 emails × 0.15s = 30s + 3s overhead = 33s → exceeds 29s timeout, returns 504
- **300 attendees**: ~300 emails × 0.15s = 45s + 3s overhead = 48s → well over timeout, guaranteed 504
- **10 attendees**: ~10 emails × 0.15s = 1.5s + 3s overhead = 4.5s → works fine, no bug triggered
- **reset_handler with 400 signups + 200 matches**: DynamoDB query returns max 1MB per page; 400 items may require pagination that the current code does not handle

## Expected Behavior

### Preservation Requirements

**Unchanged Behaviors:**
- The matching algorithm (`match_attendees()`) must continue to produce identical match pairs for the same input
- Mouse/UI interactions on the match page must continue to work (match button, animation, results display)
- Email content must remain identical — same templates, same `send_match_emails()` function, same event name and attendee data
- `reset_handler` must continue to archive matches to `Match_History_Table` and clear `Signup_Table`/`Match_Table` for small events
- `GET /results` endpoint must continue to return anonymized match results
- Event status must still be updated to "matched" in `Event_Config_Table`
- Error responses (400 for missing event_id, 400 for <2 attendees) must remain unchanged

**Scope:**
All inputs that do NOT involve the email-sending step or large-record pagination should be completely unaffected by this fix. This includes:
- The matching algorithm logic
- DynamoDB read/write operations for match storage
- Frontend rendering of match results from a successful 200 response
- All other Lambda handlers (signup, get_signups, get_results, export_matches, history, event_config, events)

## Hypothesized Root Cause

Based on the code analysis, the root causes are:

1. **Synchronous Email Sending in match_handler**: In `match_handler.py` Step 8, `send_match_emails()` is called directly within the handler. This function iterates all match pairs, sending 2 SES emails per pair sequentially. For N attendees, this takes ~N × 0.15s, which exceeds 29s for N ≥ ~175. The handler cannot return the HTTP response until all emails are sent.

2. **No Pagination in reset_handler Queries**: In `reset_handler.py`, the `signup_table.query()` and `match_table.query()` calls do not handle `LastEvaluatedKey`. DynamoDB returns at most 1MB per query page. For events with 300+ records with large domain lists, a single page may not contain all items, causing silent data loss during deletion.

3. **No Frontend Error Recovery**: In `frontend/match.js`, the `triggerMatch()` function's catch block shows a generic error message on any failure (including 504/502). It does not check whether matches were actually persisted to DynamoDB before the timeout occurred.

4. **match_handler Lambda Timeout**: The CDK stack sets all Lambdas to 30-second timeout via `_create_lambda()`. The match_handler needs this for the API Gateway integration, but the email_sender Lambda needs a longer timeout (5 minutes) since it runs independently.

## Correctness Properties

Property 1: Bug Condition - Async Email Invocation

_For any_ match request where the bug condition holds (≥100 attendees), the fixed `match_handler` SHALL return HTTP 200 with match results without calling `send_match_emails()` directly, and SHALL invoke the `email_sender` Lambda asynchronously via `lambda_client.invoke(InvocationType='Event')` with the match data payload.

**Validates: Requirements 2.1, 2.2**

Property 2: Preservation - Match Results Identical

_For any_ match request (regardless of attendee count), the fixed `match_handler` SHALL produce the same match pairs in the response body as the original handler, preserving the matching algorithm output, DynamoDB storage, and response structure.

**Validates: Requirements 3.1, 3.2, 3.4**

Property 3: Email Sender - Complete Email Delivery

_For any_ async invocation of the `email_sender` Lambda with a valid payload containing matches and attendee data, the Lambda SHALL call `send_match_emails()` with the same parameters (matches, attendees_map, event_name, email_template) and complete within its 5-minute timeout.

**Validates: Requirements 2.3, 3.2**

Property 4: Preservation - Error Handling Without Email Invocation

_For any_ match request that fails during the matching algorithm or DynamoDB writes (before the email step), the fixed `match_handler` SHALL return the same error response (400 or 500) as the original handler and SHALL NOT invoke the `email_sender` Lambda.

**Validates: Requirements 3.5**

## Fix Implementation

### Changes Required

Assuming our root cause analysis is correct:

**File**: `backend/handlers/match_handler.py`

**Function**: `handler()`

**Specific Changes**:
1. **Remove synchronous email call**: Remove the direct call to `send_match_emails()` (current Step 8) from the handler
2. **Add async Lambda invocation**: After successful DynamoDB writes and before building the response, invoke the `email_sender` Lambda asynchronously using `boto3.client('lambda').invoke(FunctionName=os.environ['EMAIL_SENDER_FUNCTION_NAME'], InvocationType='Event', Payload=json.dumps({...}))`. The payload should include `matches` (serialized), `attendees_map` (serialized), `event_name`, and `email_template`
3. **Add EMAIL_SENDER_FUNCTION_NAME env var**: Read the email sender Lambda function name from environment variables
4. **Wrap async invocation in try/except**: Log a warning if the async invocation fails, but still return the match results (emails are best-effort)

**File**: `backend/handlers/email_sender_handler.py` (new file)

**Function**: `handler(event, context)`

**Specific Changes**:
1. **Create new Lambda handler**: Parse the incoming event payload (matches, attendees_map, event_name, email_template)
2. **Reconstruct Pydantic models**: Deserialize match dicts into `MatchPair` objects and attendee dicts into `Attendee` objects
3. **Call send_match_emails()**: Invoke the existing `send_match_emails()` function with the reconstructed data
4. **Add structured logging**: Use `aws_lambda_powertools.Logger` with service name "email_sender_handler"
5. **Handle errors**: Wrap in try/except with `ClientError` handling per team standards

**File**: `backend/handlers/reset_handler.py`

**Function**: `handler()`

**Specific Changes**:
1. **Add pagination to DynamoDB queries**: Replace single `table.query()` calls with a loop that handles `LastEvaluatedKey` for both `signup_table` and `match_table` queries
2. **Apply pagination to both archive and non-archive paths**: Both the `should_archive=True` and `should_archive=False` code paths need pagination

**File**: `cdk/infrastructure/coffee_chat_stack.py`

**Class**: `CoffeeChatStack`

**Specific Changes**:
1. **Add email_sender Lambda**: Create a new Lambda function with `_create_lambda()` but override timeout to `Duration.minutes(5)` and memory to 256MB
2. **Add IAM permissions**: Grant the email_sender Lambda `ses:SendEmail` and `ses:SendRawEmail` permissions. Grant the match_handler Lambda `lambda:InvokeFunction` on the email_sender Lambda
3. **Pass EMAIL_SENDER_FUNCTION_NAME**: Add the email_sender function name to the match_handler's environment variables
4. **Add SENDER_EMAIL env var**: Pass `ses_sender_email` to the email_sender Lambda's environment

**File**: `frontend/match.js`

**Function**: `triggerMatch()`

**Specific Changes**:
1. **Add 504/502 fallback**: In the catch block (or after checking `response.ok`), if the HTTP status is 502 or 504, poll `GET /results?event_id=X` with a short delay to check if matches were persisted
2. **Implement polling with retry**: Poll up to 3 times with 2-second intervals before showing an error
3. **Display matches from fallback**: If polling finds matches, proceed with the animation as if the POST succeeded

## Testing Strategy

### Validation Approach

The testing strategy follows a two-phase approach: first, surface counterexamples that demonstrate the bug on unfixed code, then verify the fix works correctly and preserves existing behavior.

### Exploratory Bug Condition Checking

**Goal**: Surface counterexamples that demonstrate the bug BEFORE implementing the fix. Confirm or refute the root cause analysis. If we refute, we will need to re-hypothesize.

**Test Plan**: Write tests that mock DynamoDB and SES, create large attendee lists, and measure whether `send_match_emails()` is called synchronously within the handler. Run these tests on the UNFIXED code to observe that email sending blocks the handler response.

**Test Cases**:
1. **Large Event Sync Email Test**: Create 200 attendees, call `match_handler.handler()` with mocked DynamoDB/SES, verify `send_match_emails()` is called inline (will confirm bug on unfixed code)
2. **Reset Pagination Test**: Mock DynamoDB to return paginated results (with `LastEvaluatedKey`), call `reset_handler.handler()`, verify not all items are processed (will confirm pagination bug on unfixed code)
3. **Frontend 504 Handling Test**: Simulate `triggerMatch()` receiving a 504, verify no fallback polling occurs (will confirm frontend bug on unfixed code)

**Expected Counterexamples**:
- `send_match_emails()` is called synchronously, blocking the handler for N × 150ms
- `reset_handler` processes only the first page of DynamoDB results
- Frontend shows generic error on 504 without checking for persisted matches

### Fix Checking

**Goal**: Verify that for all inputs where the bug condition holds, the fixed function produces the expected behavior.

**Pseudocode:**
```
FOR ALL input WHERE isBugCondition(input) DO
  result := match_handler_fixed(input)
  ASSERT result.statusCode = 200
  ASSERT result.body.matches IS NOT EMPTY
  ASSERT send_match_emails NOT called directly
  ASSERT lambda_client.invoke called with InvocationType='Event'
END FOR
```

### Preservation Checking

**Goal**: Verify that for all inputs where the bug condition does NOT hold, the fixed function produces the same result as the original function.

**Pseudocode:**
```
FOR ALL input WHERE NOT isBugCondition(input) DO
  ASSERT match_handler_original(input).body.matches = match_handler_fixed(input).body.matches
  // Match results are identical; only the email delivery mechanism changes
END FOR
```

**Testing Approach**: Property-based testing is recommended for preservation checking because:
- It generates many attendee configurations automatically across the input domain
- It catches edge cases in match result serialization that manual tests might miss
- It provides strong guarantees that the response structure is unchanged for all inputs

**Test Plan**: Observe behavior on UNFIXED code first for match result structure and content, then write property-based tests capturing that the fixed handler produces identical match results.

**Test Cases**:
1. **Match Results Preservation**: For any attendee list (2-50), verify the fixed handler returns the same match pairs as the original handler
2. **Error Response Preservation**: For invalid inputs (missing event_id, <2 attendees), verify the fixed handler returns the same error responses
3. **Event Status Preservation**: Verify the event status is still updated to "matched" in Event_Config_Table after successful matching

### Unit Tests

- Test `match_handler` invokes `email_sender` Lambda asynchronously instead of calling `send_match_emails()` directly
- Test `match_handler` returns 200 with matches before email sending completes
- Test `match_handler` still returns match results if async Lambda invocation fails (best-effort emails)
- Test `match_handler` does NOT invoke `email_sender` when matching fails (DynamoDB error, <2 attendees)
- Test `email_sender_handler` correctly deserializes payload and calls `send_match_emails()`
- Test `email_sender_handler` handles malformed payloads gracefully
- Test `reset_handler` handles paginated DynamoDB query results
- Test `reset_handler` processes all items across multiple pages

### Property-Based Tests

- Generate random attendee lists (2-300) and verify `match_handler` always returns 200 with correct match structure and invokes email_sender async
- Generate random match/attendee payloads and verify `email_sender_handler` calls `send_match_emails()` with reconstructed Pydantic models
- Generate random attendee lists and verify match results from fixed handler are identical to original handler output (preservation)

### Integration Tests

- Test full match flow: POST /match → verify 200 response → verify email_sender Lambda invoked with correct payload
- Test frontend fallback: simulate 504 from POST /match → verify polling GET /results → verify matches displayed
- Test reset flow with large dataset: POST /reset with 300+ mocked records → verify all records archived and deleted
