# AFRIBOOK product boundaries and third-branch implementation decisions

This document is the authoritative product scope for the multi-staff and house-call expansion. If older technical documents or code comments conflict with it, this document describes the intended product behaviour and those older areas must be reconciled before release.

## 1. What AFRIBOOK is

AFRIBOOK is an appointment booking and business-management platform. It manages business profiles, services, schedules, staff, appointments, customer details, booking status, photos, reviews, and notifications.

**AFRIBOOK does not handle money.** It does not collect, process, hold, transfer, reconcile, or pay out customer or business funds.

Explicitly out of scope:
- M-Pesa, STK Push, Paystack, IntaSend, card processing, or any other payment gateway.
- Deposits, checkout, payment links, payment attempts, payment callbacks, receipts, or payment status.
- Platform transaction fees, commissions, balances, payouts, settlements, or payment reconciliation.
- Booking confirmation or availability that depends on a payment event.

Businesses and customers arrange payment independently, outside AFRIBOOK. Service prices may be displayed as informational catalogue data only. A service price is not a payment instruction, amount due to AFRIBOOK, or transaction record.

## 2. Business structure and service delivery are independent

Business structures:
- **Individual:** one provider; the provider's own schedule is the bookable resource.
- **Multi-staff:** an owner/manager manages multiple staff profiles and their schedules. Staff accounts are not required for the initial release.

Service delivery modes:
- **Premises:** the customer visits the business.
- **House calls:** the provider/staff member visits the customer's address.
- **Both:** the customer chooses the delivery mode for an eligible service.

Both business structures may offer any supported delivery mode. House calls must not be hard-coded as individual-only. A business that is house-call-only must not be forced to provide a public premises address.

Each service can restrict its allowed delivery modes. Each staff member can have their own service qualifications and delivery capabilities.

## 3. Multi-staff booking

Customers can:
- Select a specific qualified staff member and see that person's availability.
- Select **Any available** and let AFRIBOOK assign a qualified available staff member.

For Any available:
1. Filter to staff assigned to the selected service and capable of the selected delivery mode.
2. Filter to staff working at the requested time and without schedule, booking, block, or travel conflicts.
3. Calculate workload as booked appointment minutes divided by scheduled working minutes for the relevant local day. Exclude cancelled appointments; include confirmed appointments.
4. Select the eligible staff member with the lowest utilization.
5. Break equal-workload ties using a persistent rotating assignment cursor per business/day (or an equivalent transaction-safe fairness mechanism).
6. Revalidate and persist the assignment in the same transaction as booking creation, protected against concurrent requests.

No customer should be assigned to an unqualified, unavailable, or travel-conflicted staff member.

## 4. House-call rules

- Businesses configure service areas, initially by town/city with optional county.
- Collect the customer's actual house-call address and useful location instructions during booking. Keep this information private and visible only to authorized business users and the assigned staff workflow.
- House-call bookings use the assigned provider/staff member's calendar.
- Configurable travel buffers must prevent impossible back-to-back travel. Apply buffers to house-call journeys, including transitions between premises and house-call appointments where travel is required.
- Validate service area, service delivery mode, staff capability, working hours, blocked periods, booking window, appointment conflicts, and travel buffers on the server.
- A multi-staff business may have staff who are premises-only, house-call-capable, or both.

## 5. Booking lifecycle

A valid appointment is created and confirmed by the booking workflow itself after server-side validation and conflict checks. There is no payment hold, payment wait, payment callback, or payment-dependent confirmation.

Booking states should describe appointment operations only, for example: confirmed, completed, cancelled, and no-show. Customer/owner cancellation and rescheduling must update resource availability and notifications consistently.

## 6. Preserve existing non-financial functionality

The expansion must preserve and regression-test:
- Authentication, owner permissions, and business profile management.
- Service catalogue and informational service prices.
- Booking management, cancellations, and no-show/completion handling.
- Africa's Talking SMS notifications and the existing background worker.
- Business photos and reviews.
- Mobile-friendly public booking and owner dashboards.

Do not introduce financial integrations or financial data models as part of this expansion.

## 7. Implementation and migration safety

The current repository contains legacy payment-oriented models, routes, templates, migrations, tests, and documentation. They must not be mistaken for approved product requirements.

Before changing the schema:
- Audit every import and route that depends on payment intents, payment attempts, fees, payout records, payment accounts, and payment webhooks.
- Design a forward-only migration that safely removes financial-only tables/columns and converts booking confirmation to a direct appointment workflow.
- Preserve business service prices as catalogue information if the product continues to display them.
- Preserve appointment history and references where possible; do not silently delete customer bookings.
- Verify whether any deployed database contains real records before dropping financial tables. No production data should be destroyed by an unreviewed migration.
- Keep migration upgrade/downgrade behaviour explicit and test from both an empty database and a copy of the current schema.

The third branch is not launch-ready until the no-payment booking lifecycle, multi-staff allocation, house-call constraints, migrations, notifications, and regression tests pass.
