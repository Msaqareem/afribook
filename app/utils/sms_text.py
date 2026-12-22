"""Wording of every SMS AFRIBOOK sends, as pure functions (no database, easy to test).

Rules: plain text, no emojis, one SMS = 160 GSM characters, so keep each message short. Times are the
business's wall clock in 12-hour format. Never put a payment PIN, receipt secret or link token in an SMS.
"""
from app.utils.format import kes, local_dt

MAX_LEN = 320   # two SMS parts; longer text is trimmed so one booking never costs more than two messages


def _when(starts_at) -> str:
    return local_dt(starts_at, "%a %d %b, %I:%M %p").replace(", 0", ", ")


def _fit(text: str) -> str:
    text = " ".join(text.split())
    return text if len(text) <= MAX_LEN else text[: MAX_LEN - 3].rstrip() + "..."


def booking_confirmed_customer(*, business_name, service_name, starts_at, reference, total_kes,
                               pay_at_venue=False, manage_url="") -> str:
    paid = f"Pay {kes(total_kes)} at the venue." if pay_at_venue else f"Paid {kes(total_kes)}."
    manage = f" Change or cancel: {manage_url}" if manage_url else ""
    return _fit(f"AFRIBOOK: Booking confirmed. {service_name} at {business_name}, {_when(starts_at)}. "
                f"Ref {reference}. {paid}{manage}")


def booking_reminder_customer(*, business_name, service_name, starts_at, reference, manage_url="") -> str:
    manage = f" Cancel: {manage_url}" if manage_url else ""
    return _fit(f"AFRIBOOK reminder: {service_name} at {business_name}, {_when(starts_at)}. Ref {reference}.{manage}")


def booking_new_business(*, customer_name, service_name, starts_at, reference, customer_phone="") -> str:
    who = f"{customer_name} ({customer_phone})" if customer_phone else customer_name
    return _fit(f"AFRIBOOK: New booking. {who} booked {service_name}, {_when(starts_at)}. Ref {reference}.")


def booking_cancelled_business(*, customer_name, service_name, starts_at, reference) -> str:
    return _fit(f"AFRIBOOK: Booking cancelled. {customer_name} cancelled {service_name}, {_when(starts_at)}. "
                f"Ref {reference}. The time is open again.")


def booking_cancelled_customer(*, business_name, service_name, starts_at, reference) -> str:
    return _fit(f"AFRIBOOK: Your {service_name} booking at {business_name}, {_when(starts_at)}, was cancelled "
                f"by the business. Ref {reference}. Please book another time.")


def payment_review_customer(*, business_name, total_kes) -> str:
    return _fit(f"AFRIBOOK: We received your {kes(total_kes)} payment for {business_name} but could not confirm "
                f"the booking yet. Keep your M-Pesa message. We will confirm it or refund you. Do not pay again.")


def retry_delay_minutes(attempts_so_far: int) -> int:
    """Wait before the next try after a failed send: 1, 5, 15, 60, 180 minutes (then give up)."""
    steps = (1, 5, 15, 60, 180)
    return steps[min(max(attempts_so_far - 1, 0), len(steps) - 1)]
