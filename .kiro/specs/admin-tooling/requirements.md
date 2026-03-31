# Requirements Document

## Introduction

Admin Tooling extends the Coffee Chat Matcher application with organizer-facing features for managing events across multiple uses. The additions include: bulk test data import for load testing, match result export, event data reset with match history preservation, and a configurable event name that replaces the hardcoded "AWS Summit Paris" branding. These features turn the application from a single-use prototype into a reusable tool for recurring events.

## Glossary

- **Admin_Page**: The passphrase-protected web page where the Organizer manages signups, matching, and event configuration.
- **Organizer**: The conference administrator who operates the Admin_Page.
- **Test_Data_Generator**: A standalone Python script that produces a JSON file containing realistic test attendee records for load testing.
- **Test_Attendee_File**: A JSON file produced by the Test_Data_Generator containing an array of 200 attendee objects, each with a name, email, and 2-8 randomly selected Interest_Domains.
- **Import_Button**: A UI control on the Admin_Page that allows the Organizer to upload a Test_Attendee_File and send signup requests in parallel.
- **Progress_Indicator**: A visual element on the Admin_Page that displays the real-time progress of the bulk import operation (e.g. "42/200 imported").
- **Export_Button**: A UI control on the Admin_Page or Results_Page that allows the Organizer to download match results as a file.
- **Match_Export**: A CSV or JSON file containing all match pair data from the current event, including attendee names, shared domains, and match identifiers.
- **Reset_Button**: A UI control on the Admin_Page that clears the current event's signups and matches from the Signup_Table and Match_Table.
- **Match_History_Table**: A DynamoDB table that stores archived match records from past events, keyed by event name and timestamp.
- **Event_Name**: A configurable string (e.g. "AWS Summit Paris", "re:Invent 2025") that identifies the current event and is used in emails, the signup banner, and match history records.
- **Event_Config**: The backend configuration (DynamoDB item or environment variable) that stores the current Event_Name.
- **Signup_Table**: The existing DynamoDB table storing attendee registration data (PK: event_id, SK: email).
- **Match_Table**: The existing DynamoDB table storing generated match pair data (PK: event_id, SK: match_id).
- **API_Gateway**: The existing AWS API Gateway REST API serving as the HTTP interface between the frontend and Lambda functions.
- **Interest_Domain**: A predefined topic category from the fixed list: Serverless, Containers, AI/ML, Security, DevOps/CI-CD, Data & Analytics, Community Building, Career Growth.
- **Email_Service**: The existing Amazon SES integration that sends match notification emails.
- **CDK_Stack**: The single AWS CDK v2 (Python) infrastructure-as-code stack that provisions all cloud resources.
- **Event_ID**: A unique identifier (UUID) for each event, used as the partition key in Signup_Table and Match_Table to isolate event data. Passed as a query parameter or in the request body for all API calls.
- **ACM_Certificate**: An AWS Certificate Manager SSL/TLS certificate for the custom domain, validated via DNS CNAME records.
- **CloudFront_Distribution**: An AWS CloudFront CDN distribution that serves the frontend S3 bucket over HTTPS with the custom domain `coffee.pucci.ai`.

## Requirements

### Requirement 1: Test Data Generation Script

**User Story:** As an organizer, I want to generate a file of realistic test attendees, so that I can load test the frontend and backend with a large dataset.

#### Acceptance Criteria

1. THE Test_Data_Generator SHALL be a standalone Python script that produces a Test_Attendee_File in JSON format.
2. THE Test_Data_Generator SHALL generate exactly 200 attendee objects, each containing a name, an email, and a list of Interest_Domains.
3. THE Test_Data_Generator SHALL generate realistic first and last name combinations for each attendee.
4. THE Test_Data_Generator SHALL generate unique email addresses for each attendee.
5. THE Test_Data_Generator SHALL assign between 2 and 8 randomly selected Interest_Domains (from the predefined list of 8) to each attendee.
6. WHEN the Test_Data_Generator is executed, THE Test_Data_Generator SHALL write the output to a JSON file at a path specified by the user or a default path.
7. THE Test_Attendee_File SHALL conform to the following JSON structure: an array of objects, each with "name" (string), "email" (string), and "domains" (array of strings) fields.

### Requirement 2: Bulk Test Data Import

**User Story:** As an organizer, I want to import test attendees from a JSON file via the admin page, so that I can quickly populate the system for load testing without manual entry.

