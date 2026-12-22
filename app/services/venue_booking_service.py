"""Pay-at-venue bookings (BOOKING_MODE=venue): the slot is confirmed straight away, no online payment.

The customer pays the business at the appointment, so AFRIBOOK never holds this money and these bookings are
kept out of the money pages and payouts (bookings.payment_mode = 'venue'). Everything else is unchanged:
the same hold + advisory lock + database no-overlap rule protect against double booking, and the confirmation
SMS rows are written in the same transaction as the booking (no booking without its SMS).
"""
import logging
from datetime import datetime, time, timedelta

from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError

from app.extensions import db
from app.models.booking import (BOOKING_CONFIRMED, PAYMENT_MODE_VENUE, STATUS_PAID, STATUS_PENDING, Booking,
                                BookingIntent)
from app.models.business import Business
from app.services import availability_service, booking_service, notification_service
from app.services.payment_service import _new_reference
from app.utils.slots import overlaps
from app.utils.timeutil import utcnow

log = logging.getLogger(__name__)


def confirm_at_venue(intent: BookingIntent, now: datetime | None = None, notify_business: bool = True) -> Booking:
    """Turn a fresh hold into a confirmed booking. Safe to call twice (returns the existing booking).

    Raises booking_service.SlotUnavailable if the hold ended or the time was taken meanwhile.
    """
    now = now or utcnow()
    business = db.session.get(Business, intent.business_id)
    tz = availability_service._business_tz(business)
    local_day = intent.starts_at.astimezone(tz).date()
    try:
        db.session.execute(text("SELECT pg_advisory_xact_lock(CAST(:a AS integer), CAST(:b AS integer))"),
                           {"a": business.id, "b": local_day.toordinal()})
        db.session.refresh(intent)
        existing = db.session.scalar(select(Booking).where(Booking.booking_intent_id == intent.id))
        if existing is not None:
            db.session.rollback()
            return existing
        if booking_service.effective_status(intent, now) != STATUS_PENDING:
            db.session.rollback()
            raise booking_service.SlotUnavailable("This time is no longer held. Please choose a time again.")

        day_start = datetime.combine(local_day, time.min, tzinfo=tz)
        taken = availability_service.busy_intervals(
            business.id, day_start, day_start + timedelta(days=1), now, exclude_intent_id=intent.id)
        if any(overlaps(intent.starts_at, intent.ends_at, start, end) for start, end in taken):
            db.session.rollback()
            raise booking_service.SlotUnavailable("Sorry, that time was just taken. Please choose another.")

        intent.status = STATUS_PAID          # "paid" in the intent's vocabulary means "confirmed"
        db.session.flush()
        booking = Booking(
            public_reference=_new_reference(), booking_intent_id=intent.id, payment_attempt_id=None,
            payment_mode=PAYMENT_MODE_VENUE, business_id=intent.business_id, service_id=intent.service_id,
            customer_name_snapshot=intent.customer_name, customer_phone_snapshot=intent.customer_phone,
            service_name_snapshot=intent.service_name_snapshot,
            duration_minutes_snapshot=intent.duration_minutes_snapshot,
            amount_kes_snapshot=intent.amount_kes_snapshot, fee_kes_snapshot=0,
            starts_at=intent.starts_at, ends_at=intent.ends_at, status=BOOKING_CONFIRMED)
        db.session.add(booking)
        db.session.flush()                    # the database overlap rule fires here, before any SMS is queued
        notification_service.enqueue_booking_confirmed(booking, business, notify_business=notify_business)
        db.session.commit()
        return booking
    except IntegrityError as exc:
        db.session.rollback()
        log.warning("venue booking refused by the database: %s", str(getattr(exc, "orig", exc))[:300])
        existing = db.session.scalar(select(Booking).where(Booking.booking_intent_id == intent.id))
        if existing is not None:
            return existing                   # a double-click created it a moment ago
        raise booking_service.SlotUnavailable("Sorry, that time was just taken. Please choose another.") from None
