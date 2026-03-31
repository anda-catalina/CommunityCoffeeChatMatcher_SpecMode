# Requirements Document

## Introduction

The Coffee Chat Matcher currently uses a hardcoded list of 8 interest domains (Serverless, Conteneurs, AI/ML, Sécurité, DevOps & CI/CD, Données & analytique, Community Building, Développement de carrière) defined as `VALID_DOMAINS` in `backend/models.py` and duplicated in `frontend/signup.js`. These domains are used for signup validation, form rendering, avatar emoji display, and test data generation.

This feature makes the domain list configurable per event. Organizers can define a custom set of interest domains (with optional emoji) when creating or managing an event from the admin page. The signup form dynamically loads the event's domains instead of using the hardcoded list. Backend validation checks attendee domains against the event's configured list rather than the global constant. If no custom domains are configured for an event, the system falls back to the current hardcoded defaults.

Additionally, several UI/UX improvements were made: a premium warm visual theme, French localization of the signup page, an improved auth gate, event deletion and archiving capabilities, and navigation fixes.

## Glossary

- **Interest_Domain**: A topic category that attendees select during signup to indicate their interests (e.g. "Serverless", "AI/ML"). Each domain has a name and an optional emoji for visual display.
- **Domain_List**: An ordered list of Interest_Domains configured for a specific event, stored in the Event_Config_Table alongside the event_name and status.
- **Default_Domain_List**: The current hardcoded list of 8 Interest_Domains used as a fallback when no custom Domain_List is configured for an event.
- **Domain_Editor**: A UI component on the Admin_Page that allows the Organizer to add, remove, and reorder Interest_Domains for an event.
- **Event_Config_Table**: The existing DynamoDB table (PK: event_id) that stores per-event configuration including event_name, status, and now the Domain_List.
- **Signup_Form**: The frontend page where attendees register for an event by selecting Interest_Domains and providing their name and email.
- **Admin_Page**: The passphrase-protected web page where the Organizer manages events, including configuring the Domain_List.
- **Organizer**: The conference administrator who operates the Admin_Page.
- **DOMAIN_EMOJI_MAP**: A mapping from domain name to emoji character, used in the frontend (signup chips, avatar display) and backend (avatar module) for visual representation.
- **Signup_Handler**: The backend Lambda function that validates and stores attendee signup data.
- **Validation_Module**: The backend module (`backend/validation.py`) that validates signup input against the SignupRequest Pydantic model.

## Requirements

### Requirement 1: Store Custom Domains in Event Configuration

**User Story:** As an organizer, I want to store a custom list of interest domains per event, so that different events can have different topic categories for attendees to choose from.

#### Acceptance Criteria

1. THE Event_Config_Table SHALL store a Domain_List attribute for each event record, containing an ordered list of Interest_Domain objects, each with a name (string) and an optional emoji (string).
2. WHEN an event has no Domain_List configured, THE system SHALL use the Default_Domain_List (the current 8 hardcoded domains with their emojis).
3. THE Domain_List SHALL support between 2 and 20 Interest_Domains per event.
4. EACH Interest_Domain name in a Domain_List SHALL be a non-empty string of at most 50 characters after trimming whitespace.
5. EACH Interest_Domain emoji in a Domain_List SHALL be either an empty string or a single emoji character (1-2 Unicode code points).
6. THE Domain_List SHALL NOT contain duplicate Interest_Domain names (case-sensitive comparison).

### Requirement 2: Admin Domain Editor

**User Story:** As an organizer, I want to edit the list of interest domains for an event from the admin page, so that I can customize the topics available for attendee signup.

#### Acceptance Criteria

1. WHEN the Organizer selects an event for management, THE Admin_Page SHALL display a Domain_Editor showing the event's current Domain_List.
2. THE Domain_Editor SHALL allow the Organizer to add a new Interest_Domain by entering a name and an optional emoji.
3. THE Domain_Editor SHALL allow the Organizer to remove an existing Interest_Domain from the list.
4. THE Domain_Editor SHALL allow the Organizer to reorder Interest_Domains in the list.
5. WHEN the Organizer saves the Domain_List, THE Admin_Page SHALL call PUT /event-config with the updated Domain_List.
6. IF the Organizer submits a Domain_List with fewer than 2 or more than 20 domains, THEN THE Admin_Page SHALL display a validation error.
7. IF the Organizer submits a Domain_List with duplicate domain names, THEN THE Admin_Page SHALL display a validation error.
8. WHEN no custom domains have been configured for an event, THE Domain_Editor SHALL pre-populate with the Default_Domain_List.
9. THE Domain_Editor SHALL provide a "Reset to Defaults" button that restores the Default_Domain_List.

