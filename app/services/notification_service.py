"""SMS notifications: outbox, reminders, sending with retries (Bucket 7).

How it works
  1. When something happens (a booking is confirmed, a payment needs review) the code calls an `enqueue_*`
     function INSIDE the same database transaction. The SMS is only a row in `sms_messages`.
  2. A background job (`flask run-jobs`, or `flask worker` which repeats it) calls `send_due`, which sends
     queued rows through the SMS provider, marks them sent, or retries failures after 1, 5, 15, 60, 180 minutes.
  3. `queue_reminders` adds a reminder row for confirmed bookings that start within SMS_REMINDER_HOURS_BEFORE
     (only when the booking was made earlier than that, so a same-day booking is not texted twice in a row).
Guarantees: a booking never exists without its SMS being queued; the same SMS is never queued twice
(`dedupe_key`); delivery is "at least once" (a crash between sending and saving can repeat one message);
an SMS failure never affects the booking or the payment.
"""
import logging
from datetime import datetime, timedelta

from flask import current_app
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.extensions import db
from app.integrations.sms import get_sms_provider
from app.models.booking import BOOKING_CONFIRMED, CANCEL_BY_OWNER, PAYMENT_MODE_VENUE, Booking, BookingIntent
from app.models.business import Business
from app.models.sms import (KIND_CANCELLED_BUSINESS, KIND_CANCELLED_CUSTOMER, KIND_CONFIRMED_BUSINESS, KIND_CONFIRMED_CUSTOMER, KIND_REMINDER_CUSTOMER,
                            KIND_REVIEW_CUSTOMER, SMS_FAILED, SMS_QUEUED, SMS_SENT, SmsMessage)
from app.models.user import User
from app.utils import sms_text
from app.utils.phone import mask_phone
from app.utils.timeutil import utcnow

log = logging.getLogger(__name__)
REMINDER_SCAN_LIMIT = 500


def _enqueue(key: str, kind: str, phone: str, body: str, booking_id: int | None = None,
             send_at: datetime | None = None) -> bool:
    """Queue one SMS. Returns False when this key was already queued (idempotent)."""
    values = dict(dedupe_key=key, kind=kind, to_phone=phone, body=body, booking_id=booking_id, status=SMS_QUEUED,
                  attempts=0, next_attempt_at=send_at or utcnow())
    result = db.session.execute(
        pg_insert(SmsMessage).values(**values).on_conflict_do_nothing(index_elements=["dedupe_key"]))
    return bool(result.rowcount)


# --------------------------------------------------------------------------- enqueue
def manage_url(booking: Booking) -> str:
    """Short link where the customer can see or cancel the booking ('' if APP_BASE_URL is not set)."""
    base = current_app.config.get("APP_BASE_URL") or ""
    if not base:
        return ""
    intent = db.session.get(BookingIntent, booking.booking_intent_id)
    return f"{base}/m/{intent.public_token}" if intent else ""


def _owner_phone(business: Business):
    owner = db.session.get(User, business.owner_user_id)
    return owner.phone_e164 if owner is not None and owner.phone_e164 else None


def enqueue_booking_confirmed(booking: Booking, business: Business, notify_business: bool = True) -> None:
    """Customer confirmation (always) and a heads-up to the business owner (if SMS_NOTIFY_BUSINESS)."""
    ref = booking.public_reference
    _enqueue(f"confirm-c:{ref}", KIND_CONFIRMED_CUSTOMER, booking.customer_phone_snapshot,
             sms_text.booking_confirmed_customer(
                 business_name=business.name, service_name=booking.service_name_snapshot,
                 starts_at=booking.starts_at, reference=ref,
                 total_kes=booking.amount_kes_snapshot + booking.fee_kes_snapshot,
                 pay_at_venue=booking.payment_mode == PAYMENT_MODE_VENUE, manage_url=manage_url(booking)), booking.id)
    if notify_business and current_app.config.get("SMS_NOTIFY_BUSINESS"):
        phone = _owner_phone(business)
        if phone:
            _enqueue(f"confirm-b:{ref}", KIND_CONFIRMED_BUSINESS, phone,
                     sms_text.booking_new_business(
                         customer_name=booking.customer_name_snapshot, service_name=booking.service_name_snapshot,
                         starts_at=booking.starts_at, reference=ref,
                         customer_phone=booking.customer_phone_snapshot), booking.id)


def enqueue_booking_cancelled(booking: Booking, business: Business, by: str) -> None:
    """Tell the other side: owner cancels -> customer is texted; customer cancels -> owner is texted."""
    ref = booking.public_reference
    if by == CANCEL_BY_OWNER:
        _enqueue(f"cancel-c:{ref}", KIND_CANCELLED_CUSTOMER, booking.customer_phone_snapshot,
                 sms_text.booking_cancelled_customer(
                     business_name=business.name, service_name=booking.service_name_snapshot,
                     starts_at=booking.starts_at, reference=ref), booking.id)
    elif current_app.config.get("SMS_NOTIFY_BUSINESS"):
        phone = _owner_phone(business)
        if phone:
            _enqueue(f"cancel-b:{ref}", KIND_CANCELLED_BUSINESS, phone,
                     sms_text.booking_cancelled_business(
                         customer_name=booking.customer_name_snapshot, service_name=booking.service_name_snapshot,
                         starts_at=booking.starts_at, reference=ref), booking.id)


