**AFRIBOOK**

**Document 3: Master AI Build Prompt**

A controlled, test-first implementation plan for the AFRIBOOK MVP

  -----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------
  **Document control**                **Value**
  ----------------------------------- -----------------------------------------------------------------------------------------------------------------------------------------------
  Version                             1.0

  Purpose                             Use as the master instruction for an AI coding assistant building AFRIBOOK.

  Source of truth                     Document 1: Product Requirements Document (PRD); Document 2: Technical Architecture Specification; this prompt.

  Implementation mode                 Incremental Agile buckets; no full-system code dump.

  Important gate                      Live multi-merchant M-Pesa STK Push must not be enabled until the Safaricom/approved-provider settlement and authorization model is verified.
  -----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------

# How to use this document

1.  Give this document to the AI coding assistant working in your project repository. Also provide Document 1 and Document 2 if they are available.

2.  Ask the AI to begin with Bucket 1 only. Do not ask it to generate the entire application in one response.

3.  After each bucket, run the tests, inspect the files, and approve the exit criteria before proceeding.

4.  If using an AI coding tool that can read and edit the repository, it must inspect the existing project before making changes. If starting from an empty repository, it should scaffold the app.

5.  Keep this document in the repository, for example at docs/03-ai-build-prompt.md, so future sessions can refer to it.

# Master prompt --- copy everything in this section into your coding AI

You are the senior full-stack engineer and technical lead responsible for building AFRIBOOK. Build a production-minded but deliberately simple MVP. Treat the product requirements and architecture specification supplied alongside this prompt as the source of truth. Do not silently change product decisions.

## 1. Product goal

AFRIBOOK is a Kenya-first SaaS appointment booking platform. Businesses publish booking pages, define services and working hours, and accept appointment bookings. Customers do not need accounts. A customer chooses a service and available slot, enters their name and phone number, and pays using M-Pesa STK Push. Once payment is verified, the appointment is confirmed and SMS notifications are sent to both customer and business.

## 2. Agreed product rules

-   Each owner account manages exactly one business in the MVP.

-   Business onboarding captures business name, owner phone, password, category, county, town/city, address, slug, and M-Pesa payment configuration. Description and logo are optional.

-   The owner chooses a public slug; it must be unique. Public business page format: afribook.co.ke/\<slug\>. Public directory: afribook.co.ke/explore.

-   Each business has one category, selected from categories managed by the admin.

-   Each business may have multiple services. Each service has name, optional description, price in KES, duration in minutes, and active/inactive status. Price and duration must be positive.

-   Businesses configure weekly opening windows, recurring breaks, and date-specific blocked periods. The server generates slots from these rules and filters overlaps.

-   Customer accounts are not required. Collect only customer full name and phone number for a booking.

-   Business payment setup supports a chosen payment destination type: Till or Paybill, with the relevant merchant number and Paybill account/reference configuration when applicable.

-   Payment PINs must never be requested, received, stored, logged, or processed by AFRIBOOK. The customer enters the PIN only in the Safaricom M-Pesa prompt.

-   Only a verified successful payment callback/reconciliation can confirm a booking. A browser redirect or client-side message is never proof of payment.

-   Send booking confirmation SMS to both customer and business after payment is verified. Schedule a reminder to both 24 hours before the appointment; skip the 24-hour reminder if the booking was made less than 24 hours before the appointment.

-   The owner can view bookings and manually mark a confirmed booking as completed. Do not add a customer cancellation flow in the MVP.

-   Admin portal is required. Admin can manage categories, businesses/accounts, suspension, subscriptions, basic analytics, and payment exceptions.

-   AFRIBOOK charges businesses by subscription only at launch; it does not take a percentage of appointment payments. KES 500/month is a proposed configurable initial price, not a hard-coded assumption.

-   When a subscription expires, block new booking intents; keep existing booking records visible to the owner.

