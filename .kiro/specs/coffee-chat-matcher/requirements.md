# Requirements Document

## Introduction

The Community Coffee Chat Matcher is a serverless application for conference sessions. Attendees sign up via a mobile-friendly form, selecting interest domains from a configurable per-event list. An organizer triggers matching, which pairs attendees based on shared interests. Matched pairs receive email notifications via Amazon SES containing their partner's contact info and shared domains. The app supports multiple concurrent events, configurable event names and domains, bulk import/export, match history, and is served over HTTPS on a custom domain. All infrastructure is deployed and torn down using a single AWS CDK stack.

## Glossary

- **Signup_Form**: The mobile-friendly web form (in French) where attendees enter their name, email, consent to data sharing, and select interest domains to register for coffee chat matching.
- **Attendee**: A conference participant who registers through the Signup_Form.
- **Interest_Domain**: A topic category with a name and optional emoji that attendees select during signup. Domains are configurable per event; the default list is: Serverless ⚡, Conteneurs 📦, AI/ML 🤖, Sécurité 🔒, DevOps & CI/CD 🔄, Données & analytique 📊, Community Building 🤝, Développement de carrière 🚀.
- **Domain_List**: An ordered list of Interest_Domains configured for a specific event, stored in the Event_Config_Table.
- **Default_Domain_List**: The hardcoded list of 8 Interest_Domains used as a fallback when no custom Domain_List is configured.
- **Domain_Editor**: A UI component on the Admin_Page that allows the Organizer to add, remove, and reorder Interest_Domains for an event.
- **Matcher**: The backend logic component that pairs attendees based on shared Interest_Domains.
- **Match_Pair**: Two attendees paired together by the Matcher for a coffee chat.
- **Organizer**: The conference administrator who manages events via the Admin_Page.
- **Admin_Page**: The passphrase-protected web page where the Organizer manages events, configures domains, imports test data, triggers matching, exports results, and resets event data.
- **Avatar_Pictogram**: A visual representation of an attendee displayed as a colored circle with initials (color derived from a hash of the attendee's name) and Interest_Domain emojis below.
- **Match_Animation**: The visual sequence on the Match_Page where Avatar_Pictograms float in a pool and animate into pairs with a coffee cup icon.
- **Results_Page**: The web page that displays Match_Pairs as Avatar_Pictograms without revealing real names or emails.
- **Match_Page**: The web page where the Organizer reviews signups and triggers matching for a specific event.
- **CDK_Stack**: The single AWS CDK v2 (Python) infrastructure-as-code stack that provisions all cloud resources.
- **API_Gateway**: The AWS API Gateway REST API that serves as the HTTP interface between the frontend and Lambda functions.
- **Signup_Table**: The DynamoDB table storing attendee registration data (PK: event_id, SK: email).
- **Match_Table**: The DynamoDB table storing generated Match_Pair data (PK: event_id, SK: match_id).
- **Match_History_Table**: A DynamoDB table that stores archived match records from past events, keyed by event_name and timestamp.
- **Event_Config_Table**: The DynamoDB table (PK: event_id) storing per-event configuration including event_name, status, and Domain_List.
- **Event_ID**: A unique identifier (UUID) for each event, used as the partition key to isolate event data.
- **Event_Name**: A configurable string identifying the current event, used in emails, the signup banner, and match history records.
- **Email_Service**: The Amazon SES integration that sends match notification emails.
- **Test_Data_Generator**: A standalone Python script that produces a JSON file of realistic test attendee records.
- **ACM_Certificate**: An AWS Certificate Manager SSL/TLS certificate for the custom domain.
- **CloudFront_Distribution**: An AWS CloudFront CDN distribution that serves the frontend over HTTPS on `coffee.pucci.ai`.

## Requirements

### Requirement 1: Attendee Signup

**User Story:** As an attendee, I want to register for coffee chat matching by providing my name, email, and interests, so that I can be paired with someone who shares my interests.

#### Acceptance Criteria

1. THE Signup_Form SHALL collect the attendee's name, email address, and selected Interest_Domains, with all UI text in French.
2. THE Signup_Form SHALL dynamically load the event's Domain_List from GET /event-config?event_id=X and render them as tappable chip/tag UI elements with emoji.
3. IF the GET /event-config request fails, THEN THE Signup_Form SHALL fall back to rendering the Default_Domain_List.
4. WHILE the domain list is loading, THE Signup_Form SHALL display a loading indicator in the domain chips area.
5. WHEN an attendee submits the Signup_Form, THE Signup_Form SHALL require a non-empty name, a valid email address, a minimum of 2 selected Interest_Domains, and consent checkbox checked.
6. IF an attendee submits the Signup_Form with fewer than 2 Interest_Domains selected, THEN THE Signup_Form SHALL display a French validation error message.
7. IF an attendee submits the Signup_Form with an invalid email format, THEN THE Signup_Form SHALL display a French validation error message.
8. WHEN an attendee submits a valid Signup_Form, THE API_Gateway SHALL store the attendee record in the Signup_Table under the event's partition.
9. WHEN an attendee submits a valid Signup_Form, THE Signup_Form SHALL display a French confirmation message including the session details.
10. THE Signup_Form SHALL display a consent checkbox with the French message about email sharing before the submit button.
11. THE Signup_Form SHALL prevent submission if the consent checkbox is not checked.

### Requirement 2: Input Validation and Sanitization

**User Story:** As an organizer, I want all attendee inputs validated and sanitized, so that the system remains secure and data integrity is maintained.

#### Acceptance Criteria

1. WHEN the API_Gateway receives a signup request, THE API_Gateway SHALL validate that the name field is a non-empty string of no more than 100 characters.
2. WHEN the API_Gateway receives a signup request, THE API_Gateway SHALL validate that the email field conforms to a standard email format and is no more than 254 characters.
3. WHEN the API_Gateway receives a signup request, THE Signup_Handler SHALL validate that each selected Interest_Domain exists in the event's configured Domain_List (or the Default_Domain_List if none configured).
4. WHEN the API_Gateway receives a signup request, THE API_Gateway SHALL sanitize the name and email fields by stripping leading/trailing whitespace and removing HTML tags.
5. IF the API_Gateway receives a signup request with invalid data, THEN THE API_Gateway SHALL return an HTTP 400 response with a descriptive error message.

### Requirement 3: Duplicate Registration Prevention

**User Story:** As an organizer, I want to prevent duplicate signups from the same email within an event, so that matching is fair and accurate.

#### Acceptance Criteria

1. WHEN an attendee submits the Signup_Form with an email that already exists in the Signup_Table for the same event, THE API_Gateway SHALL return an HTTP 409 response indicating the email is already registered.
2. THE Signup_Form SHALL display a French message to the attendee indicating the email is already registered when an HTTP 409 response is received.

### Requirement 4: Multi-Tenancy (Parallel Events)

**User Story:** As an organizer, I want to run multiple events in parallel from a single deployment, so that I can manage concurrent conferences without separate infrastructure.

#### Acceptance Criteria

1. THE system SHALL support multiple active events simultaneously, each identified by a unique Event_ID (UUID).
2. THE Signup_Table SHALL use event_id as partition key and email as sort key to isolate attendee data per event.
3. THE Match_Table SHALL use event_id as partition key and match_id as sort key to isolate match data per event.
4. THE Event_Config_Table SHALL store one record per event, keyed by event_id, containing event_name, status, and optional Domain_List.
5. ALL API endpoints SHALL accept an event_id parameter to scope operations to a specific event.
6. THE Admin_Page SHALL display a list of all active events with their status and provide a "Create Event" flow.
7. THE Signup_Form URL SHALL include event_id as a query parameter and include it in the POST /signup request body.
8. THE Match_Page and Results_Page SHALL include event_id in their URLs and API calls.

### Requirement 5: Per-Event Domain Configuration

**User Story:** As an organizer, I want to configure custom interest domains per event, so that different events can have different topic categories.

#### Acceptance Criteria

1. THE Event_Config_Table SHALL store a Domain_List attribute for each event, containing an ordered list of Interest_Domain objects with name and optional emoji.
2. WHEN an event has no Domain_List configured, THE system SHALL use the Default_Domain_List.
3. THE Domain_List SHALL support between 2 and 20 Interest_Domains per event.
4. EACH Interest_Domain name SHALL be a non-empty string of at most 50 characters after trimming, with no duplicates.
5. THE Admin_Page SHALL display a Domain_Editor when managing an event, allowing add, remove, reorder, save, and reset to defaults.
6. THE GET /event-config endpoint SHALL return domains and domain_names fields.
7. THE PUT /event-config endpoint SHALL accept and validate an optional domains field.

### Requirement 6: Admin Event Management

**User Story:** As an organizer, I want to manage events from the admin page including configuring names, importing test data, exporting results, and resetting data.

#### Acceptance Criteria

1. THE Admin_Page SHALL allow the Organizer to edit the Event_Name inline.
2. THE Admin_Page SHALL provide bulk JSON import with a progress indicator.
3. THE Admin_Page SHALL provide CSV export of match results.
4. THE Admin_Page SHALL provide a Reset button with confirmation that archives matches to Match_History_Table before clearing data.
5. THE Admin_Page SHALL display a Match History section showing past archived events with view and export options.
6. THE Admin_Page SHALL be protected by a passphrase.

### Requirement 7: Interest-Based Matching

**User Story:** As an organizer, I want attendees matched based on shared interests, so that coffee chats are relevant and engaging.

#### Acceptance Criteria

1. WHEN the Organizer triggers matching, THE Matcher SHALL pair attendees who share at least 1 common Interest_Domain.
2. WHEN no attendee pair shares a common Interest_Domain, THE Matcher SHALL pair remaining attendees randomly.
3. WHEN the total number of attendees is odd, THE Matcher SHALL pair the remaining attendee with the Organizer as a wildcard match.
4. THE Matcher SHALL produce exactly one Match_Pair per attendee.
5. THE Matcher SHALL store all Match_Pairs in the Match_Table under the event's partition.

### Requirement 8: Match Animation and Results

**User Story:** As an organizer, I want an engaging match reveal animation and a privacy-respecting results page.

#### Acceptance Criteria

1. THE Match_Page SHALL display a Match_Animation where Avatar_Pictograms float and animate into pairs with a coffee cup icon.
2. THE Match_Page SHALL detect existing matches and display them directly instead of the signup grid.
3. THE Results_Page SHALL display Match_Pairs as Avatar_Pictograms without showing names or emails.
4. THE frontend match and results pages SHALL dynamically load the event's Domain_List emoji mapping from the API.

### Requirement 9: Match Email Notification

**User Story:** As an attendee, I want to receive an email with my match's contact information and shared interests, so that I can arrange a coffee chat.

#### Acceptance Criteria

1. WHEN the Matcher completes pairing, THE Email_Service SHALL send an email in French to each attendee in every Match_Pair.
2. THE Email_Service SHALL include the matched partner's name, email, and shared Interest_Domains.
3. THE Email_Service SHALL use the configured Event_Name from Event_Config.
4. IF the Email_Service fails to send an email, THEN it SHALL log the failure with the attendee's identifier and error details.

### Requirement 10: Navigation Event Picker

**User Story:** As an organizer, I want the Match and Results navigation links to let me pick which event to view.

#### Acceptance Criteria

1. WHEN the organizer clicks Match or Results in the nav bar, THE navigation SHALL display a dropdown listing all available events.
2. THE dropdown SHALL display event name, status indicator, and creation date, sorted newest first.
3. WHEN the organizer selects an event, THE navigation SHALL navigate to the target page with the selected event_id.

### Requirement 11: HTTPS and Custom Domain

**User Story:** As an organizer, I want the application served over HTTPS on a custom domain, so that attendees access a professional, secure URL.

#### Acceptance Criteria

1. THE CDK_Stack SHALL provision an ACM certificate for `coffee.pucci.ai` with DNS validation.
2. THE CDK_Stack SHALL provision a CloudFront distribution serving the frontend S3 bucket over HTTPS.
3. THE CloudFront distribution SHALL redirect HTTP to HTTPS and use Origin Access Control for the S3 bucket.
4. THE CDK_Stack SHALL invalidate the CloudFront cache on each deploy.

### Requirement 12: Single-Stack Infrastructure

**User Story:** As an organizer, I want the entire application deployed and destroyed with a single CDK command.

#### Acceptance Criteria

1. THE CDK_Stack SHALL provision all resources (API_Gateway, Lambda functions, Signup_Table, Match_Table, Match_History_Table, Event_Config_Table, S3 bucket, CloudFront, ACM certificate) in a single stack.
2. THE CDK_Stack SHALL set RemovalPolicy.DESTROY on all DynamoDB tables and S3 buckets with auto_delete_objects.
3. THE CDK_Stack SHALL configure all Lambda functions with a timeout of 30 seconds and explicit memory size.
4. THE CDK_Stack SHALL output the API_Gateway URL, CloudFront domain, and ACM certificate ARN.
5. WHEN the Organizer runs `cdk destroy`, all provisioned resources SHALL be removed.

### Requirement 13: Mobile-Friendly Experience

**User Story:** As an attendee using a mobile device, I want the signup form to be easy to use on a small screen.

#### Acceptance Criteria

1. THE Signup_Form SHALL use a responsive layout adapting to screen widths from 320px to 1440px.
2. THE Signup_Form SHALL render Interest_Domain chips at a minimum tap target size of 44x44 pixels.
3. THE Signup_Form SHALL use a single-column layout on screens narrower than 600px.

### Requirement 14: Premium Dark Theme

**User Story:** As an organizer, I want the application to have a polished, premium dark theme, so that it looks professional during conference presentations.

#### Acceptance Criteria

1. THE application SHALL use a dark navy color scheme with warm gold/cream accents.
2. THE Signup_Form SHALL display the app name "☕ Coffee Chat Matcher" centered in the nav bar.
3. THE event banner SHALL display the configured Event_Name below the nav bar.
4. THE domain chips SHALL use subtle borders and a warm highlight on selection.
5. THE CTA button SHALL use a warm gold gradient.

### Requirement 15: Test Data Generator

**User Story:** As an organizer, I want to generate realistic test attendees with support for custom domain lists.

#### Acceptance Criteria

1. THE Test_Data_Generator SHALL accept an optional `--domains` CLI parameter with comma-separated domain names.
2. WHEN no domains parameter is provided, THE Test_Data_Generator SHALL use the Default_Domain_List.
3. THE Test_Data_Generator SHALL assign between 2 and min(8, len(domains)) randomly selected domains to each attendee.
4. THE Test_Data_Generator SHALL generate 200 attendees with realistic French names and unique emails.

### Requirement 16: Post-Match Signup Page State

**User Story:** As an attendee, I want to see a thank-you message on the signup page after matching is complete, so that I know the process is finished and I don't try to sign up again.

#### Acceptance Criteria

1. WHEN the Signup_Form loads for an event that already has match results, THE Signup_Form SHALL hide the signup form and display a thank-you message instead.
2. THE thank-you message SHALL inform the attendee that matching is complete and that they should receive an email with their coffee chat partner.
3. THE thank-you message SHALL include a link to contact Anda for using the application for their own events.
4. IF the match status check fails (network error, API error), THE Signup_Form SHALL fall back to displaying the normal signup form.
