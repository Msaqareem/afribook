# Money: definitions, flow and screens (Bucket 7.5)

Everything in the admin **Money** page (`/admin/money`) comes from one file, `app/services/money_service.py`.
The business dashboard (Bucket 8) will call the same functions, so the numbers on both can never disagree.
All amounts are whole Kenya shillings (KES).

## 1. The flow of one shilling

```
Customer pays  service price + payment fee      (example: 2,000 + 31 = 2,031)
      │
      ▼
Payment provider (Paystack) receives 2,031 into AFRIBOOK's provider account
      │      keeps its own charge (about 1.5%), which the 31 paid by the customer is meant to cover
      ▼
Booking is CONFIRMED  →  the booking stores price 2,000 and fee 31 forever (snapshots)
      │
      ▼   after the appointment has ended, weekly, by hand (Admin → Payouts)
Business receives the service price (2,000) to its Till/Paybill. Nothing is deducted.
```
* AFRIBOOK earns **nothing** from bookings. Income is planned from business subscriptions (Bucket 10).
* The fee is frozen per booking at the moment the customer starts paying (`fee_kes_snapshot`), so changing the
  fee rate later never alters old bookings.
* A payment that cannot become a booking (wrong amount, slot taken, already settled) is **not** counted in any
  bucket. It sits in **Payment review** until an admin refunds or resolves it by hand.

## 2. The five buckets (service price of every confirmed booking is in exactly one)

| Bucket | Meaning | How a booking gets there |
|---|---|---|
| **Upcoming** | Appointment not ended yet | Booking confirmed; end time still in the future; not in a payout |
| **Owed** | Ready to be paid to the business | End time passed; not in any payout |
| **In a prepared payout** | Payout created, money not yet sent/recorded | Admin pressed *Prepare payout* |
| **Paid out** | Money sent, M-Pesa reference recorded | Admin recorded the reference on the payout |
| **Unclassified** | Must always be 0 | A booking left attached to a *cancelled* payout would land here (cancelling releases bookings, so it should not) |

Cancelling a prepared payout releases its bookings back to **Owed**. A paid payout cannot be cancelled.

## 3. Worked example (real arithmetic, fee rate 1.5% = 150 basis points, rounded UP to whole KES)

fee = ceil(price × 150 ÷ (10,000 − 150)). The gross-up means the provider's 1.5% of the *total* is covered.

| Booking | Price | Fee | Customer paid | State on 8 Nov |
|---|---|---|---|---|
| A: Checkup | 2,000 | 31 | 2,031 | appointment ended, payout sent → **Paid out** |
| B: Consultation | 1,500 | 23 | 1,523 | appointment ended, not in a payout → **Owed** |
| C: Scan | 3,000 | 46 | 3,046 | appointment next week → **Upcoming** |

Admin Money page then shows:

* Customers paid: **6,600** (= 2,031 + 1,523 + 3,046), of which fees **100**, service prices **6,500**
* Buckets: Upcoming 3,000 · Owed 1,500 · In payout 0 · Paid out 2,000 → total 6,500 ✔
* Money you should still hold = customers paid − payouts marked paid = 6,600 − 2,000 = **4,600**
  (that is 4,600 = 1,500 owed + 3,000 upcoming + 100 fees)
* The business sees (Bucket 8) the same buckets for its own bookings, with no fee deducted.

## 4. Admin screens

| Screen | URL | What it is for |
|---|---|---|
| Money | `/admin/money` | The numbers above, the four checks, per-business table, last 14 days, ledger download |
| Ledger CSV | `/admin/money/ledger.csv` (`?from=YYYY-MM-DD&to=YYYY-MM-DD&business_id=N`) | One row per confirmed booking, with bucket, payout and receipt. Customer phones are masked. Ends with a TOTAL row. |
| Payouts | `/admin/payouts` | Prepare, record and export payouts (Bucket 6) |
| Payment review | `/admin/payments/review` | Money received that did not become a booking (Bucket 6) |

## 5. The four checks (shown at the top of the Money page)

The page turns red and says *do not pay out* if any fails.

1. **Every service-price shilling is in exactly one bucket**: unclassified must be 0.
2. **Money received = money behind bookings.** Sum of successful payment records (what the provider confirmed,
   fee included) must equal Σ(price + fee) over confirmed bookings. This is the independent check: two different
   tables must agree.
3. **Payouts marked paid = bookings in the Paid out bucket.**
4. **Prepared payouts = bookings in the In payout bucket.**

If check 2 fails, a payment record and a booking disagree: look at Payment review and the ledger CSV before paying anyone.

## 6. Reconciling with the payment provider (by hand, for now)

The provider's dashboard balance will not equal "money you should still hold" exactly, because the provider deducts
its own fee and settles with a delay (about 2 working days for Paystack Kenya M-Pesa, as researched; verify in your dashboard).
Rule of thumb each week before paying out:

1. Open Admin → Money and confirm all four checks pass.
2. Download the ledger CSV for the week; its TOTAL row's *customer_paid_kes* should match the provider's list of successful M-Pesa payments for the same period (the `payment_receipt` column matches the provider's reference).
3. Prepare payouts. Send the money. Record each M-Pesa reference.

Test mode note: Paystack test payments are fake. The ledger's `payment_receipt` shows `TEST-...` for them.

## 7. What is deliberately NOT here yet

* No tax, VAT or commission lines (AFRIBOOK takes no cut of bookings).
* Refunds are not sent from the system. Resolving a payment in Payment review records a note only; the money is
  sent by hand from the provider dashboard.
* No automatic comparison against the provider's balance (no provider balance API is used).
* Business-facing earnings screen and statement download arrive with the owner dashboard (Bucket 8), built on
  `money_service.business_summary`.
* Past-period "closing" of the books (locking a week) is not implemented.
