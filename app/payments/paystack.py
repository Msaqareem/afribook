"""Paystack adapter (M-Pesa STK Push through the Charge API, Kenya, KES).

Flow (from Paystack's documentation and two integration guides):
  * POST /charge  {email, amount (KES x 100), currency "KES", reference, mobile_money:{phone, provider:"mpesa"}}
    -> data.status "pay_offline": the customer has the prompt on their phone.
  * Paystack calls our webhook with event "charge.success"; header x-paystack-signature is
    HMAC-SHA512(raw body, secret key). We never trust the webhook alone: money is accepted only after
    GET /transaction/verify/<reference> says "success" for KES and the expected amount.
  * Failed/cancelled prompts are normally discovered by verify (reconciliation / "check now"), because
    Paystack's documentation names only charge.success.

NOT YET proven against Paystack test mode. Lines marked CHECK are the first to look at if it misbehaves.
"""
import hashlib
import hmac
import json
import logging
from urllib.parse import quote

import requests

from app.payments.base import (EVENT_CANCELLED, EVENT_FAILED, EVENT_PENDING, EVENT_SUCCEEDED, InitiateResult,
                               InvalidWebhook, PaymentEvent, PaymentProvider, ProviderUnavailable)

log = logging.getLogger(__name__)
BASE = "https://api.paystack.co"
TIMEOUT = 15
SUBUNIT = 100                       # KES amounts are sent in cents
ACCEPTED_CHARGE_STATUSES = {"pay_offline", "pending", "ongoing", "send_otp", "success"}   # CHECK
SAFE_KEYS = ("id", "status", "reference", "amount", "currency", "gateway_response", "channel", "paid_at")


def _header(headers, name: str) -> str:
    wanted = name.lower()
    for key in getattr(headers, "keys", lambda: [])():
        if key.lower() == wanted:
            return headers[key] or ""
    return ""