#### Acceptance Criteria

1. THE Admin_Page SHALL display an Import_Button labeled "Import JSON" that allows the Organizer to select a Test_Attendee_File from the local file system.
2. WHEN the Organizer selects a valid Test_Attendee_File, THE Admin_Page SHALL parse the JSON content and send one POST /signup request per attendee record.
3. THE Admin_Page SHALL send the POST /signup requests in parallel (using concurrent HTTP requests) to maximize import speed.
4. WHILE the bulk import is in progress, THE Admin_Page SHALL display a Progress_Indicator showing the number of completed requests out of the total (e.g. "42/200").
5. WHEN all POST /signup requests have completed, THE Admin_Page SHALL refresh the attendee list to display the newly imported attendees.
6. IF a POST /signup request fails for an individual attendee (e.g. HTTP 409 duplicate or HTTP 400 validation error), THEN THE Admin_Page SHALL continue processing the remaining attendees and display a summary of failures after completion.
7. IF the selected file contains invalid JSON, THEN THE Admin_Page SHALL display an error message indicating the file format is invalid.

### Requirement 3: Export Match Results

**User Story:** As an organizer, I want to export match results after matching is complete, so that I can share the pairings externally or keep a local record.

#### Acceptance Criteria

1. WHEN match results exist, THE Admin_Page SHALL display an Export_Button that the Organizer can click to download the match results.
2. WHEN the Organizer clicks the Export_Button, THE Admin_Page SHALL generate a CSV file containing one row per match pair with columns: match_id, attendee_1_name, attendee_1_email, attendee_2_name, attendee_2_email, and shared_domains.
3. THE Admin_Page SHALL trigger a browser file download of the generated CSV file with a filename that includes the Event_Name and a timestamp (e.g. "matches_AWS_Summit_Paris_2025-01-15.csv").
4. THE Export_Button SHALL also be available on the Results_Page for convenience.
5. WHEN the Organizer clicks the Export_Button on the Results_Page, THE Results_Page SHALL fetch the full match data (including attendee names and emails) from a dedicated export API endpoint and generate the CSV download.
6. THE API_Gateway SHALL expose a GET /export-matches endpoint that returns match results with full attendee details (names and emails) for the export functionality.

### Requirement 4: Event Data Reset with History

**User Story:** As an organizer, I want to reset the event data (clear signups and matches) while preserving a history of past matches, so that I can reuse the application for multiple events.

#### Acceptance Criteria

1. THE Admin_Page SHALL display a Reset_Button that the Organizer can click to clear the current event data.
2. WHEN the Organizer clicks the Reset_Button, THE Admin_Page SHALL prompt with a three-choice confirmation: "Archive & Reset", "Reset Without Archiving", or "Cancel".
3. WHEN the Organizer selects "Archive & Reset", THE API_Gateway SHALL archive the current match results to the Match_History_Table before clearing data.
4. THE Match_History_Table SHALL store each archived record with the Event_Name, a timestamp, and the full match pair data (attendee names, emails, and shared domains).
5. WHEN the archive operation completes, THE API_Gateway SHALL delete all items from the Signup_Table.
6. WHEN the archive operation completes, THE API_Gateway SHALL delete all items from the Match_Table.
7. WHEN the reset operation completes, THE Admin_Page SHALL refresh to show an empty attendee list and re-enable the Match button.
8. IF the reset operation fails, THEN THE Admin_Page SHALL display an error message and leave the existing data intact.
9. THE API_Gateway SHALL expose a POST /reset endpoint that performs the archive-and-clear operation, accepting an `archive` boolean flag in the request body.
10. THE API_Gateway SHALL expose a GET /history endpoint that returns a list of past events with their Event_Name, timestamp, and match count.
11. THE Admin_Page SHALL display a "Match History" section showing past events retrieved from the GET /history endpoint.
12. WHEN the Organizer clicks "View" on an archived event, THE Admin_Page SHALL navigate to the Results_Page with query parameters identifying the archived event.
13. THE API_Gateway SHALL support query parameters (event_name, timestamp) on the GET /history endpoint to return full match records for a specific archived event.
14. THE Results_Page SHALL detect archived event query parameters and load match data from the history detail endpoint instead of the current Match_Table.
15. WHEN viewing an archived event, THE Results_Page SHALL display the archived event name with an "(Archived)" label in the event banner.
16. THE Admin_Page SHALL display "Export CSV" buttons on archived event cards to download match data for past events.
17. WHEN the Organizer clicks "Delete Event", THE Admin_Page SHALL prompt with a three-choice confirmation: "Archive & Delete", "Delete Without Archiving", or "Cancel".
18. WHEN the Organizer selects "Archive & Delete", THE Admin_Page SHALL first archive the event data via POST /reset with archive=true, then delete the event via DELETE /events.

