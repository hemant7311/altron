# ALTRON V20 — Private Interview Manager & Google Calendar Integration

## Implemented in this local package

- New private, responsive **Interviews** dashboard with IST scheduling form, linked recruiter message ID, local conflict checks, owner approval, audit history, local-only reminders and optional Google sync.
- Input validation: timestamp with UTC offset matching selected IANA time zone, meeting link HTTPS, 15 minute–4 hour duration, future-only, 2-year horizon, deduplication of message-linked requests.
- A separate owner consent check is required to create each Google event; employee/recruiter messages are never sent.
- Google Calendar v3 Free/Busy query before event insert. After insert, GET read-back must match provider ID, UTC start/end, status=confirmed and private ALTRON request ID before the dashboard shows `GOOGLE_CONFIRMED`.
- On any uncertain POST or read-back failure, status is `OUTCOME_UNKNOWN` and **no automatic retry** is allowed. Manually reconcile with Google Calendar to avoid duplicates.
- Rescheduling a local draft/approval revokes prior owner consent and reminders; confirmed or uncertain remote events cannot be changed locally.
- Approved local appointments generate private dashboard reminders (24h, 1h, 15min if applicable). Worker marks due reminders; no push/SMS/WhatsApp/email notifications.
- Previous V19 code (contact safety, job review, media, animation, voice) was preserved. No real calendar events were created during development.

## Test results

- V19 old modules: **269/269** tests passed individually in separate regression batches (monolithic suite timed out due to environment restrictions).
- V20 new features: **24/24** tests passed (all Google responses simulated, no live OAuth token).
- Local test total: **293** tests passed across individual groups.
- `node --check altron_web/static/ui.js`: passed.
- ZIP extracted-file SHA-256 verification: results in `V20_ZIP_VERIFICATION.txt` (if present).

## Scope limitations

- Google OAuth credential acquisition/refresh, real account calendar synchronization and browser visual QA are not verified.
- No automatic replies, invitations, calls, SMS, real WhatsApp/email notifications or hosted 24/7 operation in this package.
- Interview request times are entered by the owner; automatic semantic extraction from arbitrary messages is not available.
- **Never** deploy this unreviewed local development package to the public internet.

## Google Calendar setup (optional, requires authorized OAuth)

```bash
export ALTRON_GOOGLE_CALENDAR_ACCESS_TOKEN='<your valid owner-authorized short-lived token>'
export ALTRON_GOOGLE_CALENDAR_ID='primary'
```

The token must have sufficient Calendar API permissions for Free/Busy and event creation/readback (for example appropriate `calendar.events`/`calendar.events.freebusy` access). Never commit tokens to source control or ZIP. Use a suitable secure OAuth token refresh layer for production; V20 does not yet implement one.

Reference documentation: https://developers.google.com/workspace/calendar/api/v3/reference/freebusy/query and https://developers.google.com/workspace/calendar/api/v3/reference/events/insert and https://developers.google.com/workspace/calendar/api/v3/reference/events/get

## How to run locally

```bash
pip install -r requirements.txt
export ALTRON_SETUP_TOKEN="$(python -c 'import secrets; print(secrets.token_urlsafe(40))')"
export ALTRON_DATA_DIR="$(pwd)/private_data"
export ALTRON_SECURE_COOKIES=0  # localhost HTTP ONLY
python -m uvicorn altron_web.app:app --host 127.0.0.1 --port 8765
```

Open `http://127.0.0.1:8765`, complete first-run private admin setup and select Interviews. To process reminders continuously while your computer is running:

```bash
ALTRON_WORKER_ENABLED=1 python -m altron_web.worker
```

Use HTTPS, secure cookies, persistent authentication controls, monitoring and backups for any eventual production use.
