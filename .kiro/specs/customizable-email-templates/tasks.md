# Implementation Plan: Customizable Email Templates

## Overview

Add per-event customizable email templates to the Coffee Chat Matcher. New Pydantic model, template rendering function, updates to event-config and match handlers, and a Template Editor UI on the admin page. No new tables, Lambdas, or CDK changes.

## Tasks

- [x] 1. Backend: EmailTemplate model, render_template(), and email service update
  - [x] 1.1 Add `EmailTemplate` model, `DEFAULT_EMAIL_TEMPLATE` constant, `render_template()`, and update `send_match_emails()`
    - Add `DEFAULT_EMAIL_TEMPLATE` dict and `EmailTemplate(BaseModel)` with validated `subject` (≤200 chars) and `body` (≤5000 chars) to `backend/models.py`
    - Add `_SafeFormatDict` and `render_template()` to `backend/email_service.py` for placeholder substitution
    - Add `email_template: dict[str, str] | None = None` param to `send_match_emails()`; use `render_template()` with the provided or default template
    - Keep `_build_email_body()` for backward compat, delegate to `render_template()` internally
    - _Requirements: 1.3, 1.4, 1.5, 3.1, 3.2, 3.3, 3.5, 4.1, 4.2, 4.3, 6.1, 6.2, 6.3, 6.4_

  - [x] 1.2 Write property tests for EmailTemplate validation and render_template
    - Property 1: Valid subject/body within limits accepted, trimmed values stored
    - Property 2: Invalid subject/body (empty, too long) rejected with ValidationError
    - Property 3: Rendered output contains no unsubstituted placeholders
    - Property 4: Unknown `{placeholder}` tokens preserved verbatim
    - Test file: `tests/test_email_template_properties.py`
    - _Validates: Requirements 3.4, 3.5, 6.1-6.4_

- [x] 2. Backend: Update event_config_handler and match_handler
  - [x] 2.1 Update `event_config_handler.py` GET/PUT and `match_handler.py` for email_template
    - GET: read `email_template` from item, fall back to `DEFAULT_EMAIL_TEMPLATE`, include in response
    - PUT: validate optional `email_template` with `EmailTemplate` model, store if present, preserve if omitted
    - match_handler: extract `email_template` from config item in Step 7, pass to `send_match_emails()`
    - _Requirements: 2.1, 2.2, 2.3, 2.4, 2.5, 2.6, 4.4_

  - [x] 2.2 Write unit tests for handler email_template support
    - Test GET returns default/stored template, PUT stores/rejects/preserves template, match_handler passes template
    - Test file: `tests/test_email_template_handlers.py`
    - _Validates: Requirements 2.1-2.6, 4.4_

- [x] 3. Checkpoint — Verify all backend changes
  - Ensure all tests pass, ask the user if questions arise.

- [x] 4. Frontend: Add Template Editor to admin.js
  - [x] 4.1 Add Template Editor section to `frontend/admin.js`
    - Add `DEFAULT_EMAIL_TEMPLATE` and `SAMPLE_PREVIEW_DATA` constants
    - Add `buildTemplateEditorSection()` with subject input, body textarea, placeholder reference, live preview panel, Save/Reset buttons (all English)
    - Add `loadTemplateEditor(eventId)` to fetch and populate from GET `/event-config`
    - Add `renderTemplatePreview()` called on input events for real-time preview
    - Add `saveTemplate()` with client-side validation (subject ≤200, body ≤5000, non-empty) and PUT `/event-config`
    - Add `resetTemplateToDefault()` to restore defaults
    - Wire into `selectEvent()` after `loadDomainEditor()`
    - _Requirements: 5.1-5.12_

- [x] 5. Final checkpoint — Ensure all tests pass
  - Ensure all tests pass, ask the user if questions arise.

## Notes

- Tasks marked with `*` are optional property/unit tests
- No CDK or infrastructure changes needed
- Frontend follows the existing Domain Editor pattern
- All admin UI text in English
