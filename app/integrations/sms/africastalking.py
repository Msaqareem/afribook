"""Africa's Talking SMS adapter (written from the public API; NOT yet proven against your account).

Request:  POST https://api.africastalking.com/version1/messaging        (sandbox host: api.sandbox.africastalking.com)
          headers: apiKey: <key>, Accept: application/json; form fields: username, to, message, [from]
Response: {"SMSMessageData": {"Message": "...", "Recipients": [{"statusCode": 101, "number": "+254...",
           "status": "Success", "messageId": "ATXid_..."}]}}
statusCode 100 = Processed, 101 = Sent, 102 = Queued: all count as accepted. Anything else is a failure
(for example 401 InvalidSenderId, 403 InvalidPhoneNumber, 405 InsufficientBalance...).
The sandbox does not deliver real SMS: messages appear in the Africa's Talking dashboard simulator.
Lines marked CHECK are the first places to look if the first real send misbehaves.
"""
import logging

import requests

from app.integrations.sms.provider import SmsProvider, SmsResult
from app.utils.phone import mask_phone

log = logging.getLogger(__name__)
LIVE_URL = "https://api.africastalking.com/version1/messaging"
SANDBOX_URL = "https://api.sandbox.africastalking.com/version1/messaging"
ACCEPTED_CODES = {100, 101, 102}   # CHECK
TIMEOUT = 15


class AfricasTalkingSmsProvider(SmsProvider):
    def __init__(self, username: str, api_key: str, sender_id: str = "", sandbox: bool = True, session=None):
        self.username, self.api_key, self.sender_id, self.sandbox = username, api_key, sender_id, sandbox
        self.http = session or requests

    @property
    def url(self) -> str:
        return SANDBOX_URL if self.sandbox else LIVE_URL

    def send(self, to_e164: str, message: str) -> SmsResult:
        data = {"username": self.username, "to": to_e164, "message": message}
        if self.sender_id:
            data["from"] = self.sender_id
        headers = {"apiKey": self.api_key, "Accept": "application/json"}
        try:
            resp = self.http.post(self.url, data=data, headers=headers, timeout=TIMEOUT)
        except requests.RequestException:
            log.warning("africastalking: network error sending to %s", mask_phone(to_e164))
            return SmsResult(ok=False, error="network error")
        try:
            body = resp.json()
        except ValueError:
            body = {}
        if resp.status_code >= 400:
            log.warning("africastalking: HTTP %s", resp.status_code)
            return SmsResult(ok=False, error=f"HTTP {resp.status_code}")
        recipients = ((body.get("SMSMessageData") or {}).get("Recipients")) or []
        if not recipients:
            # AT answers 201 with no recipients when it rejects the request (bad sender id, no balance...).
            note = str((body.get("SMSMessageData") or {}).get("Message") or "no recipients")[:100]
            log.warning("africastalking: not accepted: %s", note)
            return SmsResult(ok=False, error=note)
        first = recipients[0]
        try:
            code = int(first.get("statusCode"))
        except (TypeError, ValueError):
            code = -1
        if code not in ACCEPTED_CODES:
            status = str(first.get("status") or code)[:60]
            log.warning("africastalking: recipient %s rejected: %s", mask_phone(to_e164), status)
            return SmsResult(ok=False, error=status)
        return SmsResult(ok=True, provider_message_id=first.get("messageId"))