class PaystackProvider(PaymentProvider):
    name = "paystack"

    def __init__(self, secret_key: str, email_domain: str = "payments.example.com", session=None):
        self.secret_key = secret_key
        self.email_domain = email_domain
        self.http = session or requests

    # ---------------------------------------------------------------- helpers
    def _headers(self):
        return {"Authorization": f"Bearer {self.secret_key}", "Content-Type": "application/json"}

    @staticmethod
    def _kes(amount, currency) -> int | None:
        """Paystack cents -> whole KES. Anything unexpected becomes -1, which can never match, so it goes to review."""
        if amount in (None, ""):
            return None
        if currency and str(currency).upper() != "KES":
            return -1
        try:
            cents = int(amount)
        except (TypeError, ValueError):
            return -1
        return cents // SUBUNIT if cents % SUBUNIT == 0 else -1

    def _receipt(self, data: dict) -> str | None:
        auth = data.get("authorization") or {}
        receipt = data.get("receipt_number") or auth.get("receipt_number") or None   # CHECK: field name for M-Pesa receipts
        if receipt and self.secret_key.startswith("sk_test_"):
            # Paystack TEST mode returns the same fake receipt (10101) every time, which would trip our
            # "one receipt, one booking" database rule. Real (live) receipts are used unchanged.
            return f"TEST-{data.get('reference') or receipt}"[:40]
        return receipt

    def _event(self, data: dict, forced_status: str | None = None) -> PaymentEvent:
        status = forced_status
        gateway = (data.get("gateway_response") or "")
        if status is None:
            raw_status = (data.get("status") or "").lower()
            if raw_status == "success":
                status = EVENT_SUCCEEDED
            elif raw_status in ("failed", "reversed"):
                status = EVENT_CANCELLED if "cancel" in gateway.lower() else EVENT_FAILED
            else:
                status = EVENT_PENDING          # pending / ongoing / abandoned / unknown: never treated as money
        reference = data.get("reference")
        return PaymentEvent(
            status=status, provider_reference=reference, our_reference=reference,
            amount_kes=self._kes(data.get("amount"), data.get("currency")),
            receipt=self._receipt(data), result_code=None, description=gateway[:200] or None,
            raw={k: data.get(k) for k in SAFE_KEYS},
        )

    # ------------------------------------------------------------------ calls
    def initiate_stk(self, *, our_reference, phone_e164, amount_kes, narrative):
        payload = {
            "email": f"{our_reference.lower()}@{self.email_domain}",
            "amount": str(amount_kes * SUBUNIT),
            "currency": "KES",
            "reference": our_reference,
            "mobile_money": {"phone": phone_e164, "provider": "mpesa"},   # E.164 with "+", e.g. +254712345678
            "metadata": {"purpose": narrative[:100]},
        }
        try:
            resp = self.http.post(f"{BASE}/charge", json=payload, headers=self._headers(), timeout=TIMEOUT)
        except requests.RequestException:
            log.exception("paystack charge: network error")
            return InitiateResult(ok=False, message="We could not reach the payment service. Please try again.")
        try:
            body = resp.json()
        except ValueError:
            body = {}
        if resp.status_code >= 400 or not body.get("status"):
            # Paystack's message names the real problem (e.g. M-Pesa not enabled). It holds no secrets, so log it
            # for the developer, but show the customer only a generic sentence.
            d = body.get("data") if isinstance(body.get("data"), dict) else {}
            log.warning("paystack charge refused: HTTP %s: message=%r data.status=%r gateway_response=%r display_text=%r",
                        resp.status_code, str(body.get("message"))[:200], d.get("status"),
                        str(d.get("gateway_response"))[:200], str(d.get("display_text"))[:200])
            return InitiateResult(ok=False, message="The M-Pesa prompt could not be sent. Check the number and try again.")
        data = body.get("data") or {}
        if (data.get("status") or "").lower() not in ACCEPTED_CHARGE_STATUSES:
            log.warning("paystack charge unexpected status: %s", data.get("status"))
            return InitiateResult(ok=False, message="The M-Pesa prompt could not be sent. Please try again.")
        return InitiateResult(ok=True, provider_reference=data.get("reference") or our_reference,
                              message=data.get("display_text") or "Check your phone for the M-Pesa prompt.")

    def parse_webhook(self, body, headers):
        given = _header(headers, "x-paystack-signature").strip().lower()
        expected = hmac.new(self.secret_key.encode(), body, hashlib.sha512).hexdigest()
        if not self.secret_key or not given or not hmac.compare_digest(given, expected):
            raise InvalidWebhook("bad signature")
        try:
            payload = json.loads(body)
            assert isinstance(payload, dict)
        except (ValueError, AssertionError):
            raise InvalidWebhook("unreadable body") from None
        event_name = payload.get("event")
        data = payload.get("data") or {}
        if event_name == "charge.success":
            event = self._event(data, EVENT_SUCCEEDED)
        elif event_name == "charge.failed":
            event = self._event(data, EVENT_FAILED)
        else:
            event = PaymentEvent(status=EVENT_PENDING, raw={"event": event_name})   # not about a charge: ignored later
            return event
        event.raw["event"] = event_name
        return event

    def query_status(self, provider_reference, our_reference):
        reference = provider_reference or our_reference
        if not reference:
            return None
        try:
            resp = self.http.get(f"{BASE}/transaction/verify/{quote(reference, safe='')}",
                                 headers=self._headers(), timeout=TIMEOUT)
        except requests.RequestException:
            raise ProviderUnavailable("network") from None
        if resp.status_code >= 500:
            raise ProviderUnavailable(f"HTTP {resp.status_code}")
        if resp.status_code >= 400:
            return None        # unknown transaction (for example the customer has not acted yet)
        try:
            body = resp.json()
        except ValueError:
            raise ProviderUnavailable("bad json") from None
        data = body.get("data") or {}
        if not body.get("status") or not data:
            return None
        data.setdefault("reference", reference)
        return self._event(data)

    def verify_event(self, event):
        """Never trust a webhook alone: ask Paystack whether this reference really succeeded, for KES, and use ITS amount."""
        if event.status != EVENT_SUCCEEDED:
            return event
        confirmed = self.query_status(event.provider_reference, event.our_reference)
        if confirmed is None or confirmed.status != EVENT_SUCCEEDED:
            raise ProviderUnavailable("could not confirm payment with provider")
        return confirmed