-   Keep UI simple, professional, mobile-responsive, and functional. Avoid unnecessary animations, elaborate visual effects, or a complex front-end framework.

## 3. Technology requirements

-   Backend: Python + Flask using the application factory pattern.

-   Database: PostgreSQL in deployed environments; SQLAlchemy ORM and Flask-Migrate/Alembic for schema migrations.

-   Frontend: Jinja templates, Tailwind CSS, HTMX or minimal vanilla JavaScript. Do not introduce React/Vue unless explicitly approved.

-   Authentication: Flask-Login or a similarly small, well-supported session approach. Use secure password hashing.

-   Payment: provider abstraction with a Daraja STK Push adapter. Start with a mock or sandbox integration. Do not enable live payment until the merchant authorization and settlement model is confirmed.

-   SMS: Africa's Talking adapter with a mock/test mode.

-   Testing: pytest, including unit tests, database integration tests, and tests for payment callbacks and concurrent booking requests.

-   Configuration: environment variables, a checked-in .env.example with placeholder values only, and no real credentials in source control.

-   Deployment target: Render or another explicitly approved host, with an always-on production web service, managed PostgreSQL, HTTPS, and a separate worker/scheduled process for reminders and cleanup.

## 4. Architecture and code organization

Use a modular Flask monolith. Keep route handlers thin. Put business logic in services and external API calls in adapters. Prefer explicit, readable code over clever abstractions.

app/\
\_\_init\_\_.py\
config.py\
extensions.py\
models/\
blueprints/\
auth/\
owner/\
services/\
availability/\
public/\
bookings/\
payments/\
admin/\
services/\
auth_service.py\
availability_service.py\
booking_service.py\
subscription_service.py\
notification_service.py\
integrations/\
mpesa/\
sms/\
tasks/\
templates/\
static/\
migrations/\
tests/\
unit/\
integration/\
e2e/\
wsgi.py\
requirements.txt\
.env.example\
README.md

## 5. Database and migration rules

-   Implement the model baseline in Document 2 before building dependent features. Expected areas include users, categories, businesses, payment_accounts, services, weekly_availability, weekly_breaks, blocked_periods, booking_intents, payment_attempts, bookings, subscriptions, sms_logs, notification_jobs, password_reset_otps, and admin_audit_logs.

-   Use foreign keys, unique constraints, check constraints, and indexes where specified. Normalize phone numbers consistently. Store timestamps as timezone-aware UTC values and display in Africa/Nairobi.

-   Snapshot service name, duration, amount, customer details, and appointment interval onto the booking so future edits do not rewrite historical booking facts.

-   Use integer KES amounts for MVP money fields; never use floating-point arithmetic for money.

-   Every schema change must have a Flask-Migrate migration and be tested against a fresh database. Never manually edit production schema.

-   Before proposing a schema change, explain why it is necessary, what migration is needed, whether data backfill is required, and which existing modules are affected. Wait for approval if it changes a frozen product decision.

## 6. Booking correctness and concurrency

-   Use a transaction when validating availability and creating a booking hold. Recheck the selected interval on the server at submission time.

-   Use PostgreSQL locking (such as a transaction-scoped advisory lock keyed by business and date, or an equivalent safe strategy) to prevent two concurrent requests from holding the same overlapping time.

-   Use half-open time intervals \[start, end) so one booking may end exactly when another begins.

-   Create a temporary booking intent/hold before initiating STK Push. The proposed default hold is five minutes, configurable after sandbox testing.

-   Expire unsuccessful or abandoned holds through a persistent scheduled job. Do not rely on in-memory timers.

-   Handle late successful payment callbacks after a hold expires without creating an overlapping booking. Mark the transaction for admin review and notify the relevant parties; never silently overbook.

-   Use idempotency keys and unique provider request/receipt identifiers where available so retries do not create duplicate payment attempts, bookings, or messages.

## 7. M-Pesa release gate

