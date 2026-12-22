"""Money summaries (Bucket 7.5). ONE place that defines every number shown on the admin money page,
and (Bucket 8) the business dashboard, so the two can never disagree. Whole KES everywhere.
See docs/money.md for the definitions and worked examples.

For every confirmed booking:   customer paid = service price + payment fee
                               business is owed = service price (nothing is deducted)
                               fee = kept by the payment provider (customer pays it, AFRIBOOK earns nothing from it)

Each booking's service price sits in exactly ONE bucket:
    upcoming   appointment has not ended yet, not in a payout
    owed       appointment ended, not in any payout yet     (this is what you pay out next)
    in_payout  attached to a payout that is prepared but not yet marked paid
    paid_out   attached to a payout that is marked paid (has an M-Pesa reference)
    unclassified  should always be 0 (for example a cancelled payout still attached): a warning if not
"""
import csv
import io
from datetime import date, datetime, timedelta

from sqlalchemy import case, func, select

from app.extensions import db
from app.models.booking import PAYMENT_MODE_ONLINE, Booking
from app.models.business import Business
from app.models.payment import ATTEMPT_REVIEW, ATTEMPT_SUCCEEDED, PAYOUT_PAID, PAYOUT_PENDING, PaymentAttempt, Payout
from app.utils.phone import mask_phone
from app.utils.timeutil import to_nairobi, utcnow

BUCKETS = ("upcoming", "owed", "in_payout", "paid_out", "unclassified")


def _bucket_case(now: datetime):
    """SQL expression naming the bucket of a booking row (bookings LEFT JOIN payouts)."""
    return case(
        (Payout.status == PAYOUT_PAID, "paid_out"),
        (Payout.status == PAYOUT_PENDING, "in_payout"),
        ((Booking.payout_id.is_(None)) & (Booking.ends_at > now), "upcoming"),
        ((Booking.payout_id.is_(None)) & (Booking.ends_at <= now), "owed"),
        else_="unclassified")


def _bucket_sums(now: datetime, *where):
    bucket = _bucket_case(now)
    rows = db.session.execute(
        select(bucket, func.count(Booking.id), func.coalesce(func.sum(Booking.amount_kes_snapshot), 0),
               func.coalesce(func.sum(Booking.fee_kes_snapshot), 0))
        .select_from(Booking).outerjoin(Payout, Payout.id == Booking.payout_id)
        .where(Booking.payment_mode == PAYMENT_MODE_ONLINE, *where).group_by(bucket)).all()
    kes = {b: 0 for b in BUCKETS}
    count = {b: 0 for b in BUCKETS}
    fees = 0
    for name, n, price, fee in rows:
        kes[name], count[name], fees = int(price), int(n), fees + int(fee)
    return kes, count, fees


def business_summary(business_id: int, now: datetime | None = None) -> dict:
    """What one business sees: where each of its service-price shillings is. Used by the owner dashboard."""
    now = now or utcnow()
    kes, count, fees = _bucket_sums(now, Booking.business_id == business_id)
    price_total = sum(kes.values())
    return {"buckets": kes, "counts": count, "bookings": sum(count.values()), "price_total": price_total,
            "fees_paid_by_customers": fees, "customers_paid": price_total + fees}


def platform_summary(now: datetime | None = None) -> dict:
    """Everything, with two independent tie-out checks (see docs/money.md section 5)."""
    now = now or utcnow()
    kes, count, fees = _bucket_sums(now)
    price_total = sum(kes.values())
    collected = price_total + fees                 # per bookings: what customers paid for confirmed bookings

    received = int(db.session.scalar(select(func.coalesce(func.sum(PaymentAttempt.amount_kes), 0))
                                     .where(PaymentAttempt.status == ATTEMPT_SUCCEEDED)) or 0)   # per payment records
    review_open = db.session.execute(
        select(func.count(PaymentAttempt.id), func.coalesce(func.sum(PaymentAttempt.amount_kes), 0))
        .where(PaymentAttempt.status == ATTEMPT_REVIEW, PaymentAttempt.resolved_at.is_(None))).one()
    review_done = db.session.execute(
        select(func.count(PaymentAttempt.id), func.coalesce(func.sum(PaymentAttempt.amount_kes), 0))
        .where(PaymentAttempt.status == ATTEMPT_REVIEW, PaymentAttempt.resolved_at.is_not(None))).one()
    payouts_paid = db.session.execute(
        select(func.count(Payout.id), func.coalesce(func.sum(Payout.total_kes), 0)).where(Payout.status == PAYOUT_PAID)).one()
    payouts_pending = db.session.execute(
        select(func.count(Payout.id), func.coalesce(func.sum(Payout.total_kes), 0)).where(Payout.status == PAYOUT_PENDING)).one()

    checks = [
        {"name": "Every service-price shilling is in exactly one bucket",
         "ok": kes["unclassified"] == 0,
         "detail": f"unclassified = {kes['unclassified']} (must be 0)"},
        {"name": "Money received (payment records) = money behind bookings (price + fee)",
         "ok": received == collected,
         "detail": f"received {received} vs bookings {collected} (difference {received - collected})"},
        {"name": "Payouts marked paid = bookings in the paid_out bucket",
         "ok": int(payouts_paid[1]) == kes["paid_out"],
         "detail": f"payouts {int(payouts_paid[1])} vs bookings {kes['paid_out']}"},
        {"name": "Payouts prepared (pending) = bookings in the in_payout bucket",
         "ok": int(payouts_pending[1]) == kes["in_payout"],
         "detail": f"payouts {int(payouts_pending[1])} vs bookings {kes['in_payout']}"},
    ]
    return {
        "buckets": kes, "counts": count, "bookings": sum(count.values()),
        "price_total": price_total, "fees": fees, "collected": collected, "received": received,
        "review_open": {"count": int(review_open[0]), "kes": int(review_open[1])},
        "review_resolved": {"count": int(review_done[0]), "kes": int(review_done[1])},
        "payouts_paid": {"count": int(payouts_paid[0]), "kes": int(payouts_paid[1])},
        "payouts_pending": {"count": int(payouts_pending[0]), "kes": int(payouts_pending[1])},
        "checks": checks, "all_ok": all(c["ok"] for c in checks),
        "money_in_hand": collected - int(payouts_paid[1]),   # what should still sit with you, fee included
    }


