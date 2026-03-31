# Requirements Document

## Introduction

The Coffee Chat Matcher sends match notification emails to attendees after the matching algorithm runs. Currently, the email subject and body are hardcoded in `backend/email_service.py` using French text with inline string formatting. The subject follows the pattern `"Coffee Chat Matcher @{event_name} — Votre coffee chat"` and the body includes a greeting, match notification, partner details (name, email, shared domains), and a closing message.

This feature makes the email template customizable per event. Organizers can edit the email subject and body templates from the admin page, using placeholder variables (`{recipient_name}`, `{partner_name}`, `{partner_email}`, `{shared_domains}`, `{event_name}`) for dynamic content. Templates are stored in the existing `Event_Config_Table` alongside other event configuration. When no custom template is configured, the system uses the current hardcoded French template as the default. The admin page gains a Template Editor section (similar to the existing Domain Editor) with a live preview, placeholder reference, and reset-to-defaults functionality.

## Glossary

- **Email_Template**: A pair of subject and body text strings containing placeholder variables that are rendered into a final email by substituting dynamic values for each recipient.
- **Placeholder_Variable**: A named token in the format `{variable_name}` within an Email_Template that is replaced with actual data at send time. Supported variables: `{recipient_name}`, `{partner_name}`, `{partner_email}`, `{shared_domains}`, `{event_name}`.
- **Default_Template**: The current hardcoded French email template used as a fallback when no custom Email_Template is configured for an event.
- **Template_Editor**: A UI component on the Admin_Page that allows the Organizer to edit the email subject and body templates, preview rendered output, and save or reset templates.
- **Template_Renderer**: The backend component that takes an Email_Template and a set of placeholder values and produces the final email subject and body text by substituting all Placeholder_Variables.
- **Event_Config_Table**: The existing DynamoDB table (PK: event_id) that stores per-event configuration including event_name, status, domains, and now the Email_Template.
- **Email_Service**: The backend module (`backend/email_service.py`) responsible for building and sending match notification emails via Amazon SES.
- **Admin_Page**: The passphrase-protected web page (`frontend/admin.html`, `frontend/admin.js`) where the Organizer manages events.
- **Organizer**: The conference administrator who operates the Admin_Page.
- **Match_Handler**: The backend Lambda handler (`backend/handlers/match_handler.py`) that triggers matching and calls the Email_Service.

## Requirements

### Requirement 1: Store Email Template in Event Configuration

**User Story:** As an organizer, I want to store a custom email template per event, so that different events can have different match notification emails.

#### Acceptance Criteria

1. THE Event_Config_Table SHALL store an `email_template` attribute for each event record, containing an object with `subject` (string) and `body` (string) fields.
2. WHEN an event has no `email_template` attribute configured, THE system SHALL use the Default_Template for email generation.
3. THE `subject` field of an Email_Template SHALL be a non-empty string of at most 200 characters after trimming whitespace.
4. THE `body` field of an Email_Template SHALL be a non-empty string of at most 5000 characters after trimming whitespace.
5. THE `subject` and `body` fields SHALL support the following Placeholder_Variables: `{recipient_name}`, `{partner_name}`, `{partner_email}`, `{shared_domains}`, `{event_name}`.

### Requirement 2: API Support for Email Template Configuration

**User Story:** As a developer, I want the event-config API endpoints to support reading and writing the email template, so that the frontend can manage and consume per-event templates.

#### Acceptance Criteria

1. THE GET /event-config endpoint SHALL return an `email_template` field in the response containing the event's Email_Template object with `subject` and `body` fields.
2. WHEN the event has no custom `email_template` attribute stored, THE GET /event-config endpoint SHALL return the Default_Template in the `email_template` field.
3. THE PUT /event-config endpoint SHALL accept an optional `email_template` field in the request body containing an object with `subject` and `body` fields.
4. WHEN the PUT /event-config endpoint receives an `email_template` field, THE Event_Config_Handler SHALL validate that `subject` is a non-empty string of at most 200 characters and `body` is a non-empty string of at most 5000 characters.
5. IF the PUT /event-config endpoint receives an invalid `email_template`, THEN THE Event_Config_Handler SHALL return HTTP 400 with a descriptive error message.
6. WHEN the PUT /event-config request body does not contain an `email_template` field, THE Event_Config_Handler SHALL preserve the existing `email_template` attribute unchanged.