def enqueue_payment_review(attempt, intent, business_name: str) -> None:
    """Tell the customer their money arrived but the booking is being checked (so they do not pay twice)."""
    _enqueue(f"review:{attempt.id}", KIND_REVIEW_CUSTOMER, intent.customer_phone,
             sms_text.payment_review_customer(business_name=business_name,
                                              total_kes=intent.amount_kes_snapshot + intent.fee_kes_snapshot))


def queue_reminders(now: datetime | None = None) -> int:
    """Add a reminder for confirmed bookings starting soon that were booked well in advance. Returns rows added."""
    now = now or utcnow()
    hours = current_app.config["SMS_REMINDER_HOURS_BEFORE"]
    if hours <= 0:
        return 0
    window = timedelta(hours=hours)
    rows = db.session.execute(
        select(Booking, Business).join(Business, Business.id == Booking.business_id)
        .where(Booking.status == BOOKING_CONFIRMED, Booking.starts_at > now, Booking.starts_at <= now + window,
               Booking.created_at <= Booking.starts_at - window)
        .order_by(Booking.starts_at).limit(REMINDER_SCAN_LIMIT)).all()
    added = 0
    for booking, business in rows:
        ref = booking.public_reference
        if _enqueue(f"remind-c:{ref}", KIND_REMINDER_CUSTOMER, booking.customer_phone_snapshot,
                    sms_text.booking_reminder_customer(
                        business_name=business.name, service_name=booking.service_name_snapshot,
                        starts_at=booking.starts_at, reference=ref, manage_url=manage_url(booking)), booking.id):
            added += 1
    db.session.commit()
    return added


# ---------------------------------------------------------------------------- sending
def send_due(now: datetime | None = None) -> dict:
    """Send queued messages that are due. One commit per message, so a crash cannot lose a sent mark."""
    cfg = current_app.config
    now = now or utcnow()
    provider = get_sms_provider()
    out = {"sent": 0, "retry": 0, "failed": 0}
    ids = list(db.session.scalars(
        select(SmsMessage.id).where(SmsMessage.status == SMS_QUEUED, SmsMessage.next_attempt_at <= now)
        .order_by(SmsMessage.id).limit(cfg["SMS_BATCH_SIZE"])))
    for sms_id in ids:
        sms = db.session.scalar(select(SmsMessage).where(SmsMessage.id == sms_id, SmsMessage.status == SMS_QUEUED)
                                .with_for_update(skip_locked=True))
        if sms is None:
            continue    # another worker took it
        if sms.kind == KIND_REMINDER_CUSTOMER and sms.booking_id:
            booking = db.session.get(Booking, sms.booking_id)
            if booking is None or booking.starts_at <= now or booking.status != BOOKING_CONFIRMED:
                sms.status, sms.last_error = SMS_FAILED, "no longer needed"
                db.session.commit()
                out["failed"] += 1
                continue
        sms.attempts += 1
        try:
            result = provider.send(sms.to_phone, sms.body)
        except Exception:    # an adapter bug must not stop the batch
            log.exception("sms provider crashed for sms %s", sms.id)
            result = None
        if result is not None and result.ok:
            sms.status, sms.sent_at, sms.provider_message_id, sms.last_error = SMS_SENT, now, result.provider_message_id, None
            out["sent"] += 1
        else:
            sms.last_error = ((result.error if result else "provider error") or "error")[:120]
            if sms.attempts >= cfg["SMS_MAX_ATTEMPTS"]:
                sms.status = SMS_FAILED
                out["failed"] += 1
                log.warning("sms %s gave up after %s attempts to %s: %s", sms.id, sms.attempts,
                            mask_phone(sms.to_phone), sms.last_error)
            else:
                sms.next_attempt_at = now + timedelta(minutes=sms_text.retry_delay_minutes(sms.attempts))
                out["retry"] += 1
        db.session.commit()
    return out


# ------------------------------------------------------------------------ all jobs
def run_jobs(now: datetime | None = None) -> dict:
    """One pass of every background job. Each job is isolated: one failing does not stop the others."""
    from app.services import booking_service, payment_service

    result = {}
    jobs = (
        ("expired_holds", lambda: booking_service.expire_holds()),
        ("payments", lambda: payment_service.reconcile_pending()),
        ("reminders_queued", lambda: queue_reminders(now)),
        ("sms", lambda: send_due(now)),
    )
    for name, job in jobs:
        try:
            result[name] = job()
        except Exception:
            db.session.rollback()
            log.exception("background job '%s' failed", name)
            result[name] = "ERROR (see log)"
    return result


# ----------------------------------------------------------------------- admin view
def recent_messages(limit: int = 100) -> list[SmsMessage]:
    return list(db.session.scalars(select(SmsMessage).order_by(SmsMessage.id.desc()).limit(limit)))


def counts() -> dict:
    from sqlalchemy import func
    rows = db.session.execute(select(SmsMessage.status, func.count()).group_by(SmsMessage.status)).all()
    base = {SMS_QUEUED: 0, SMS_SENT: 0, SMS_FAILED: 0}
    base.update({k: v for k, v in rows})
    return base
