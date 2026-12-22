"""Pay-at-venue mode: instant confirmation, SMS to both sides, kept out of the money pages.
Needs TEST_DATABASE_URL (a separate database; tests wipe tables). Not run in the build sandbox."""
from sqlalchemy import select

from app.extensions import db
from app.models.booking import PAYMENT_MODE_VENUE, STATUS_PAID, Booking, BookingIntent
from app.models.sms import SmsMessage
from app.services import money_service, payout_service
from app.utils.timeutil import utcnow
from tests.integration.test_booking import form, hold, open_shop, ts


def _venue(app):
    app.config["BOOKING_MODE"] = "venue"


def test_venue_booking_is_confirmed_immediately_with_no_fee(app):
    _venue(app)
    open_shop(app)
    resp = hold(app)
    assert resp.status_code == 302
    with app.app_context():
        booking = db.session.scalar(select(Booking))
        assert booking is not None
        assert booking.payment_mode == PAYMENT_MODE_VENUE and booking.payment_attempt_id is None
        assert booking.fee_kes_snapshot == 0
        intent = db.session.get(BookingIntent, booking.booking_intent_id)
        assert intent.status == STATUS_PAID and intent.fee_kes_snapshot == 0


def test_venue_booking_queues_sms_for_customer_and_business(app):
    _venue(app)
    open_shop(app)
    hold(app)
    with app.app_context():
        kinds = sorted(m.kind for m in db.session.scalars(select(SmsMessage)))
        assert kinds == ["booking_confirmed_business", "booking_confirmed_customer"]


def test_same_form_twice_makes_one_booking(app):
    _venue(app)
    open_shop(app)
    hold(app)
    hold(app)
    with app.app_context():
        assert len(list(db.session.scalars(select(Booking)))) == 1


def test_second_customer_cannot_take_the_same_time(app):
    _venue(app)
    open_shop(app)
    hold(app, start=ts(10), key="key-aaaaaaaaaa")
    hold(app, start=ts(10), key="key-bbbbbbbbbb", phone="0733 222 111")
    with app.app_context():
        assert len(list(db.session.scalars(select(Booking)))) == 1


def test_venue_bookings_never_appear_in_money_or_payouts(app):
    _venue(app)
    open_shop(app)
    hold(app)
    with app.app_context():
        later = utcnow().replace(year=utcnow().year + 1)
        summary = money_service.platform_summary(later)
        assert summary["bookings"] == 0 and summary["price_total"] == 0
        assert payout_service.owed_summary(later) == []


def test_cancel_frees_the_slot_and_texts_the_owner(app):
    from app.services import booking_admin_service
    _venue(app)
    open_shop(app)
    hold(app, start=ts(10), key="key-aaaaaaaaaa")
    with app.app_context():
        booking = db.session.scalar(select(Booking))
        booking_admin_service.cancel(booking, "customer")
        assert booking.status == "cancelled"
        kinds = {m.kind for m in db.session.scalars(select(SmsMessage))}
        assert "booking_cancelled_business" in kinds
    hold(app, start=ts(10), key="key-bbbbbbbbbb", phone="0733 222 111")      # same time is bookable again
    with app.app_context():
        live = [b for b in db.session.scalars(select(Booking)) if b.status == "confirmed"]
        assert len(live) == 1


def test_owner_cannot_cancel_a_past_or_foreign_booking(app):
    from app.services import booking_admin_service
    _venue(app)
    open_shop(app)
    hold(app)
    with app.app_context():
        booking = db.session.scalar(select(Booking))
        assert booking_admin_service.get_for_business(booking.business_id + 999, booking.id) is None
        import pytest
        with pytest.raises(booking_admin_service.BookingActionError):
            booking_admin_service.cancel(booking, "owner", now=booking.starts_at)
