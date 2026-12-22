from datetime import datetime, timezone

import pytest
import requests

from app.integrations.sms.africastalking import LIVE_URL, SANDBOX_URL, AfricasTalkingSmsProvider
from app.utils import sms_text

START = datetime(2026, 11, 9, 5, 15, tzinfo=timezone.utc)      # 8:15 AM in Nairobi


def test_confirmation_text_uses_12_hour_kenya_time_and_total():
    msg = sms_text.booking_confirmed_customer(business_name="Hanyys Medical", service_name="Checkup",
                                              starts_at=START, reference="AB-H7K7KZ", total_kes=2031)
    assert "8:15 AM" in msg and "Mon 09 Nov" in msg and "AB-H7K7KZ" in msg and "KES 2,031" in msg
    assert len(msg) <= sms_text.MAX_LEN


def test_reminder_business_and_review_texts():
    assert "reminder" in sms_text.booking_reminder_customer(business_name="B", service_name="S", starts_at=START, reference="AB-1").lower()
    assert "Msa booked Checkup" in sms_text.booking_new_business(customer_name="Msa", service_name="Checkup", starts_at=START, reference="AB-1")
    review = sms_text.payment_review_customer(business_name="B", total_kes=2031)
    assert "KES 2,031" in review and "Do not pay again" in review


def test_long_text_is_trimmed_to_two_parts():
    msg = sms_text.booking_confirmed_customer(business_name="B" * 200, service_name="S" * 200, starts_at=START,
                                              reference="AB-1", total_kes=10)
    assert len(msg) <= sms_text.MAX_LEN and msg.endswith("...")


def test_no_pin_or_token_words_in_any_message():
    texts = [sms_text.booking_confirmed_customer(business_name="B", service_name="S", starts_at=START, reference="AB-1", total_kes=1),
             sms_text.payment_review_customer(business_name="B", total_kes=1)]
    assert not any("pin" in t.lower().split() or "token" in t.lower() for t in texts)


@pytest.mark.parametrize("attempts,expected", [(1, 1), (2, 5), (3, 15), (4, 60), (5, 180), (9, 180), (0, 1)])
def test_retry_delays(attempts, expected):
    assert sms_text.retry_delay_minutes(attempts) == expected


class FakeResponse:
    def __init__(self, status=200, data=None):
        self.status_code, self._data = status, data

    def json(self):
        if self._data is None:
            raise ValueError("no json")
        return self._data


class FakeHttp:
    def __init__(self, response=None, error=None):
        self.response, self.error, self.calls = response, error, []

    def post(self, url, data=None, headers=None, timeout=None):
        self.calls.append({"url": url, "data": data, "headers": headers})
        if self.error:
            raise self.error
        return self.response


def at(response=None, error=None, sandbox=True, sender=""):
    http = FakeHttp(response, error)
    return AfricasTalkingSmsProvider("sandbox", "KEY123", sender, sandbox, session=http), http


def ok_body(code=101):
    return {"SMSMessageData": {"Message": "Sent to 1/1", "Recipients": [
        {"statusCode": code, "number": "+254712345678", "status": "Success", "messageId": "ATXid_1"}]}}


def test_at_request_shape_sandbox_and_live():
    prov, http = at(FakeResponse(201, ok_body()))
    result = prov.send("+254712345678", "hello")
    assert result.ok and result.provider_message_id == "ATXid_1"
    call = http.calls[0]
    assert call["url"] == SANDBOX_URL and call["headers"]["apiKey"] == "KEY123"
    assert call["data"] == {"username": "sandbox", "to": "+254712345678", "message": "hello"}
    prov, http = at(FakeResponse(201, ok_body()), sandbox=False, sender="AFRIBOOK")
    prov.send("+254712345678", "hi")
    assert http.calls[0]["url"] == LIVE_URL and http.calls[0]["data"]["from"] == "AFRIBOOK"


@pytest.mark.parametrize("code", [100, 101, 102])
def test_at_accepts_processed_sent_queued(code):
    assert at(FakeResponse(201, ok_body(code)))[0].send("+254712345678", "x").ok


@pytest.mark.parametrize("response", [
    FakeResponse(201, ok_body(405)),                                           # insufficient balance
    FakeResponse(201, {"SMSMessageData": {"Message": "InvalidSenderId", "Recipients": []}}),
    FakeResponse(401, {}), FakeResponse(500, None), FakeResponse(201, None)])
def test_at_rejections_are_failures_not_crashes(response):
    result = at(response)[0].send("+254712345678", "x")
    assert not result.ok and result.error


def test_at_network_error():
    result = at(error=requests.ConnectionError("down"))[0].send("+254712345678", "x")
    assert not result.ok and result.error == "network error"


def test_new_texts_for_pay_at_venue_cancel_and_links():
    msg = sms_text.booking_confirmed_customer(business_name="Glow", service_name="Cut", starts_at=START,
                                              reference="AB-1", total_kes=1500, pay_at_venue=True,
                                              manage_url="https://x.test/m/abc")
    assert "Pay KES 1,500 at the venue" in msg and "https://x.test/m/abc" in msg and "Paid" not in msg
    assert "Paid KES 1,500" in sms_text.booking_confirmed_customer(
        business_name="Glow", service_name="Cut", starts_at=START, reference="AB-1", total_kes=1500)
    new = sms_text.booking_new_business(customer_name="Msa", service_name="Cut", starts_at=START, reference="AB-1",
                                        customer_phone="+254712345678")
    assert "Msa (+254712345678)" in new
    assert "cancelled" in sms_text.booking_cancelled_business(customer_name="Msa", service_name="Cut", starts_at=START, reference="AB-1").lower()
    assert "cancelled by the business" in sms_text.booking_cancelled_customer(business_name="Glow", service_name="Cut", starts_at=START, reference="AB-1")