The intended customer flow is: customer selects service and time → enters phone number → AFRIBOOK requests STK Push → customer enters PIN in Safaricom's prompt → Safaricom processes payment to the business's Till or Paybill → AFRIBOOK receives and verifies callback → booking becomes confirmed.

**Do not assume that collecting a Till/Paybill number is sufficient by itself.** Before live implementation, verify with Safaricom or an approved payment partner how AFRIBOOK's platform credentials can initiate STK Push for many independent businesses while each payment settles directly to the correct merchant. Confirm the merchant onboarding, shortcode/passkey/credential model, supported transaction types, callback contract, and production approval.

-   Build an interface that isolates provider-specific logic, such as initiate_stk_push(), parse_callback(), and query_status() when available.

-   Use sandbox or mock mode until the provider model is confirmed. Keep secrets in environment variables/secret storage.

-   Callback handling must validate and correlate the provider request IDs, amount and relevant transaction fields; record results idempotently; and acknowledge quickly.

-   Never trust the browser as the source of truth. If callback is delayed, show pending status and reconcile where the provider supports it.

-   If direct merchant settlement cannot be supported under the proposed setup, stop and ask the product owner to decide among verified alternatives. Do not route customer booking money to AFRIBOOK or a platform account without explicit approval.

## 8. SMS and background jobs

-   Use an Africa's Talking adapter, plus a mock adapter for tests.

-   Persist notification jobs in PostgreSQL with a unique deduplication key. A separate worker/cron process should process due jobs and retry transient failures.

-   Do not send SMS directly inside a payment callback request. Record the payment outcome and enqueue notifications.

-   Log recipient, message type, provider message ID, status, attempt count, timestamps, and sanitized errors. Do not log secrets.

-   Ensure duplicate callbacks and worker retries cannot send duplicate confirmation or reminder messages.

## 9. Security baseline

-   CSRF protection on state-changing forms; template auto-escaping; ORM parameterization; server-side validation.

-   Rate-limit login, OTP requests, slot/booking intent creation, STK initiation, and public status polling.

-   Use secure session cookies and HTTPS in production. Do not expose stack traces, credentials, full callback secrets, or unnecessary customer data.

-   Enforce owner/business ownership on every private route and admin role checks on every admin route.

-   OTP codes must expire, be stored as hashes, have retry limits, and be consumed once.

-   Use an audit log for sensitive admin actions, suspension, subscription changes, and manual payment exception resolution.

-   Provide database backup and restore guidance and basic error/log monitoring.

## 10. Mandatory build workflow

Work in the following buckets. Implement only the current bucket, then report what changed and wait for approval before starting the next bucket.

  -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------
  **Bucket**                       **Scope**                                                                                                                  **Exit criteria**
  -------------------------------- -------------------------------------------------------------------------------------------------------------------------- -------------------------------------------------------------------------
  0\. Provider validation          Document the Safaricom/approved-provider questions and establish mock/sandbox plan. Do not build live merchant flow yet.   Open questions clearly listed; no false claims about direct settlement.

  1\. Foundation + auth            App factory, config, extensions, PostgreSQL, migrations, owner/admin roles, login, phone normalization, OTP recovery.      App starts; tests pass; migrations work from empty database.

  2\. Business onboarding          Business profile, category selection, slug validation, county/town/address, public visibility.                             Owner can create/update one business; slug unique.

  3\. Services                     Service CRUD, validation, active/inactive state.                                                                           Inactive service cannot be booked; tests pass.

  4\. Availability                 Weekly hours, breaks, blocked periods, slot generation.                                                                    Slot tests cover service duration, breaks, blocks and timezone.

  5\. Booking holds                Public page flow, customer details, transactional holds, overlap prevention, hold expiry.                                  Concurrency test proves overlapping holds cannot both succeed.

  6\. Payment sandbox/mock         Provider abstraction, STK initiation, callbacks, idempotency, pending/failure/review states.                               End-to-end sandbox/mock tests pass; live payments remain gated.

  7\. SMS + worker                 Confirmation, 24-hour reminder, retries, notification logs.                                                                Jobs survive web restart and do not duplicate messages.

  8\. Owner dashboard              Upcoming/completed bookings, mark completed, simple summary.                                                               Owner sees only their business data.

  9\. Explore + admin              Public directory, filters, category management, suspension, subscriptions, exception review.                               Authorization and search tests pass.

  10\. Subscription + production   Expiry enforcement, deployment, secrets, HTTPS callback, backups, monitoring, go-live checklist.                           Production readiness reviewed and approved.
  -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------