### Requirement 5: Configurable Event Name

**User Story:** As an organizer, I want to configure the event name from the admin page, so that I can reuse the application for different events without code changes.

#### Acceptance Criteria

1. THE Admin_Page SHALL display an editable Event_Name field showing the current event name.
2. WHEN the Organizer updates the Event_Name field and saves, THE API_Gateway SHALL store the new Event_Name in the Event_Config.
3. THE API_Gateway SHALL expose a GET /event-config endpoint that returns the current Event_Name.
4. THE API_Gateway SHALL expose a PUT /event-config endpoint that updates the Event_Name.
5. WHEN the Signup_Form loads, THE Signup_Form SHALL fetch the Event_Name from the GET /event-config endpoint and display it in the event banner instead of the hardcoded "AWS Summit Paris" text.
6. WHEN the Email_Service sends match notification emails, THE Email_Service SHALL use the current Event_Name from the Event_Config instead of the hardcoded "AWS Summit Paris" reference.
7. THE Event_Name SHALL be included in match history records when event data is archived during a reset.
8. IF the GET /event-config endpoint returns no configured Event_Name, THEN THE Signup_Form SHALL display a default event name of "Coffee Chat Matcher".
9. THE Event_Name field SHALL accept a non-empty string of no more than 200 characters.
10. IF the Organizer submits an empty or invalid Event_Name, THEN THE Admin_Page SHALL display a validation error message.

### Requirement 6: Infrastructure Updates

**User Story:** As an organizer, I want the new admin tooling resources provisioned alongside the existing stack, so that deployment remains a single CDK command.

#### Acceptance Criteria

1. THE CDK_Stack SHALL provision a Match_History_Table (DynamoDB) with a composite key of event_name (partition key) and timestamp (sort key), with RemovalPolicy.DESTROY and point-in-time recovery enabled.
2. THE CDK_Stack SHALL provision an Event_Config_Table (DynamoDB) for storing the configurable Event_Name, with RemovalPolicy.DESTROY and point-in-time recovery enabled.
3. THE CDK_Stack SHALL provision Lambda functions for the new API endpoints (GET /export-matches, POST /reset, GET /history, GET /event-config, PUT /event-config).
4. THE CDK_Stack SHALL grant appropriate IAM permissions: read/write on Match_History_Table and Event_Config_Table, read on Signup_Table and Match_Table for the export handler, and read/write plus delete on Signup_Table and Match_Table for the reset handler.
5. THE CDK_Stack SHALL configure all new Lambda functions with a timeout of 30 seconds and explicit memory size.
6. THE CDK_Stack SHALL add the new API routes to the existing API_Gateway with CORS enabled.
7. THE CDK_Stack SHALL provision the Signup_Table with a composite key of event_id (partition key) and email (sort key).
8. THE CDK_Stack SHALL provision the Match_Table with a composite key of event_id (partition key) and match_id (sort key).

### Requirement 7: Multi-Tenancy (Parallel Events)

**User Story:** As an organizer, I want to run multiple events in parallel from a single deployment, so that I can manage concurrent conferences without separate infrastructure.

#### Acceptance Criteria

1. THE system SHALL support multiple active events simultaneously, each identified by a unique Event_ID (UUID).
2. THE Signup_Table SHALL use event_id as partition key and email as sort key, so that attendee data is isolated per event.
3. THE Match_Table SHALL use event_id as partition key and match_id as sort key, so that match data is isolated per event.
4. THE Event_Config_Table SHALL store one record per event, keyed by event_id, containing the event_name and event status.
5. ALL API endpoints SHALL accept an event_id parameter (query parameter for GET, body field for POST/PUT) to scope operations to a specific event.
6. THE POST /signup endpoint SHALL require event_id in the request body and store the attendee under that event's partition.
7. THE GET /signups endpoint SHALL require event_id as a query parameter and return only attendees for that event.
8. THE POST /match endpoint SHALL require event_id in the request body and match only attendees within that event.
9. THE GET /results endpoint SHALL require event_id as a query parameter and return only matches for that event.
10. THE GET /export-matches endpoint SHALL require event_id as a query parameter and return only matches for that event.
11. THE POST /reset endpoint SHALL require event_id in the request body and only clear data for that specific event.
12. THE Admin_Page SHALL display a list of all active events with their status (signups open, matched, etc.).
13. THE Admin_Page SHALL provide a "Create Event" flow that generates a new Event_ID and sets the event name.
14. THE Signup_Form URL SHALL include the event_id as a query parameter (e.g. signup.html?event=abc123) so attendees sign up for the correct event.
15. THE Signup_Form SHALL read the event_id from the URL and include it in the POST /signup request body.
16. THE Match_Page and Results_Page SHALL include event_id in their URLs and API calls.

