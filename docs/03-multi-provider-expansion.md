# AFRIBOOK multi-provider expansion

## Scope and non-negotiable product rules

This branch extends `finish/photos-reviews-mobile`. Preserve existing customer booking, booking/payment provider integrations, SMS outbox/retries, photos, reviews, public business pages, and deployment configuration unless a change is required for the new booking model. Do not introduce a new payment provider or redesign existing payment flows as part of this work.

There are two independent dimensions:

**Business structure**
1. **Individual**: one provider. The business owner is the provider and uses the existing business-level availability calendar.
2. **Multi-staff business**: one owner manages multiple staff profiles. Staff do not need AFRIBOOK logins in the initial release.

**Service delivery**
- **Premises**: appointments take place at the business location.
- **House calls**: appointments take place at the customer's address.
- **Both**: the customer chooses the location for each eligible service.

Either business structure may offer premises, house calls, or both. Do not hard-code house calls as an individual-only feature. A business without customer-facing premises may omit its premises address and instead publish service-area information.

## Booking and staff rules

- Services, prices, durations, and allowed delivery modes belong to the business/service. A service may be premises-only, house-call-only, or available in both modes.
- A multi-staff business assigns each service to one or more staff members. Staff can only be booked for services assigned to them.
- Customers can choose a named staff member or **Any available**.
- Any available uses workload balancing, not earliest-slot-only assignment: among staff who can serve the requested service and slot, calculate each person's booked minutes divided by their scheduled working minutes for that local day. Exclude cancelled bookings and expired holds; include confirmed bookings and live holds. Select the lowest utilization. For equal utilization, use a persistent rotating cursor so the next eligible staff member after the last assigned person wins. Use deterministic fallback ordering if the cursor points to an inactive or ineligible person. The assignment and cursor update must be transactional under the same business/day lock as booking creation.
- Workload balancing must use a documented measure (initially count of active bookings on the local appointment date, with completed/cancelled excluded) and deterministic tie-breaking.
- Each staff member has their own weekly working windows, recurring breaks, date-specific blocked periods, and active/inactive state. Staff hours must be within business operating hours.
- When staff are marked unavailable, prevent new assignments. Existing appointments remain assigned; do not auto-reassign.
- Owner-only management in v1. Staff receive SMS for new bookings, cancellations, and rescheduling. Owner receives business-level booking notifications. No staff login is required.
- Booking approval is a business setting: automatic confirmation or manual approval. Keep the existing booking/booking lifecycle intact; map approval onto it carefully rather than creating a second booking engine.

## House-call rules

- Both individual and multi-staff businesses can select premises only, house calls only, or both. A business may also restrict delivery mode per service.
- House-call-only businesses must not be forced to provide a physical business address. Keep a public service-area description instead.
- House-call coverage is configured as town/city entries by the business, optionally narrowed by county. A customer can book only when their selected town/city is covered.
- Capture the actual customer address, town/city, and useful location instructions for house-call bookings. Validate required fields server-side and do not expose the full address publicly.
- Availability includes appointment duration plus a configurable travel buffer around house-call appointments. Apply the buffer to the assigned provider's resource calendar; premises-only appointments do not consume house-call travel buffer. When a house call and a premises appointment are adjacent, the buffer must still prevent an impossible journey.
- A house-call appointment must pass service-area, service delivery, provider/staff schedule, blocked-time, booking-window, travel-buffer, and conflict checks.
- A multi-staff business may have staff members who are premises-only, house-call-capable, or both. Staff capability must be checked before showing or assigning a slot.

## Data model direction

Use normalized tables and explicit foreign keys rather than encoding staff lists or service areas in JSON.