def per_business(now: datetime | None = None) -> list[dict]:
    """One row per business that has any booking, newest activity not required, sorted by name."""
    now = now or utcnow()
    bucket = _bucket_case(now)
    rows = db.session.execute(
        select(Business.id, Business.name, bucket, func.count(Booking.id),
               func.coalesce(func.sum(Booking.amount_kes_snapshot), 0), func.coalesce(func.sum(Booking.fee_kes_snapshot), 0))
        .select_from(Booking).join(Business, Business.id == Booking.business_id)
        .outerjoin(Payout, Payout.id == Booking.payout_id)
        .where(Booking.payment_mode == PAYMENT_MODE_ONLINE)
        .group_by(Business.id, Business.name, bucket).order_by(Business.name)).all()
    out: dict[int, dict] = {}
    for bid, name, b, n, price, fee in rows:
        row = out.setdefault(bid, {"business_id": bid, "name": name, "bookings": 0, "fees": 0,
                                   **{k: 0 for k in BUCKETS}})
        row[b] += int(price)
        row["bookings"] += int(n)
        row["fees"] += int(fee)
    for row in out.values():
        row["price_total"] = sum(row[k] for k in BUCKETS)
    return list(out.values())


def daily(days: int = 14, now: datetime | None = None) -> list[dict]:
    """Bookings confirmed per Kenya calendar day for the last `days` days (newest first)."""
    now = now or utcnow()
    local_day = func.date(func.timezone("Africa/Nairobi", Booking.created_at))
    since = (to_nairobi(now) - timedelta(days=days - 1)).replace(hour=0, minute=0, second=0, microsecond=0)
    rows = db.session.execute(
        select(local_day, func.count(Booking.id), func.coalesce(func.sum(Booking.amount_kes_snapshot), 0),
               func.coalesce(func.sum(Booking.fee_kes_snapshot), 0))
        .where(Booking.created_at >= since, Booking.payment_mode == PAYMENT_MODE_ONLINE).group_by(local_day).order_by(local_day.desc())).all()
    return [{"day": d, "bookings": int(n), "price": int(p), "fees": int(f), "total": int(p) + int(f)}
            for d, n, p, f in rows]


def ledger_csv(start: date | None = None, end: date | None = None, business_id: int | None = None,
               now: datetime | None = None) -> str:
    """One row per confirmed booking (booked on or between start and end, Kenya dates). Phones are masked."""
    now = now or utcnow()
    bucket = _bucket_case(now)
    local_booked = func.date(func.timezone("Africa/Nairobi", Booking.created_at))
    q = (select(Booking, Business.name, bucket, Payout.status, Payout.mpesa_reference, PaymentAttempt.mpesa_receipt,
                PaymentAttempt.provider)
         .join(Business, Business.id == Booking.business_id)
         .join(PaymentAttempt, PaymentAttempt.id == Booking.payment_attempt_id)
         .outerjoin(Payout, Payout.id == Booking.payout_id)
         .where(Booking.payment_mode == PAYMENT_MODE_ONLINE).order_by(Booking.id))
    if start:
        q = q.where(local_booked >= start)
    if end:
        q = q.where(local_booked <= end)
    if business_id:
        q = q.where(Booking.business_id == business_id)
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(["booking_reference", "booked_at_eat", "appointment_start_eat", "appointment_end_eat", "business",
                "service", "customer_phone_masked", "service_price_kes", "payment_fee_kes", "customer_paid_kes",
                "bucket", "payout_id", "payout_status", "payout_mpesa_reference", "provider", "payment_receipt"])
    tp = tf = 0
    for b, business_name, bk, pstatus, pref, receipt, provider in db.session.execute(q).all():
        w.writerow([b.public_reference, to_nairobi(b.created_at).strftime("%Y-%m-%d %H:%M"),
                    to_nairobi(b.starts_at).strftime("%Y-%m-%d %H:%M"), to_nairobi(b.ends_at).strftime("%Y-%m-%d %H:%M"),
                    business_name, b.service_name_snapshot, mask_phone(b.customer_phone_snapshot),
                    b.amount_kes_snapshot, b.fee_kes_snapshot, b.amount_kes_snapshot + b.fee_kes_snapshot,
                    bk, b.payout_id or "", pstatus or "", pref or "", provider, receipt or ""])
        tp += b.amount_kes_snapshot
        tf += b.fee_kes_snapshot
    w.writerow([])
    w.writerow(["TOTAL", "", "", "", "", "", "", tp, tf, tp + tf])
    return out.getvalue()
