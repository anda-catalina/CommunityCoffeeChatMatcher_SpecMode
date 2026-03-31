# Bugfix Requirements Document

## Introduction

When an organizer triggers matching for an event with a large number of attendees (e.g. 300), the `match_handler` Lambda times out with an HTTP 504 because it sends all SES notification emails synchronously within the same invocation. The API Gateway 29-second hard timeout is exceeded by the sequential email sending step (~30-60s for 300 emails), even though the matching algorithm and DynamoDB writes complete successfully. The match data is persisted to DynamoDB but the frontend never receives the HTTP response, so the match animation never plays and the user sees an error.

A secondary concern is that the `reset_handler` performs synchronous batch deletes for signups and matches, which could also timeout with 300+ records. Additionally, the frontend has no fallback behavior when it receives a 504/502 from the match endpoint.

## Bug Analysis

### Current Behavior (Defect)

1.1 WHEN the organizer triggers POST /match for an event with a large number of attendees (≥100) THEN the `match_handler` Lambda exceeds the API Gateway 29-second timeout because `send_match_emails()` sends all SES emails sequentially within the same invocation, resulting in an HTTP 504 Gateway Timeout returned to the frontend.

1.2 WHEN the match_handler times out during email sending THEN the frontend never receives the match results response, so the match animation does not play and the user sees a network error, even though match pairs were successfully written to DynamoDB.

1.3 WHEN the organizer triggers POST /reset for an event with 300+ signups and matches THEN the `reset_handler` may approach or exceed the Lambda/API Gateway timeout because it performs synchronous scan-and-batch-delete operations on both Signup_Table and Match_Table within a single invocation.

1.4 WHEN the frontend receives an HTTP 504 or 502 from POST /match THEN it displays a generic error message and does not attempt to recover by checking whether matches were actually created.

### Expected Behavior (Correct)

2.1 WHEN the organizer triggers POST /match for an event with any number of attendees THEN the `match_handler` SHALL complete the matching algorithm and DynamoDB writes, invoke a separate `email_sender` Lambda asynchronously (InvocationType='Event'), and return the match results to the frontend within the API Gateway 29-second timeout — without waiting for emails to be sent.

2.2 WHEN the `match_handler` returns successfully THEN the frontend SHALL receive the match results and play the match animation immediately, while emails are sent in the background by the asynchronous `email_sender` Lambda.

2.3 WHEN the `email_sender` Lambda is invoked asynchronously THEN it SHALL read the match data and attendee details, send all notification emails (respecting SES rate limits), and complete within its own 5-minute timeout independently of the API Gateway request lifecycle.

2.4 WHEN the organizer triggers POST /reset for an event with a large number of records THEN the `reset_handler` SHALL complete the archive and delete operations within the API Gateway timeout, using efficient batch operations that handle 300+ records reliably.

2.5 WHEN the frontend receives an HTTP 504 or 502 from POST /match THEN it SHALL fall back to polling GET /results to check whether matches were created, and display them if found, rather than only showing an error.

### Unchanged Behavior (Regression Prevention)

3.1 WHEN the organizer triggers POST /match for an event with a small number of attendees (<100) THEN the system SHALL CONTINUE TO run the matching algorithm, store match pairs in DynamoDB, and return match results to the frontend as before.

3.2 WHEN match emails are sent (by the new email_sender Lambda) THEN the system SHALL CONTINUE TO use the existing `send_match_emails()` function with the same email templates, event name, and attendee data — producing identical email content.

3.3 WHEN the organizer triggers POST /reset for an event with a small number of records THEN the system SHALL CONTINUE TO archive matches to Match_History_Table and clear Signup_Table and Match_Table as before.

3.4 WHEN the frontend receives a successful 200 response from POST /match THEN the system SHALL CONTINUE TO play the match animation and display match pairs using the response data as before.

3.5 WHEN the `match_handler` encounters an error during the matching algorithm or DynamoDB writes (before email sending) THEN the system SHALL CONTINUE TO return an appropriate error response (400 or 500) without invoking the email_sender Lambda.

---

## Bug Condition

### Bug Condition Function

```pascal
FUNCTION isBugCondition(X)
  INPUT: X of type MatchRequest (event_id, attendees list)
  OUTPUT: boolean

  // The bug triggers when the number of attendees is large enough
  // that sequential email sending exceeds the 29-second API Gateway timeout.
  // With ~0.1-0.2s per SES send, this occurs around 100+ attendees
  // (200+ emails since each match pair sends 2 emails).
  email_count ← COUNT(attendees) // roughly equal to attendee count (2 emails per match pair, ~N/2 pairs = ~N emails)
  estimated_email_time ← email_count × 0.15 // ~150ms per SES send
  total_time ← 1 + 0.1 + 2 + estimated_email_time // query + match + write + emails

  RETURN total_time > 29
END FUNCTION
```

### Property Specification — Fix Checking

```pascal
// Property: Fix Checking — match_handler returns before email timeout
FOR ALL X WHERE isBugCondition(X) DO
  result ← match_handler'(X)
  ASSERT result.statusCode = 200
    AND result.body.matches IS NOT EMPTY
    AND response_time(result) < 29 seconds
    AND email_sender_lambda_invoked_async = TRUE
END FOR
```

### Property Specification — Preservation Checking

```pascal
// Property: Preservation Checking — small events behave identically
FOR ALL X WHERE NOT isBugCondition(X) DO
  ASSERT match_handler(X).body.matches = match_handler'(X).body.matches
  // Match results are identical; only the email delivery mechanism changes
END FOR
```
