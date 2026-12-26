# ALTRON V19 — Private Communications Review & Approval

## Actual implementation

- New `altron_web/communications.py`: SQLite-backed contact policies, manually imported inbound email/WhatsApp messages, category and risk classification, duplicate import protection, private reply drafts, owner approval, cancellation and immutable audit events.
- Saved **friend**, **family** and **personal** contacts: `NOTIFY_ONLY`; no draft/auto-reply allowed.
- **Recruiters** require approval, including a recruiter request sent by a known company. Sensitive messages require review. Unknown senders require review. **Spam** is marked `NO_REPLY`.
- Contact classification changes invalidate existing unissued drafts/approvals.
- Owner approval has separate recipient, content and final consent checks. Editing a reply invalidates previous approval.
- New authenticated and CSRF-protected `/api/communications/*` endpoints for contact rules, local import, reply drafting, approval, cancellation and audit history.
- New Communications navigation item, responsive inbox, local message import, contact-policy editor, preview, explicit approval controls and private audit view.
- Existing V18 features, YouTube connectors/patches, media demo files and tests preserved.

## Deliberately *not* implemented

**No email or WhatsApp provider connector is running. There is no send endpoint and no automatic reply, outbound call, interview confirmation or real inbox synchronization.** A locally approved draft remains **APPROVED (unsent)**. Email/WhatsApp messages must be entered manually. No real credentials or OAuth tokens are packaged. Owner-declared contact categories and keyword-based classification are not proof of sender identity or independently verified contact relationship. Do not rely solely on keyword rules to make high-stakes decisions.

### Next work

Add authenticated provider inbound ingestion (Gmail OAuth, permitted WhatsApp Business integration) with official webhook signature verification, strict contact synchronization, idempotency and explicit send authorization, plus provider-side receipt/status reconciliation. No uncontrolled WhatsApp personal-account automation. Calendar integrations still pending.

## Testing

- **269/269 automated tests passed**, comprising 251 existing V18 regression tests and 18 new V19 tests.
- Existing regression tests run individually/in batches due to a monolithic invocation timeout; all test files returned exit code 0.
- New V19 tests include unit classification rules, duplicate blocking, contact policy changes, authorization invalidation, and authenticated API/CSRF.
- Frontend JavaScript static syntax check passed (`node --check`).
- No live email/WhatsApp API tests, device/browser visual QA, or production deployment tests.

## Running locally

Follow the existing `README.md` for `ALTRON_DATA_DIR`, `ALTRON_SETUP_TOKEN`, Python dependencies and Uvicorn. After login, open **Communications**, save a contact rule, import a message locally, and review/approve or cancel a private draft. **Nothing is sent externally.** Keep personal data in a private directory and never commit local databases or secrets. External publishing modules remain opt-in and subject to their prior V8–V18 requirements.