### Requirement 8: Match Page State Detection

**User Story:** As an organizer, I want the match page to detect when matching has already been completed for an event, so that I don't accidentally re-trigger matching and see the existing results instead.

#### Acceptance Criteria

1. WHEN the Match_Page loads for an event that already has match results, THE Match_Page SHALL display the existing match pairs instead of the signup grid.
2. WHEN match results already exist, THE Match_Page SHALL disable the Match button and display it as "Matched ✓".
3. WHEN no match results exist, THE Match_Page SHALL display the signup grid and an enabled Match button as before.

### Requirement 9: Navigation Event Picker

**User Story:** As an organizer, I want the Match and Results navigation links to let me pick which event to view, so that I can quickly navigate to any event's match or results page without going through the admin dashboard.

#### Acceptance Criteria

1. WHEN the organizer clicks the Match or Results link in the navigation bar without an active event_id, THE navigation SHALL display a dropdown listing all available events.
2. THE event picker dropdown SHALL display each event's name, status indicator (active, matched), and creation date.
3. WHEN the organizer selects an event from the dropdown, THE navigation SHALL navigate to the target page (match.html or results.html) with the selected event_id as a query parameter.
4. IF the organizer is already on a page with an active event_id, THE navigation links SHALL navigate directly without showing the picker.
5. THE event picker dropdown SHALL sort events by creation date (newest first).
6. THE event picker dropdown SHALL close when the organizer clicks outside of it.

### Requirement 10: Email Consent Checkbox

**User Story:** As an attendee, I want to explicitly consent to sharing my email address with my match, so that I am informed about how my personal data will be used before signing up.

#### Acceptance Criteria

1. THE Signup_Form SHALL display a checkbox before the submit button with the French-language consent message: "J'accepte que mon adresse email soit partagée avec la personne avec qui je serai matché(e) pour le coffee chat."
2. THE Signup_Form SHALL prevent form submission if the consent checkbox is not checked.
3. IF the consent checkbox is not checked when the form is submitted, THEN THE Signup_Form SHALL display a French-language validation error: "Veuillez accepter le partage de votre email pour continuer."

### Requirement 11: HTTPS and Custom Domain

**User Story:** As an organizer, I want the application served over HTTPS on a custom domain (coffee.pucci.ai), so that attendees access a professional, secure URL and browsers do not show security warnings.

#### Acceptance Criteria

1. THE CDK_Stack SHALL provision an ACM certificate for the domain `coffee.pucci.ai` with DNS validation.
2. THE CDK_Stack SHALL provision a CloudFront distribution that serves the frontend S3 bucket content over HTTPS.
3. THE CloudFront distribution SHALL use the ACM certificate and list `coffee.pucci.ai` as an alternate domain name.
4. THE CloudFront distribution SHALL redirect all HTTP requests to HTTPS.
5. THE S3 frontend bucket SHALL be private (no public access); CloudFront SHALL access it via Origin Access Control (OAC).
6. THE CDK_Stack SHALL configure the BucketDeployment to invalidate the CloudFront cache on each deploy.
7. THE CDK_Stack SHALL output the CloudFront distribution domain name so the operator can create a CNAME record in the external DNS provider (Infomaniak).
8. THE CDK_Stack SHALL output the ACM certificate ARN so the operator can retrieve DNS validation records from the AWS Console.
9. THE frontend SHALL be accessible at `https://coffee.pucci.ai` with events managed via query parameters (e.g. `https://coffee.pucci.ai/signup.html?event_id=abc123`).
10. THE CloudFront distribution SHALL return the default root object (`signup.html`) for the root path and handle 403/404 errors by serving `signup.html`.