### Requirement 3: Template Rendering

**User Story:** As a developer, I want a template rendering function that substitutes placeholder variables with actual values, so that the email service can produce personalized emails from templates.

#### Acceptance Criteria

1. THE Template_Renderer SHALL replace all occurrences of `{recipient_name}`, `{partner_name}`, `{partner_email}`, `{shared_domains}`, and `{event_name}` in both subject and body with the corresponding actual values.
2. WHEN the `shared_domains` list is empty, THE Template_Renderer SHALL substitute `{shared_domains}` with the string `"Aucun"`.
3. WHEN the `shared_domains` list contains one or more items, THE Template_Renderer SHALL substitute `{shared_domains}` with a comma-separated string of the domain names.
4. FOR ALL valid Email_Template and placeholder value combinations, rendering the template then parsing the placeholders from the output SHALL produce a string containing no unsubstituted Placeholder_Variables (round-trip completeness).
5. IF a template contains text that resembles a placeholder but is not one of the five supported variables, THEN THE Template_Renderer SHALL leave that text unchanged.

### Requirement 4: Email Service Uses Event Template

**User Story:** As an organizer, I want the match notification emails to use my custom template, so that attendees receive personalized event-specific emails.

#### Acceptance Criteria

1. WHEN sending match notification emails, THE Email_Service SHALL accept an optional Email_Template parameter containing the subject and body templates.
2. WHEN an Email_Template parameter is provided, THE Email_Service SHALL use the Template_Renderer to produce the final subject and body for each recipient.
3. WHEN no Email_Template parameter is provided, THE Email_Service SHALL use the Default_Template.
4. THE Match_Handler SHALL fetch the event's `email_template` from the Event_Config_Table and pass the template to the Email_Service when calling `send_match_emails()`.

### Requirement 5: Admin Template Editor

**User Story:** As an organizer, I want to edit the email template for an event from the admin page, so that I can customize the match notification emails.

#### Acceptance Criteria

1. WHEN the Organizer selects an event for management, THE Admin_Page SHALL display a Template_Editor section below the Domain Editor showing the event's current Email_Template.
2. THE Template_Editor SHALL display an editable text input for the email subject template.
3. THE Template_Editor SHALL display an editable multiline textarea for the email body template.
4. THE Template_Editor SHALL display a reference list of available Placeholder_Variables with descriptions.
5. THE Template_Editor SHALL display a live preview panel showing the rendered email with sample data (sample recipient name, partner name, partner email, shared domains, and event name).
6. WHEN the Organizer modifies the subject or body, THE Template_Editor SHALL update the preview panel in real time.
7. THE Template_Editor SHALL provide a "Reset to Default" button that restores the Default_Template in the editor fields.
8. WHEN the Organizer clicks "Save Template", THE Admin_Page SHALL validate the subject (non-empty, at most 200 characters) and body (non-empty, at most 5000 characters) client-side before sending.
9. IF client-side validation fails, THEN THE Template_Editor SHALL display a validation error message.
10. WHEN the Organizer saves the template, THE Admin_Page SHALL call PUT /event-config with the `email_template` field containing the subject and body.
11. WHEN no custom template has been configured for an event, THE Template_Editor SHALL pre-populate with the Default_Template.
12. ALL Template_Editor labels and buttons SHALL be in English (consistent with the rest of the admin page).

### Requirement 6: Template Validation Model

**User Story:** As a developer, I want a Pydantic model for email template validation, so that invalid templates are rejected consistently on the backend.

#### Acceptance Criteria

1. THE EmailTemplate Pydantic model SHALL validate that `subject` is a non-empty string of at most 200 characters after trimming.
2. THE EmailTemplate Pydantic model SHALL validate that `body` is a non-empty string of at most 5000 characters after trimming.
3. IF the `subject` field is empty or exceeds 200 characters after trimming, THEN THE EmailTemplate model SHALL raise a validation error with a descriptive message.
4. IF the `body` field is empty or exceeds 5000 characters after trimming, THEN THE EmailTemplate model SHALL raise a validation error with a descriptive message.