Likely additions/changes (final names should match repository conventions):
- `businesses.business_type`: `individual` or `multi_staff`.
- A normalized business delivery-mode table or equivalent validated configuration for `premises` and `house_call`; do not constrain modes based on business type.
- `businesses.appointment_modes` or equivalent validated configuration: `premises`, `house_call`, or `both` for individuals; only `premises` for multi-staff.
- Staff table linked to business, with display name, role/title, contact phone, active flag, and sort order.
- Service-to-staff association table.
- Staff weekly availability, recurring breaks, and blocked periods. Individual availability continues to use the business/provider calendar or is migrated to an explicit primary-provider resource.
- House-call service-area table with town/city and optional county.
- Staff delivery capability/mode configuration, including whether a staff member can travel to customers.
- Persistent per-business staff rotation cursor for deterministic fair tie-breaking.
- Business booking-approval setting.
- Booking and booking-intent snapshots for assigned staff identity, appointment location type, customer address/town, service name, price, duration, travel-buffer policy, and any assignment metadata needed for reliable notifications/history.
- Travel buffer setting for individual providers.

Before implementing migrations, inspect all existing migrations and PostgreSQL exclusion constraints. Existing business-wide overlap protection must become resource-aware for multi-staff bookings: different staff may have overlapping bookings, but the same staff member may not. Individual providers remain a single resource. Keep concurrency protection and idempotency.

Existing bookings must remain valid after migration. Existing businesses should migrate to `individual`, premises-only, with their existing business hours and address preserved. Existing bookings remain attached to the individual provider resource. Do not silently convert existing customers or bookings. Migration must be reversible where practical and tested against both empty and populated schemas.

## SMS requirements

Keep the existing SMS outbox, provider adapter, retries, dedupe, and worker model. Extend the existing notification service and pure SMS text functions.

- Customer messages must state the business, service, date/time, booking reference, and the correct venue address or house-call destination context.
- Owner messages must identify the assigned provider for multi-staff bookings and include customer/service/time details.
- For house calls, the assigned provider receives the customer address and location instructions through the authenticated owner/staff workflow; SMS should avoid unnecessarily exposing the full address.
- Assigned staff receive messages for new bookings, cancellations, and rescheduling. Never broadcast a booking to every staff member.
- Rescheduling must send the updated appointment date/time and must avoid duplicate or stale messages.
- House-call messages must clearly identify that the appointment is at the customer's address, without unnecessarily exposing the full address in SMS unless the existing product's privacy policy explicitly allows it.
- SMS failure must never roll back a booking.

## UX / HCI direction

- Mobile-first, accessible, consistent with the existing AFRIBOOK visual language.
- Registration remains short. Business type and appointment delivery mode are selected during guided business setup, with conditional fields and clear explanations.
- Multi-staff onboarding: business profile and optional premises -> service delivery modes -> services -> staff profiles -> assign services and delivery capabilities -> staff schedules -> service areas/travel buffer if house calls -> publish.
- Individual onboarding: profile -> service delivery mode -> services -> provider availability -> service areas/travel buffer if house calls -> publish.
- Hide irrelevant settings. Businesses and staff see house-call controls only when house calls are enabled. House-call-only businesses do not see mandatory premises-address fields.
- Public booking: choose service -> choose location when applicable -> choose staff (specific or Any available for multi-staff) -> choose date/time -> house-call address when applicable -> customer details -> booking confirmation.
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
- Town/city coverage and required house-call address for both individual and multi-staff businesses.
- Staff-specific house-call capability and travel-buffer conflicts.
- Travel buffer enforcement between house calls, not premises appointments.
- Automatic and manual approval flows.
- SMS recipients and content for new booking, cancellation, and rescheduling.
- Existing SMS, booking, payment, photos, reviews, and deployment tests remain green.

Do not call the branch production-ready until migrations, full test suite, and manual end-to-end checks pass on a clean database and an upgraded database.


## Payments are outside AFRIBOOK

AFRIBOOK does not collect, process, hold, transfer, or manage money. There is no payment gateway, M-Pesa integration, deposit collection, checkout, or transaction-processing workflow. Customers and businesses arrange payment independently, outside AFRIBOOK. Booking creation, confirmation, cancellation, rescheduling, reminders, and staff assignment must never depend on a payment status. Do not add payment fields, payment webhooks, payment credentials, or payment-related dependencies to this feature.
