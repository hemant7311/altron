# ALTRON V21 — Local Notification Center & Hindi/Hinglish Voice Briefings

## Added in V21

- Authenticated **Notifications** tab showing live local approval requests, imported recruiter/company/personal messages, due interview reminders, and failed local tasks. These are sourced from existing SQLite records, **not from any connected WhatsApp/Gmail inbox**.
- Local notification queue with deduplication (`source_key`), severity, source status reconciliation, read acknowledgments, source-resolution, and private contents. Alert titles do **not** contain message bodies, passwords, private sender addresses, or API credentials.
- Read-only **Voice Assistant** tab with typed Hindi/Hinglish/English commands for actual locally stored job application drafts, approvals, interview proposals, task queues, research articles, and communications. Provider-confirmed job receipts are distinguished from unverified local drafts.
- Opt-in browser **one-shot voice dictation** through Web Speech Recognition where the browser supports it. Dictation only fills the text field and **does not automatically submit the command**.
- Opt-in browser speech playback through `speechSynthesis`; nothing speaks or records automatically. Microphone recognition may be processed by the browser vendor's remote service. For private information, use typed commands.
- Admin-only API endpoints for notifications, notification reconciliation and acknowledgement, voice capability introspection and read-only commands, protected by session authentication and CSRF checks.
- Local worker reconciles notifications during its normal polling cycle. In the dashboard, notifications refresh once per minute while the page remains open. **No external push notifications, SMS, WhatsApp, email or calls are sent.**

## Local verification

- V20 existing regression tests: **293 passed** across groups A/B/C.
- V21 new tests: **15 passed**, included in group A.
- **308/308 tests passed** across three grouped runs (`V21_TEST_BATCH_A.txt`, `V21_TEST_BATCH_B.txt`, `V21_TEST_BATCH_C.txt`). The monolithic test attempt timed out; grouped runs are the valid verification evidence.
- Node.js `node --check altron_web/static/ui.js`: passed.
- Browser visual QA, real browser microphone/speaker behavior, production mobile browser testing: **not verified** in this environment.
- Source ZIP extraction/integrity verification is recorded separately in `V21_ZIP_VERIFICATION.txt`.

## How to start

Requires Python 3.11+ with packages in `requirements.txt`.

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
export ALTRON_SETUP_TOKEN="$(python -c 'import secrets; print(secrets.token_urlsafe(40))')"
export ALTRON_DATA_DIR="$(pwd)/private_data"
export ALTRON_SECURE_COOKIES=0  # localhost HTTP only; NEVER use off localhost
python -m uvicorn altron_web.app:app --host 127.0.0.1 --port 8765
```

Open `http://127.0.0.1:8765`, perform protected initial administrator setup, and open **Notifications** or **Voice Assistant**. For local reminder and notification reconciliation while this machine is on:

```bash
ALTRON_WORKER_ENABLED=1 python -m altron_web.worker
```

Use Windows PowerShell `$env:NAME = "value"` to set environment variables. A web server and enabled worker must be running to process new local reminder/notification events; the project is **not deployed**.

Example typed commands: `ALTRON status`, `मेरे मैसेज बताओ`, `आज के इंटरव्यू बताओ`, `jobs status`, `task report`, `AI news research`.

## Safety boundaries and remaining work

- Voice commands are deliberately **read-only**. Job application submission, publishing, calendaring, replying to recruiters, calling, and destructive actions are **not activated by voice**.
- This milestone does not implement an always-listening assistant, wake word, natural-language arbitrary task execution, full offline voice recognition, or server-side AI text-to-speech. Browser speech recognition may use a cloud service and may be unsupported.
- Local interview reminders are **not equivalent to real Google Calendar confirmation** or external notifications.
- No live WhatsApp/Gmail, Instagram/YouTube, LinkedIn/Indeed/Apna/WorkIndia API testing or automatic publication/application was performed.
- V21 is a standalone local development snapshot based on V20; it is **not a merged clone of `hemant7311/altron`**. GitHub write access previously returned HTTP 403. Do not overwrite the live repository without integration diff/review.
- Full production security assessment, frontend browser visual QA, real account integrations, hosting, backups and 24/7 operation are pending. This is **not** the final 8-phase production release.