### Requirement 3: API Support for Domain Configuration

**User Story:** As a developer, I want the event-config API endpoints to support reading and writing the domain list, so that the frontend can manage and consume per-event domains.

#### Acceptance Criteria

1. THE GET /event-config endpoint SHALL return a `domains` field in the response containing the event's Domain_List (array of objects with `name` and `emoji` fields).
2. WHEN the event has no custom Domain_List configured, THE GET /event-config endpoint SHALL return the Default_Domain_List in the `domains` field.
3. THE PUT /event-config endpoint SHALL accept an optional `domains` field in the request body containing the updated Domain_List.
4. WHEN the PUT /event-config endpoint receives a `domains` field, THE Event_Config_Handler SHALL validate that the list contains 2-20 domains, each with a non-empty name of at most 50 characters, no duplicate names, and optional emoji.
5. IF the PUT /event-config endpoint receives an invalid Domain_List, THEN THE Event_Config_Handler SHALL return HTTP 400 with a descriptive error message.
6. THE GET /event-config endpoint SHALL also return a `domain_names` field containing a flat list of domain name strings (for backward compatibility with validation logic).

### Requirement 4: Dynamic Signup Form Domains

**User Story:** As an attendee, I want the signup form to show the interest domains configured for the event I am signing up for, so that I see relevant topic categories.

#### Acceptance Criteria

1. WHEN the Signup_Form loads, THE Signup_Form SHALL fetch the Domain_List from GET /event-config?event_id=X.
2. THE Signup_Form SHALL render the fetched Domain_List as clickable chips, each displaying the domain emoji (if present) and name.
3. THE Signup_Form SHALL NOT use the hardcoded DOMAINS array; the domain chips SHALL be driven entirely by the API response.
4. IF the GET /event-config request fails, THEN THE Signup_Form SHALL fall back to rendering the Default_Domain_List.
5. WHILE the domain list is loading from the API, THE Signup_Form SHALL display a loading indicator in the domain chips area.

### Requirement 5: Backend Validation Against Event Domains

**User Story:** As a developer, I want the signup validation to check attendee domains against the event's configured domain list, so that attendees can only select domains that are valid for their event.

#### Acceptance Criteria

1. WHEN the Signup_Handler receives a POST /signup request, THE Signup_Handler SHALL fetch the event's Domain_List from the Event_Config_Table.
2. THE Signup_Handler SHALL validate that each submitted domain exists in the event's configured Domain_List (by name).
3. IF the event has no custom Domain_List configured, THEN THE Signup_Handler SHALL validate against the Default_Domain_List.
4. IF any submitted domain is not in the event's Domain_List, THEN THE Signup_Handler SHALL return HTTP 400 with an error message listing the invalid domains.
5. THE Signup_Handler SHALL continue to enforce the existing constraint of 2-8 selected domains per attendee.

### Requirement 6: Emoji Mapping for Display

**User Story:** As an attendee, I want to see emoji icons next to domain names in the signup form and match results, so that the interface is visually engaging.

#### Acceptance Criteria

1. THE Signup_Form SHALL display the emoji from the Domain_List configuration next to each domain chip.
2. WHEN a domain has no configured emoji, THE Signup_Form SHALL display the domain name without an emoji prefix.
3. THE frontend match and results pages SHALL use the event's Domain_List emoji mapping for avatar domain display instead of the hardcoded DOMAIN_EMOJI_MAP.
4. WHEN rendering domain emojis for an event with no custom Domain_List, THE frontend SHALL use the Default_Domain_List emoji mapping.

### Requirement 7: Test Data Generator Update

**User Story:** As an organizer, I want the test data generator to support custom domain lists, so that generated test attendees use the correct domains for the target event.

#### Acceptance Criteria