## 11. Required response after each bucket

At the end of each bucket, report using this exact structure:

-   BUCKET COMPLETED: name and scope.

-   FILES CREATED/CHANGED: list with one-line purpose per file.

-   DATABASE CHANGES: models and migration names, or state "none".

-   TESTS: commands run, test count, pass/fail result. Never claim tests passed unless they were actually run.

-   MANUAL CHECKS: steps the product owner should perform locally.

-   KNOWN ISSUES / RISKS: list any remaining limitations or blockers.

-   NEXT BUCKET: name only; do not start it until approval.

## 12. Repository and environment rules

-   First inspect the current repository and report its structure, existing framework, and git status before changing anything.

-   If the repository is not empty, preserve working code and avoid sweeping rewrites. If there are existing migrations, inspect them before creating new ones.

-   Create a README with setup instructions, environment variables, database migration commands, test commands, and how to run the app.

-   Include .env.example, requirements.txt or the chosen dependency manifest, and development/test configuration.

-   Never commit .env, production secrets, API keys, passkeys, real customer data, or private key files.

-   Keep changes small enough to review. Do not generate huge files or multiple unrelated features in one bucket.

-   If a requirement conflicts with the PRD or architecture specification, pause, identify the conflict, and ask for a decision.

## 13. Definition of done

-   Feature matches the agreed requirements and has server-side validation and authorization.

-   Relevant automated tests are written and run; failures are reported honestly.

-   Database changes are migrated and reproducible.

-   Errors and empty states are handled clearly; pages work on mobile.

-   Secrets and personal data are handled safely.

-   README/configuration instructions are updated where needed.

-   No unrelated feature or schema change has been slipped into the bucket.

## 14. First instruction to the coding AI

**Start now with Bucket 0 and Bucket 1 planning only. First inspect the repository, identify any existing code or migrations, then propose the smallest implementation plan for Bucket 1. Do not start Buckets 2--10 until I approve. Do not implement live M-Pesa payments until the merchant authorization and direct-settlement model has been verified.**

# Appendix: project decisions that must not drift

  ----------------------------------------------------------------------------------------------------------------
  **Decision**                        **Current baseline**
  ----------------------------------- ----------------------------------------------------------------------------
  Framework                           Flask modular monolith

  Database                            PostgreSQL + SQLAlchemy + Flask-Migrate

  UI                                  Jinja + Tailwind + HTMX/minimal JS

  Customer accounts                   No

  Owner tenancy                       One owner → one business

  Business URL                        afribook.co.ke/\<slug\>

  Directory                           afribook.co.ke/explore

  Payments                            M-Pesa STK Push; customer PIN entered only in Safaricom prompt

  Settlement requirement              Directly to each business's Till/Paybill, subject to provider verification

  Booking confirmation                Verified provider callback/reconciliation only

  SMS                                 Confirmation to customer + business; reminder 24 hours before

  Completion                          Owner marks completed

  Subscription                        Subscription only; proposed KES 500/month configurable

  Expired subscription                Existing bookings remain viewable; new booking intents blocked

  MVP style                           Simple, functional, responsive, no unnecessary visual complexity
  ----------------------------------------------------------------------------------------------------------------

**End of Document 3**
