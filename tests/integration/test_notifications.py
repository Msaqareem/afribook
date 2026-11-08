"""Outbox, reminders, retries and the money numbers (need TEST_DATABASE_URL; not run in the build sandbox)."""
from datetime import timedelta

from sqlalchemy import select

from app.extensions import db
from app.models.booking import Booking
from app.models.business import Business
from app.models.sms import SMS_FAILED, SMS_QUEUED, SMS_SENT, SmsMessage
from app.services import money_service, notification_service, payout_service
from app.utils.timeutil import utcnow
from tests.integration.test_booking import open_shop, ts
from tests.integration.test_payments import paid_booking
from tests.integration.test_payouts import set_destination


def confirmed_booking(app):
    """A shop with hours and a payout destination, one booking paid through the mock provider."""
    owner = open_shop(app)
    set_destination(owner)
    paid_booking(app, start=ts(10))
    return db.session.scalar(select(Booking).order_by(Booking.id.desc()))


def _messages():
    return list(db.session.query(SmsMessage).order_by(SmsMessage.id))


def test_confirmed_booking_queues_customer_and_business_sms(app):
    with app.app_context():
        booking = confirmed_booking(app)
        kinds = sorted(m.kind for m in _messages())
        assert kinds == ["booking_confirmed_business", "booking_confirmed_customer"]
        assert all(m.booking_id == booking.id and m.status == SMS_QUEUED for m in _messages())


def test_sending_marks_sent_and_is_not_repeated(app):
    with app.app_context():
        confirmed_booking(app)
        first = notification_service.send_due()
        second = notification_service.send_due()
        assert first["sent"] == 2 and second["sent"] == 0
        assert all(m.status == SMS_SENT for m in _messages())


def test_failed_send_is_retried_with_backoff_then_gives_up(app):
    with app.app_context():
        confirmed_booking(app)
        provider = app.extensions["sms_provider"]
        app.config["SMS_MAX_ATTEMPTS"] = 2
        provider.fail_next = True
        now = utcnow()
        notification_service.send_due(now)
        failed = [m for m in _messages() if m.attempts == 1 and m.status == SMS_QUEUED]
        assert failed and failed[0].next_attempt_at > now           # waits before retrying
        provider.fail_next = True
        notification_service.send_due(now + timedelta(minutes=2))
        assert any(m.status == SMS_FAILED for m in _messages())


def test_queueing_twice_does_not_duplicate(app):
    with app.app_context():
        booking = confirmed_booking(app)
        business = db.session.get(Business, booking.business_id)
        notification_service.enqueue_booking_confirmed(booking, business)
        db.session.commit()
        assert len(_messages()) == 2


def test_reminder_only_for_bookings_made_well_ahead(app):
    with app.app_context():
        booking = confirmed_booking(app)
        window = timedelta(hours=app.config["SMS_REMINDER_HOURS_BEFORE"])
        booking.created_at = booking.starts_at - window - timedelta(hours=1)
        db.session.commit()
        assert notification_service.queue_reminders(booking.starts_at - window + timedelta(minutes=1)) == 1
        assert notification_service.queue_reminders(booking.starts_at - window + timedelta(minutes=2)) == 0   # idempotent


def test_no_reminder_when_booked_inside_the_window(app):
    with app.app_context():
        booking = confirmed_booking(app)
        booking.created_at = booking.starts_at - timedelta(hours=2)
        db.session.commit()
        assert notification_service.queue_reminders(booking.starts_at - timedelta(hours=1)) == 0


def test_run_jobs_survives_one_job_failing(app, monkeypatch):
    with app.app_context():
        from app.services import booking_service
        monkeypatch.setattr(booking_service, "expire_holds", lambda: 1 / 0)
        result = notification_service.run_jobs()
        assert "ERROR" in result["expired_holds"] and "sms" in result


# ------------------------------------------------------------------------------ money
def test_money_buckets_and_all_checks_pass_for_one_paid_booking(app):
    with app.app_context():
        booking = confirmed_booking(app)
        s = money_service.platform_summary(now=booking.starts_at - timedelta(days=1))
        price, fee = booking.amount_kes_snapshot, booking.fee_kes_snapshot
        assert s["buckets"]["upcoming"] == price and s["buckets"]["owed"] == 0
        assert s["collected"] == price + fee and s["fees"] == fee and s["received"] == price + fee
        assert s["all_ok"], s["checks"]
        later = money_service.platform_summary(now=booking.ends_at + timedelta(hours=1))
        assert later["buckets"]["owed"] == price and later["all_ok"]


def test_money_moves_through_payout_buckets_and_stays_balanced(app):
    with app.app_context():
        booking = confirmed_booking(app)
        after = booking.ends_at + timedelta(hours=1)
        payout = payout_service.create_payout(booking.business_id, None, now=after)
        s = money_service.platform_summary(now=after)
        assert s["buckets"]["in_payout"] == booking.amount_kes_snapshot and s["all_ok"], s["checks"]
        payout_service.mark_paid(payout.id, "SJK1ABC234", now=after)
        s = money_service.platform_summary(now=after)
        assert s["buckets"]["paid_out"] == booking.amount_kes_snapshot and s["all_ok"], s["checks"]
        assert s["money_in_hand"] == booking.fee_kes_snapshot          # only the fee is left with you
        mine = money_service.business_summary(booking.business_id, now=after)
        assert mine["buckets"]["paid_out"] == booking.amount_kes_snapshot and mine["customers_paid"] == s["collected"]


def test_cancelled_payout_returns_money_to_owed(app):
    with app.app_context():
        booking = confirmed_booking(app)
        after = booking.ends_at + timedelta(hours=1)
        payout = payout_service.create_payout(booking.business_id, None, now=after)
        payout_service.cancel_payout(payout.id)
        s = money_service.platform_summary(now=after)
        assert s["buckets"]["owed"] == booking.amount_kes_snapshot and s["all_ok"], s["checks"]


def test_ledger_csv_has_masked_phone_and_totals(app):
    with app.app_context():
        booking = confirmed_booking(app)
        text = money_service.ledger_csv()
        assert booking.public_reference in text and "TOTAL" in text
        assert booking.customer_phone_snapshot not in text           # masked