1. THE Test_Data_Generator SHALL accept an optional `domains` parameter specifying the list of valid domain names to use.
2. WHEN no `domains` parameter is provided, THE Test_Data_Generator SHALL use the Default_Domain_List.
3. THE Test_Data_Generator SHALL assign between 2 and min(8, len(domains)) randomly selected domains from the provided list to each attendee.

### Requirement 8: Visual Theme

**User Story:** As an attendee, I want the application to have a warm, professional visual design so that the experience feels polished and inviting.

#### Acceptance Criteria

1. THE application SHALL use a warm light theme with cream/white backgrounds, earthy brown text, and orange/caramel accents.
2. THE event banner SHALL use a warm orange gradient background with white text.
3. THE domain chips SHALL have a warm selected state with orange background and white text.
4. THE CTA buttons SHALL use a warm brown/orange gradient.
5. THE nav links SHALL be uppercase with bold weight and earthy brown color.

### Requirement 9: Signup Page Localization (French)

**User Story:** As a French-speaking attendee, I want the signup page to be entirely in French so that I can understand all labels and messages.

#### Acceptance Criteria

1. ALL user-facing text on the signup page SHALL be in French (labels, placeholders, error messages, button text, loading indicators).
2. THE HTML `lang` attribute on the signup page SHALL be set to `fr`.
3. THE signup page SHALL NOT display a duplicate "Coffee Chat Matcher" heading — the nav bar title is sufficient.
4. WHEN no event_id is in the URL, THE signup page SHALL display a friendly informational message (not an error) telling the user to contact their event organizer for a signup link.
5. THE event banner SHALL display "Chargement…" as placeholder text until the event name is loaded from the API.
6. WHEN no event_id is present, THE event banner SHALL be hidden entirely.

### Requirement 10: Admin Auth Gate

**User Story:** As an organizer, I want the admin passphrase entry to be a proper masked input field so that my passphrase is not visible to bystanders.

#### Acceptance Criteria

1. THE admin auth gate SHALL display an inline password form overlay instead of a browser `prompt()` dialog.
2. THE passphrase input SHALL be masked (type="password") by default.
3. THE auth form SHALL include a toggle button to show/hide the passphrase text.
4. THE auth form text SHALL be in French ("Accès Admin", "Mot de passe", "Accéder").
5. PAGES requiring auth SHALL hide their content completely (via CSS `visibility: hidden`) until authentication succeeds, preventing any flash of protected content.

### Requirement 11: Event Deletion

**User Story:** As an organizer, I want to delete events from the admin page so that I can remove test or obsolete events.

#### Acceptance Criteria

1. THE Admin_Page SHALL display a "Delete Event" button for each managed event.
2. WHEN the Organizer clicks "Delete Event", THE Admin_Page SHALL show a confirmation modal before proceeding.
3. THE DELETE /events?event_id=X endpoint SHALL remove the event record from Event_Config_Table.
4. AFTER successful deletion, THE Admin_Page SHALL refresh the events list and hide the event detail section.

### Requirement 12: Event Archiving (Separate from Reset)

**User Story:** As an organizer, I want separate "Archive" and "Reset" buttons so that the distinction between archiving data and clearing data is clear.

#### Acceptance Criteria

1. THE Admin_Page SHALL display an "Archive" button (archives data then deletes the event from active list) and a separate "Reset" button (clears signups/matches but keeps the event).
2. THE "Archive" action SHALL first call POST /reset with archive=true, then call DELETE /events to remove the event from the active list.
3. THE "Reset" action SHALL call POST /reset with archive=false, clearing signups and matches without archiving.
4. EACH action SHALL have its own confirmation modal with a clear description of what will happen.
5. ALL admin panel text SHALL be in English.

### Requirement 13: Navigation Improvements

**User Story:** As a user, I want the navigation event picker to work reliably and display event names fully.

#### Acceptance Criteria

1. THE event picker dropdown SHALL have a minimum width of 320px to display event names without excessive truncation.
2. THE Match and Results nav links SHALL always show the event picker dropdown when clicked, even when already on the target page with an event_id.
3. THE signup page nav bar SHALL center the "☕ Coffee Chat Matcher" title.
4. THE speaker card in the signup confirmation SHALL link to the speaker's LinkedIn profile.
