# AFRIBOOK multi-provider expansion

## Scope and non-negotiable product rules

This branch extends `finish/photos-reviews-mobile`. Preserve existing customer booking, booking/payment provider integrations, SMS outbox/retries, photos, reviews, public business pages, and deployment configuration unless a change is required for the new booking model. Do not introduce a new payment provider or redesign existing payment flows as part of this work.

There are exactly two business structures:

1. **Individual**: one provider. Appointment delivery can be at the provider's premises, house-call only, or both. House calls are available only to individual accounts.
2. **Multi-staff business**: business premises only. One owner manages the account and staff profiles. Staff do not need AFRIBOOK logins in the initial release.

House calls are prohibited for multi-staff businesses in both UI and server-side validation.

## Booking and staff rules

- Services, prices, and durations belong to the business.
- A multi-staff business assigns each service to one or more staff members. Staff can only be booked for services assigned to them.
- Customers can choose a named staff member or **Any available**.
- Any available assignment first selects the eligible staff member with the lowest workload for the selected day; ties are resolved by earliest available slot. The assignment must be transactional and protected against concurrent bookings.
- Workload balancing must use a documented measure (initially count of active bookings on the local appointment date, with completed/cancelled excluded) and deterministic tie-breaking.
- Each staff member has their own weekly working windows, recurring breaks, date-specific blocked periods, and active/inactive state. Staff hours must be within business operating hours.
- When staff are marked unavailable, prevent new assignments. Existing appointments remain assigned; do not auto-reassign.
- Owner-only management in v1. Staff receive SMS for new bookings, cancellations, and rescheduling. Owner receives business-level booking notifications. No staff login is required.
- Booking approval is a business setting: automatic confirmation or manual approval. Keep the existing booking/payment lifecycle intact; map approval onto it carefully rather than creating a second booking engine.

## House-call rules

- Individual providers can select premises only, house calls only, or both.
- House-call-only providers must not be forced to provide a physical business address. Keep a public service-area description instead.
- House-call coverage is configured as town/city entries by the provider. A customer can book only when their selected town/city is covered.
- Capture the actual customer address and town/city for house-call bookings. Validate required fields server-side.
- Provider availability includes appointment duration plus a configurable travel buffer between house-call appointments. Do not apply travel buffers to premises appointments.
- A house-call appointment must pass service-area, service-delivery, provider schedule, blocked-time, booking-window, and conflict checks.

## Data model direction

Use normalized tables and explicit foreign keys rather than encoding staff lists or service areas in JSON.

Likely additions/changes (final names should match repository conventions):
- `businesses.business_type`: `individual` or `multi_staff`.
- `businesses.appointment_modes` or equivalent validated configuration: `premises`, `house_call`, or `both` for individuals; only `premises` for multi-staff.
- Staff table linked to business, with display name, role/title, contact phone, active flag, and sort order.
- Service-to-staff association table.
- Staff weekly availability, recurring breaks, and blocked periods. Individual availability continues to use the business/provider calendar or is migrated to an explicit primary-provider resource.
- House-call service-area table with town/city and optional county.
- Business booking-approval setting.
- Booking and booking-intent snapshots for assigned staff identity, appointment location type, customer address/town, service name, price, duration, and any assignment metadata needed for reliable notifications/history.
- Travel buffer setting for individual providers.

Before implementing migrations, inspect all existing migrations and PostgreSQL exclusion constraints. Existing business-wide overlap protection must become resource-aware for multi-staff bookings: different staff may have overlapping bookings, but the same staff member may not. Individual providers remain a single resource. Keep concurrency protection and idempotency.

Existing bookings must remain valid after migration. Existing businesses should migrate to `individual`, premises-only, with their existing business hours and address preserved. Do not silently convert existing customers or bookings. Migration must be reversible where practical and tested against both empty and populated schemas.

## SMS requirements

Keep the existing SMS outbox, provider adapter, retries, dedupe, and worker model. Extend the existing notification service and pure SMS text functions.

- Customer messages must state the business, service, date/time, booking reference, and the correct venue address or house-call destination context.
- Owner messages must identify the assigned provider for multi-staff bookings and include customer/service/time details.
- Assigned staff receive messages for new bookings, cancellations, and rescheduling. Never broadcast a booking to every staff member.
- Rescheduling must send the updated appointment date/time and must avoid duplicate or stale messages.
- House-call messages must clearly identify that the appointment is at the customer's address, without unnecessarily exposing the full address in SMS unless the existing product's privacy policy explicitly allows it.
- SMS failure must never roll back a booking.

## UX / HCI direction

- Mobile-first, accessible, consistent with the existing AFRIBOOK visual language.
- Registration remains short. Business type and appointment delivery mode are selected during guided business setup, with conditional fields and clear explanations.
- Multi-staff onboarding: business profile and premises -> services -> staff profiles -> assign services -> staff schedules -> publish.
- Individual onboarding: profile -> service delivery mode -> services -> availability -> service areas/travel buffer if house calls -> publish.
- Hide irrelevant settings. Multi-staff users never see house-call controls. House-call-only users do not see mandatory premises-address fields.
- Public booking: choose service -> choose location when applicable -> choose staff (specific or Any available for multi-staff) -> choose date/time -> customer details -> confirmation/payment step as currently configured.
- Explain Any available in plain language. Display assigned staff after successful assignment.
- Preserve existing public pages and booking status URLs where possible.

## Test and release gates

Add integration and unit tests for:
- New account types and conditional onboarding validation.
- Existing business migration defaults and existing booking preservation.
- Individual premises, house-call-only, and combined modes.
- Multi-staff premises-only restriction.
- Staff/service eligibility and staff-specific availability.
- Any available workload balancing and earliest-slot tie-break.
- Concurrent requests and no double-booking for the same resource; allow parallel bookings for different staff.
- Staff breaks, days off, blocked periods, and inactive staff.
- Town/city coverage and required house-call address.
- Travel buffer enforcement between house calls, not premises appointments.
- Automatic and manual approval flows.
- SMS recipients and content for new booking, cancellation, and rescheduling.
- Existing SMS, booking, payment, photos, reviews, and deployment tests remain green.

Do not call the branch production-ready until migrations, full test suite, and manual end-to-end checks pass on a clean database and an upgraded database.
