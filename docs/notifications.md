# SMS notifications and background jobs (Bucket 7)

## 1. What gets texted

| Message | To | When | Setting |
|---|---|---|---|
| Booking confirmed (service, business, date and time, reference, amount paid) | Customer | The moment a payment becomes a confirmed booking | always |
| New booking (customer name, service, date and time, reference) | Business owner's login phone | Same moment | `SMS_NOTIFY_BUSINESS` (default on) |
| Reminder | Customer | `SMS_REMINDER_HOURS_BEFORE` (default 24) before the appointment, **only if the booking was made earlier than that** (a same-day booking is not texted twice) | set `0` to disable |
| "We received your payment but could not confirm the booking yet. Keep your M-Pesa message. Do not pay again." | Customer | A payment goes to the review queue | always |

Texts are plain, one or two SMS parts (hard limit 320 characters, trimmed with "..."), times in 12-hour Kenya time,
no emojis, no PIN or links. Wording lives in `app/utils/sms_text.py`. Password-reset OTP texts (Bucket 2) still send
immediately through the same provider and are not queued.

## 2. How it works (the outbox pattern)

```
payment confirmed ──(same database transaction)──▶ booking row + sms_messages row (status queued)
                                                              │
background job `send_due` ─ every ~30 s ────────────────────▶ provider.send()  → sent / retry later / gave up
```
* **No booking without its SMS queued, and no SMS for a rolled-back booking**, because both rows are written in one transaction.
* **Never twice:** each message has a unique `dedupe_key` (for example `confirm-c:AB-H7K7KZ`). Queueing again does nothing.
* **Retries:** a failed send is retried after 1, 5, 15, 60 and 180 minutes; after `SMS_MAX_ATTEMPTS` (5) it is marked
  `failed` and stays visible on Admin → SMS. A failed SMS never affects the booking or the payment.
* **Delivery is "at least once":** if the app crashes after the provider accepted a message but before it was saved
  as sent, that one message can be sent again. Rare and harmless.
* **Stale reminders are dropped:** a reminder still queued after the appointment started is marked failed ("too late to remind").
* **Several workers are safe:** rows are claimed with `FOR UPDATE SKIP LOCKED`.

## 3. Background jobs (the "worker")

| Command | What it does |
|---|---|
| `flask worker` | Runs **all** jobs forever, every 30 s (`--interval N`). Leave it running next to `flask run`. Ctrl+C stops it. |
| `flask run-jobs` | One pass of all jobs, then exits (good for a scheduler/cron). |
| `flask send-sms` | Only send due SMS. |
| `flask queue-reminders` | Only queue reminders. |
| `flask expire-holds`, `flask reconcile-payments` | Bucket 5/6 jobs, also run by the worker. |

One pass of `run-jobs` does, in order: expire old holds → ask the payment provider about overdue payments → queue
reminders → send due SMS. Each job is isolated: if one crashes it is logged and the next still runs.

**What happens if the worker is not running:** bookings and payments still work. Confirmation SMS wait in the queue
(Admin → SMS shows "queued", with a warning) and go out when the worker starts. Expired holds are still released
lazily when someone views a slot, and the customer's payment page still checks the provider itself after 60 s.

## 4. Africa's Talking setup (sandbox first)

1. Log in at Africa's Talking, switch to the **Sandbox** app. Username is exactly `sandbox`.
2. Settings → API Key: generate one. **Put it only in your private `.env`, never in chat.**
3. `.env`:
   ```
   SMS_PROVIDER=africastalking
   AT_USERNAME=sandbox
   AT_API_KEY=<your sandbox key>
   AT_SANDBOX=true
   ```
   Restart `flask run` and start `flask worker` in a third PowerShell window.
4. Make a booking and pay (Paystack test number). Within about 30 s Admin → SMS shows the messages as **sent**.
5. **The sandbox does not deliver real SMS.** Open the sandbox's *SMS → Simulator / Outbox* in the Africa's Talking dashboard
   to see them. (To see the text on your own screen instead, use `SMS_PROVIDER=mock` and `MOCK_SMS_ECHO=true`.)
6. Sandbox simulator phone numbers: use the Kenyan number you registered the booking with; the simulator accepts any number.

Going live later: create a live app, put its username and key in the production environment, set `AT_SANDBOX=false`,
top up balance, and optionally ask for an approved Sender ID (`AT_SENDER_ID`, takes time; until then messages come
from a shared number). Production refuses to start with the mock provider, with sandbox on, or without credentials.

## 5. Settings

| Setting | Default | Meaning |
|---|---|---|
| `SMS_PROVIDER` | `mock` | `mock` or `africastalking` |
| `AT_USERNAME`, `AT_API_KEY` | empty | Africa's Talking credentials (`sandbox` username for the sandbox) |
| `AT_SENDER_ID` | empty | Optional approved sender name |
| `AT_SANDBOX` | `true` | Sandbox host; **must be `false` in production** |
| `SMS_REMINDER_HOURS_BEFORE` | `24` | `0` disables reminders |
| `SMS_NOTIFY_BUSINESS` | `true` | Text the owner on each new booking |
| `SMS_MAX_ATTEMPTS` | `5` | Sends tried before giving up |
| `SMS_BATCH_SIZE` | `50` | Messages sent per pass |

## 6. Admin → SMS (`/admin/sms`)

Counts of queued / sent / gave up, and the last 100 messages (time, kind, masked phone, status, tries, last error).
Message text is not shown (it contains customer names). Logs never contain message text or full phone numbers.

## 7. Known limits / not built

* The Africa's Talking adapter is written from the public API description and is **not yet proven** against your account.
  Lines marked `CHECK` in `app/integrations/sms/africastalking.py` are where to look if the first real send fails
  (status codes accepted: 100, 101, 102).
* No delivery reports (we know the provider *accepted* a message, not that the phone received it).
* No incoming SMS, no opt-out handling, no per-business sender names.
* No cancellation or rescheduling SMS because those flows do not exist yet.
* SMS cost per message is not tracked in the database (Africa's Talking's dashboard shows it).
* The worker is a simple loop; on a server run it under a process manager so it restarts if it crashes.
