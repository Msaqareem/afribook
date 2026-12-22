"""What a business owner (and a customer) can do with a confirmed booking: see, cancel, mark no-show/done,
add one by hand. Every change to a calendar takes the same per-business-per-day advisory lock as booking."""
import logging
import secrets
from datetime import datetime, timedelta

from sqlalchemy import func, select, text

from app.extensions import db
from app.models.booking import (BOOKING_CANCELLED, BOOKING_COMPLETED, BOOKING_CONFIRMED, BOOKING_NO_SHOW,
                                PAYMENT_MODE_VENUE, Booking, BookingIntent)
from app.models.business import Business
from app.services import availability_service, booking_service, notification_service, venue_booking_service
from app.utils.timeutil import utcnow

log = logging.getLogger(__name__)

SCOPES = ("today", "upcoming", "past")
PAGE_LIMIT = 200


class BookingActionError(Exception):
    """A safe, customer/owner-readable reason an action was refused."""


def _lock(business_id: int, starts_at, business: Business) -> None:
    day = starts_at.astimezone(availability_service._business_tz(business)).date()
    db.session.execute(text("SELECT pg_advisory_xact_lock(CAST(:a AS integer), CAST(:b AS integer))"),
                       {"a": business_id, "b": day.toordinal()})


def get_for_business(business_id: int, booking_id) -> Booking | None:
    if not str(booking_id).isdigit():
        return None
    booking = db.session.get(Booking, int(booking_id))
    return booking if booking is not None and booking.business_id == business_id else None


def booking_for_intent(intent: BookingIntent) -> Booking | None:
    return db.session.scalar(select(Booking).where(Booking.booking_intent_id == intent.id))


# ------------------------------------------------------------------------------- actions
def cancel(booking: Booking, by: str, now: datetime | None = None) -> Booking:
    """Cancel a confirmed, future booking. The time slot opens up again and the other side is texted."""
    now = now or utcnow()
    business = db.session.get(Business, booking.business_id)
    _lock(business.id, booking.starts_at, business)
    db.session.refresh(booking)
    if booking.status == BOOKING_CANCELLED:
        db.session.rollback()
        return booking                                            # already done: repeating changes nothing
    if booking.status != BOOKING_CONFIRMED:
        db.session.rollback()
        raise BookingActionError("This booking can no longer be cancelled.")
    if booking.payment_mode != PAYMENT_MODE_VENUE:
        db.session.rollback()
        raise BookingActionError("This booking was paid online, so it needs a refund. Please contact support.")
    if booking.starts_at <= now:
        db.session.rollback()
        raise BookingActionError("This appointment has already started, so it cannot be cancelled.")
    booking.status, booking.cancelled_at, booking.cancelled_by = BOOKING_CANCELLED, now, by
    db.session.flush()
    notification_service.enqueue_booking_cancelled(booking, business, by)
    db.session.commit()
    return booking


def _finish(booking: Booking, new_status: str, now: datetime | None = None) -> Booking:
    now = now or utcnow()
    db.session.refresh(booking)
    if booking.status == new_status:
        return booking
    if booking.status != BOOKING_CONFIRMED:
        raise BookingActionError("Only a confirmed booking can be changed this way.")
    if booking.starts_at > now:
        raise BookingActionError("You can do this once the appointment time has started.")
    booking.status = new_status
    if new_status == BOOKING_COMPLETED:
        booking.completed_at = now
    db.session.commit()
    return booking


def mark_no_show(booking: Booking, now: datetime | None = None) -> Booking:
    return _finish(booking, BOOKING_NO_SHOW, now)


def mark_completed(booking: Booking, now: datetime | None = None) -> Booking:
    return _finish(booking, BOOKING_COMPLETED, now)


def create_manual(business: Business, service_id, start_raw, name, phone, now: datetime | None = None) -> Booking:
    """Owner adds a booking by hand (customer phoned, walked in). Same rules and protection as online booking;
    the customer is texted, the owner is not (they just made it)."""
    intent = booking_service.create_hold(business, service_id, start_raw, name, phone,
                                         secrets.token_hex(16), now=now)
    return venue_booking_service.confirm_at_venue(intent, now=now, notify_business=False)


# ------------------------------------------------------------------------------- lists and numbers
def _day_bounds(now: datetime, business: Business):
    tz = availability_service._business_tz(business)
    local = now.astimezone(tz)
    start = local.replace(hour=0, minute=0, second=0, microsecond=0)
    return start, start + timedelta(days=1)


def list_bookings(business: Business, scope: str, now: datetime | None = None) -> list[Booking]:
    now = now or utcnow()
    day_start, day_end = _day_bounds(now, business)
    q = select(Booking).where(Booking.business_id == business.id)
    if scope == "today":
        q = q.where(Booking.starts_at >= day_start, Booking.starts_at < day_end, Booking.status != BOOKING_CANCELLED)
        q = q.order_by(Booking.starts_at)
    elif scope == "past":
        q = q.where(Booking.starts_at < day_start).order_by(Booking.starts_at.desc())
    else:
        q = q.where(Booking.starts_at >= day_end, Booking.status != BOOKING_CANCELLED).order_by(Booking.starts_at)
    return list(db.session.scalars(q.limit(PAGE_LIMIT)))


def stats(business: Business, now: datetime | None = None) -> dict:
    """Numbers shown on the owner dashboard. 'repeat' = customers (by phone) with 2+ bookings this month."""
    now = now or utcnow()
    tz = availability_service._business_tz(business)
    local = now.astimezone(tz)
    day_start, day_end = _day_bounds(now, business)
    month_start = local.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    live = Booking.status != BOOKING_CANCELLED

    def count(*where):
        return int(db.session.scalar(select(func.count()).select_from(Booking)
                                     .where(Booking.business_id == business.id, *where)) or 0)

    month = (Booking.starts_at >= month_start,)
    per_phone = (select(Booking.customer_phone_snapshot, func.count().label("n"))
                 .where(Booking.business_id == business.id, live, *month)
                 .group_by(Booking.customer_phone_snapshot).subquery())
    repeat = int(db.session.scalar(select(func.count()).select_from(per_phone).where(per_phone.c.n >= 2)) or 0)
    customers = int(db.session.scalar(select(func.count()).select_from(per_phone)) or 0)
    return {
        "today": count(Booking.starts_at >= day_start, Booking.starts_at < day_end, live),
        "upcoming": count(Booking.starts_at >= day_end, Booking.status == BOOKING_CONFIRMED),
        "month": count(*month, live),
        "month_cancelled": count(*month, Booking.status == BOOKING_CANCELLED),
        "month_no_show": count(*month, Booking.status == BOOKING_NO_SHOW),
        "month_customers": customers, "month_repeat": repeat,
        "month_label": local.strftime("%B %Y"),
    }
