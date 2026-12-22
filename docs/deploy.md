# Deploying AFRIBOOK (Render + Supabase)

AFRIBOOK = one web service. SMS, reminders and housekeeping run inside it (`RUN_BACKGROUND_JOBS=true`),
so you do **not** need a second "worker" service.

## 0. Before you start
1. Make the GitHub repo **private** (Settings > Danger Zone > Change visibility).
2. Africa's Talking: create/verify a **live** app, top up (KES 200 is enough to start), note the app
   **username** and **API key**. Apply for a sender ID (e.g. AFRIBOOK) - it takes days; until approved, SMS
   shows a shared sender, which is fine for the pilot.
3. Supabase: Project Settings > Database > Connection string. Use the **Session pooler** string
   (works from Render; the direct one is IPv6-only). Replace `[YOUR-PASSWORD]`.

## 1. Create the service
Render dashboard > New > Blueprint > choose the repo. It reads `render.yaml`. Fill in:

| Variable | Value |
|---|---|
| `DATABASE_URL` | Supabase pooler connection string |
| `AT_USERNAME` | your live Africa's Talking app username (NOT `sandbox`) |
| `AT_API_KEY` | the live app's API key |
| `AT_SENDER_ID` | approved sender ID, or leave empty |
| `APP_BASE_URL` | `https://<your-service>.onrender.com` (no trailing slash) |
| `SUPPORT_CONTACT` | an email or phone shown on Terms/Privacy |

`SECRET_KEY` is generated for you. Never paste keys into chat or commit them.

The first deploy runs `flask db upgrade` (creates all tables) automatically.
If your plan has no pre-deploy command, run `flask db upgrade` once from your own PC with `DATABASE_URL`
set to the same Supabase string.

## 2. Create your admin
From your PC (with `.env` pointing at the same database):
```
python -m flask create-admin
```

## 3. Smoke test (10 minutes)
1. Open `https://<service>.onrender.com/health` -> `{"status":"ok"}`.
2. Sign up as an owner with a real phone (you get an OTP SMS: this proves live SMS works).
3. Add a business, one service, opening hours. Open your public page on your phone.
4. Book a time with a second phone number. Both phones should get an SMS within about 30 seconds.
5. Cancel from the SMS link. The owner gets an SMS and the time reopens.
6. Admin > SMS shows every message and any error.

## 4. If SMS does not arrive
Admin > SMS > "Last error":
* `HTTP 401`: wrong `AT_USERNAME` or `AT_API_KEY` (live username, live key, `AT_SANDBOX=false`).
* `HTTP 403`/insufficient balance: top up.
* Nothing queued: check the Render logs for `background jobs started`.

## 5. Production notes
* Keep the service **always-on** (Starter). Free plans sleep and stop sending reminders.
* Supabase free projects pause after a week of no use; use the project at least weekly or upgrade.
* Turn on Supabase backups (Pro) before you have paying customers.
* The pages load Tailwind from a CDN. That is fine for the pilot; compile it before heavy traffic.
