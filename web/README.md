# ALTRON V27 — Read-only Integration QA (Local Development)

**Latest build: V27.** Authenticated QA readiness endpoint, frontend static accessibility/security checks, security dashboard diagnostics and optional isolated Playwright desktop/mobile QA script. **69 unique targeted tests passed this turn**; full V27 regression and real visual Chromium tests remain pending due environment timeouts. No external APIs were invoked, no live provider was verified, and GitHub was not merged. This is **not production ready**.

Start with [V27_RELEASE_NOTES.md](V27_RELEASE_NOTES.md), [V27_TEST_REPORT.md](V27_TEST_REPORT.md), and `python -m altron_web.qa_v27`. Optional browser QA is `python tools/browser_qa_v27.py --output ./qa_outputs` after installing `requirements-qa.txt` and Chromium.

---

# ALTRON V25 — Local Integration/Recovery Build (Not Production Ready)

**V25 latest:** Read-only original-repository compatibility audit, SQLite isolated recovery drill, HTTPS-only external links in UI, symlink-safe preflight and real local HTTP auth smoke test. **361/361 local automated tests passed** across core, graphics, media and security batches. The original GitHub repository is **not merged** and actual external platform integrations remain unverified. See [V25_RELEASE_NOTES.md](V25_RELEASE_NOTES.md), [V25_INTEGRATION_FINDINGS.md](V25_INTEGRATION_FINDINGS.md), and [V25_TEST_REPORT.md](V25_TEST_REPORT.md).

---

# ALTRON V23 — Local Security & Reliability Upgrade

This integrated local development package improves durable login throttling, authenticated session revocation, fail-safe SQLite transactions, task lease fencing, worker efficiency, and restricted offline SQLite backups. **331/331 local automated tests passed in grouped runs**. V22 frontend/media and previous modules are preserved. This is not a complete eight-phase autonomous system or a production security certification.

**Start with [V23_RELEASE_NOTES.md](V23_RELEASE_NOTES.md) for setup, backup commands, tests, and remaining limitations.** GitHub write access and live platform integrations remain pending. No real credentials are bundled.

---

# ALTRON V22 — Local Frontend UI/UX Milestone

The **V22 refreshed, responsive private dashboard** is implemented in this package. **318/318 local automated tests pass in grouped runs.** New capabilities include grouped/searchable navigation, mobile drawer, keyboard shortcuts, clearer loading/error feedback, focus states, reduced-motion support and UI consistency. See [V22_RELEASE_NOTES.md](V22_RELEASE_NOTES.md) for details, setup and limitations.

**Important:** Not a completed autonomous eight-phase system. Browser visual QA, live job/social/communication integrations, GitHub commit and production deployment are **pending**. This ZIP contains no credentials. All previous V21 local modules and tests are preserved.

---

# ALTRON V21 — Local Development Snapshot (Not a Production Release)

**Current milestone:** authenticated local notification center + read-only Hindi/Hinglish/English voice/status dashboard, integrated with existing V20 interview, message, approval and task records. **308/308 tests passed in grouped runs**. No live contacts, job applications, publications, or Google events were initiated. Source code has **not** been committed to the original GitHub repository.

**Start here:** [V21_RELEASE_NOTES.md](V21_RELEASE_NOTES.md) for setup, available commands, testing and limitations. The sections below document older versions and may use stale “latest” language.

---

# ALTRON V18 — Local Visual Asset & Graphic Studio Build

**Current milestone:** Licensed visual asset upload, secure private library, Editorial/Split graphic layouts, provenance/credit tracking, and actual PNG rendering are implemented locally. The complete 8-phase product is **NOT finished**, and no live external integration or original GitHub commit was performed.

**Quick start & tests:** [V18_RELEASE_NOTES.md](V18_RELEASE_NOTES.md). V17 motion animations, video studio, dubbing modules, and prior source are included unchanged where possible. This ZIP is a standalone local development snapshot, not an upstream clone.

---

# ALTRON V17 — Local Motion Graphics Development Build

**Status:** V17 advanced local 2D animation engine implemented and tested (234/234 automated tests passed). Adds animated typography, cinematic/minimal/kinetic templates, crossfade/wipe/slide/cut transitions, offline MP4 rendering, a responsive scene storyboard and strict owner-only render controls. See [V17_RELEASE_NOTES.md](V17_RELEASE_NOTES.md) for setup, tests and limitations.

**This is not the final eight-phase ALTRON release.** Real platform account/API connections, AI 3D animation, original GitHub merge and production deployment remain unverified. The existing GitHub repo has not been modified. Source code and demos are provided locally in this ZIP.

---

# ALTRON V16 — Local Development Snapshot

**215/215 local automated tests passed** (including 18 new V16 tests and previous 197). V16 adds **Graphics & 2D Motion Studio**, actual PNG/MP4 rendering, authenticated responsive dashboard and private worker jobs. The ZIP includes prior V15 modules and tests. No external account actions, cloud AI models, or real third-party publishing are verified.

Start with [V16_RELEASE_NOTES.md](V16_RELEASE_NOTES.md) for setup, dependencies, current capabilities and limitations. The complete eight-phase autonomous project remains **unfinished**. GitHub write integration remains unavailable.

---

# ALTRON V15 — Local Development Package

This local milestone adds **offline neural voice adapter support (optional Piper)**, subtitle-aligned audio fitting, strict timing checks and narration gain to the existing V14 project. **197 local automated tests passed**, including real eSpeak+FFmpeg rendering, but **Piper neural inference has not been tested** because executable/model weights are absent. This does not complete the user's full 8-phase project or update the source GitHub repository.

See [V15_RELEASE_NOTES.md](V15_RELEASE_NOTES.md) for setup and limitations.

---

# ALTRON V14 — Local Development Package

This ZIP is the latest **standalone local development snapshot**. It contains V13 functionality plus the V14 **Speech & Translation Studio**. See [V14_RELEASE_NOTES.md](V14_RELEASE_NOTES.md) for current features, optional model installation and detailed limitations.

**Key caveat:** 182 local tests passed using **mocked ASR model inference**; working real speech recognition requires manually installed compatible Whisper model files, optional `faster-whisper` and Argos dependencies, and model-specific end-to-end tests. This is **not** the completed 8-phase ALTRON production system, nor a clone/merge of the original GitHub repo. The historical notes below describe milestones of earlier versions.

## V14 quick start

```bash
pip install -r requirements.txt
pip install -r requirements-speech.txt  # optional: V14 inference libraries
# Manually provide a trusted, converted local CTranslate2 Whisper model:
export ALTRON_WHISPER_MODEL_DIR=/absolute/path/to/whisper-model
# Configure ALTRON_DATA_DIR, ALTRON_MEDIA_DIR, ALTRON_SETUP_TOKEN etc. (below)
# Start API (first terminal): uvicorn altron_web.app:app --host 127.0.0.1 --port 8765
# Start local worker (second terminal): ALTRON_WORKER_ENABLED=1 python -m altron_web.worker
```

The UI's new **Speech & Translation** module shows whether models are ready. It requires explicit content rights and transcript/translation review before exporting a subtitle file for V13 dubbing. On Windows use PowerShell `$env:VAR = "value"` to set environment variables. Do not set `ALTRON_SECURE_COOKIES=0` outside trusted localhost HTTP development.

---

# ALTRON V13 — Offline Video Dubbing Studio (partial local build)

**New V13:** A genuine local, offline Hindi/English **translated-SRT → voice → MP4** dubbing workflow with basic eSpeak voices, FFmpeg audio mixing, subtitle track, worker queue, protected owner-only preview and source validation. **164/164 tests pass locally**, including real renders. Source transcription and Hindi/English text translation are **not yet automated**; you must provide already-translated SRT files. This is not a production-ready or complete eight-phase ALTRON release. See [V13_RELEASE_NOTES.md](V13_RELEASE_NOTES.md) for setup and limitations.

---

# ALTRON V12 local development build

**New V12:** Real local FFmpeg editing — trimming, compatible video merges, portrait/landscape/square aspect conversion, audio mute/gain and switchable SRT subtitle tracks. Owner-only Video Studio includes input inspection, background render queue and private playable MP4 previews. **No upload or external publication is triggered.** See [V12_RELEASE_NOTES.md](V12_RELEASE_NOTES.md) for setup, limitations and test scope.

**This is a PARTIAL development milestone, not the complete 8-phase production project.** Animation, AI dubbing, live platform APIs, GitHub merge and hosted deployment remain pending.

---

# ALTRON V11 local development build

**Latest:** V11 adds owner-gated YouTube PRIVATE video uploads, Instagram Reels staged publishing, and a Video Publishing dashboard. **Local tests passed (127/127), but no live provider upload/post was performed.** This is not the final eight-phase release. See [V11_RELEASE_NOTES.md](V11_RELEASE_NOTES.md) for exact setup, safety guarantees and limitations.

---

# ALTRON V10 Development Package — Partial Release

**V10:** Secure, owner-gated Facebook Page text publication adapter (disabled unless Page credentials configured), editable source-grounded content, provider read-back verification. **107 local tests passed.** No live social publication or original-repo merge. See [V10_RELEASE_NOTES.md](V10_RELEASE_NOTES.md).

**This is not the complete production-ready 8-phase ALTRON project.**

---

# ALTRON — V9 Local Development (NOT full production release)

**Current status:** Research Studio, owner editorial gate, local content calendar, and opt-in daily allowlisted publisher sync added. **90 local tests passed. No live feed access or social publishing was verified.** See [V9_RELEASE_NOTES.md](V9_RELEASE_NOTES.md) for scope, boundaries, and code added.

**Local running app:** `python -m uvicorn altron_web.app:app --host 127.0.0.1 --port 8765` after completing the private setup instructions below. Worker: `ALTRON_WORKER_ENABLED=1 python -m altron_web.worker`. Local HTTP needs `ALTRON_SECURE_COOKIES=0`; never expose this setting outside localhost.

---

# ALTRON — Development Package (NOT full production release)

> **OLDER MILESTONE: V8.** The optional employer-authorized Lever submission adapter adds a real external POST path *only when explicitly enabled with employer-issued API credentials and separate owner approval*. This is **disabled by default**; no live submission was tested. See [V8_RELEASE_NOTES.md](V8_RELEASE_NOTES.md). All older sections below describe earlier stages and should not be mistaken for the final V8 capability status.

This is a **tested standalone private dashboard with selected backend safety patches** designed for integration into `hemant7311/altron`. It is **not** a full replacement of the GitHub repository. A live GitHub clone was not available in this environment and GitHub branch creation returned HTTP 403. Do not overwrite the repository without first reviewing diffs and running its existing tests.

## Local features that work

- Responsive dark-mode admin dashboard, login and one-owner protected setup.
- Argon2id password hashing; 8-hour opaque HttpOnly sessions; per-session CSRF validation; SameSite=strict cookies; strict CSP; security headers; session revocation after password/email changes.
- SQLite-backed approval request queue and draft content manager. Approval does not automatically send messages or schedule events. Draft creation does not publish.
- Read-only verified job application receipt viewer, reading an existing `application_receipts.sqlite3` from `ALTRON_DATA_DIR`. Never counts unverified applications.
- Research source metadata validation, normalization and dedup. Verification remains explicitly false until editorial review.
- Local authorized video inspection with ffprobe, including actual duration and resolution. No downloader or video editor included.
- Phase-1 patches (`patches/`) for job hunter, applicant tracker, WhatsApp approval triage and agent orchestration with their original mock-based tests.

## Local run

Python 3.11+ recommended. Install dependencies in a virtual environment:

```bash
python -m venv .venv
source .venv/bin/activate  # Windows PowerShell: .venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

Configure **your own** first-run setup secret. Do not commit this value:

```bash
# Linux/macOS
export ALTRON_SETUP_TOKEN="$(python -c 'import secrets; print(secrets.token_urlsafe(40))')"
export ALTRON_DATA_DIR="$(pwd)/private_data"
export ALTRON_SECURE_COOKIES=0  # ONLY for http://127.0.0.1 local development
uvicorn altron_web.app:app --host 127.0.0.1 --port 8765
```

Windows PowerShell:

```powershell
$env:ALTRON_SETUP_TOKEN = python -c "import secrets; print(secrets.token_urlsafe(40))"
$env:ALTRON_DATA_DIR = "$pwd\private_data"
$env:ALTRON_SECURE_COOKIES = "0"  # localhost only
uvicorn altron_web.app:app --host 127.0.0.1 --port 8765
```

Open `http://127.0.0.1:8765`, enter your one-time setup secret and choose a unique admin email + password (minimum 12 characters). After setup, remove `ALTRON_SETUP_TOKEN` from the runtime configuration and restart the service. Your credentials are never embedded in the ZIP.

For any deployment exposed outside localhost, **require HTTPS** at a trusted reverse proxy, set `ALTRON_SECURE_COOKIES=1`, set `ALTRON_ORIGIN=https://your-domain.example`, protect secrets, keep the data directory private, and add production-grade persistent/distributed login rate limits, backups and operational monitoring. **Do not expose this dev build to the public internet.**

## New durable local task queue (development-only)

This package now includes a **SQLite-backed durable local queue** and a separate opt-in worker. It handles `draft_review` and `source_triage` as local-only tasks, plus V9 `research_feed_sync` which makes read-only requests to a fixed allowlist of publisher RSS/Atom feeds. No worker task sends emails, applies to jobs, or publishes posts. Task IDs, priority, retry attempts and expired lease recovery are tracked. The authenticated dashboard includes a Task Queue view and a button to queue source triage.

In another terminal using the *same* `ALTRON_DATA_DIR`, run:

```bash
export ALTRON_WORKER_ENABLED=1
python -m altron_web.worker
```

On Windows PowerShell, use `$env:ALTRON_WORKER_ENABLED="1"` instead of `export`. Stop with Ctrl+C. This is not a hosted always-on service. Any outbound posts, employer submissions, messages, or third-party integrations need explicit provider permissions, confirmation receipts, and appropriate owner approvals.

## Tests

```bash
python -m unittest discover -s tests -v
```

Local automated tests pass in the development environment (including temporary media fixture, admin setup/login, CSRF, approvals, draft safety, password rotation, and HTML/JS/CSS serving).

`patches/test_*.py` were previously run using stubs/mocks in a separate environment; they are not repository-wide regression tests. The complete original repository is needed for cross-module integration and regression checks.

## Safe integration plan

1. Back up existing repository data (`applicant_profile.json`, JSON logs, videos, OAuth tokens and configs) and run a clean original-repo test baseline.
2. Create a feature branch with authorized GitHub credentials; direct `main` commits are prohibited.
3. Compare and selectively merge `patches/*.py` into the exact current source versions. The existing YouTube/Meta connector files are deliberately not modified.
4. Run all original project tests plus these package tests; inspect contract changes in existing connectors.
5. Put the verified application SQLite database in the same private data directory so dashboard can read its receipts. There is **no auto migration** of historical unverified JSON records.
6. Connect platform-specific provider adapters only after verifying API terms, permissions, account access and legal/technical limitations; use real platform receipt IDs.
7. Add approval-gated execution after the approvals records workflow (presently only stores decisions).
8. Build a reliable scheduled publishing queue, real source verification, video-edit/dub workers, calendar/email/WhatsApp integration and voice end-to-end tests.
9. Perform a security audit and deploy to managed infrastructure only after production hardening.

## Exact phase status

| User requested phase | Implemented locally | Missing |
|---|---|---|
| 1. Job Hunter | Safety patches, profile skill overlap, dedup, receipts schema, no fake success | Live platform APIs, account authorization, tested live submission |
| 2. Research/Social | V9 publisher feed importer, editorial review gate, source-based drafts, local scheduling | Live feed test, independent fact-checking, media production, social publishing APIs |
| 3. Video/Animation/Dubbing | `ffprobe` local metadata inspection | Editor, animation renderer, dubbing engine, authorized remote ingestion |
| 4. WhatsApp/Email/Calendar | Approval triage patch, approval UI | Provider integrations, real sends, real calendar events |
| 5. Authentication/Security | Admin setup, Argon2id, login/session, CSRF, password/email change | Production rate limiter, external security review, HTTPS deployment |
| 6. Dashboard/Voice | Responsive dashboard, real local records | Voice integration, broader existing frontend integration |
| 7. Backend/Workers | SQLite local queue, opt-in worker, retries, daily allowlisted news-feed sync | Hosted 24/7 service, publishing task adapters, monitoring |
| 8. Audit/Testing/Deployment | 9 new local tests; previous patch tests | Full repo test suite, pentest, production deployment |

**Never describe this package as all eight phases completed.** Remote write access and external credentials are not included in this ZIP.

## V4 update — Job lead review dashboard (local)

Added `altron_web/job_leads.py`, `GET/POST /api/job-leads`, a job lead intake form in the existing responsive Job Hunter UI, and `tests/test_job_leads.py`.

- Signed-in admin can save user-supplied job links from LinkedIn, Indeed, WorkIndia and Apna, with title, company, location and required skills.
- The app validates HTTPS platform hosts, rejects lookalike phishing hosts and duplicate URLs, and calculates only a transparent skill-overlap score when inputs exist.
- All manually added leads remain `USER_SUPPLIED_UNVERIFIED` / `NEEDS_REVIEW`. No live provider search, URL fetching, platform login, auto-apply, recruiter messaging, or fake confirmation is performed.
- This is **not** a real job feed integration. Authorized job provider access, resume identity validation and verified external submission are still pending.

Test: `python -m unittest discover -s tests -v` — 20 local tests passed during package creation.

## V5: Public employer ATS job feed discovery (read-only)

V5 adds the `altron_web/job_feeds.py` module and the Job Hunter dashboard's
**Public employer job feeds** panel. Enter an employer's public board token
for **Greenhouse** or **Lever** and click **Sync public jobs**. The private API
endpoints are `POST /api/discovered-jobs/sync` (requires admin session + CSRF)
and `GET /api/discovered-jobs` (requires admin session). The server uses fixed,
allowlisted API hostnames; arbitrary user-supplied URLs are never fetched.

Sources / API documentation:
- Greenhouse Job Board API: https://docs.greenhouse.io/job-board.html
- Lever Postings API: https://github.com/lever/postings-api

**Important limitations**: This integration reads publicly published employer
ATS feeds, not LinkedIn/Indeed/WorkIndia/Apna private search APIs. Company
board tokens are supplied by the administrator. Results are labeled
`PUBLIC_ATS_FEED_UNVERIFIED` because a public job feed is not independent
employer-legitimacy verification. There is no auto-application, recruiter
messaging, account connection, or external job submission in V5. Job postings
may later close or change. Failures of providers' networks or board tokens
are reported rather than replaced with sample jobs.

Security considerations: board-token validation, safe fixed HTTPS API hosts,
redirect rejection, timeouts, JSON content-type and response-size limits,
validated returned job URLs, duplicate URL prevention, and authenticated
CSRF-protected write endpoint. Database modifications persist only successful
feed snapshots; existing V4 job leads and other local data remain untouched.

Tests: `python -m unittest discover -s tests -v` (29 unit/API tests locally
at the time of packaging). Tests use fake network responses and must not be
confused with successful live provider verification. Production integration,
end-to-end UI testing, platform-specific auto-apply APIs, social publishing,
advanced video/dubbing, and deployment remain pending.

## V6 — Applicant profile, transparent matching, and review-only application drafts

This update extends V5 in place. It **does not** create or send job applications.

**Backend**: `altron_web/job_preparation.py` (new) stores a private, owner-entered applicant profile in the same local SQLite database and produces reproducible review-only drafts from existing manual job leads and read-only ATS listings. Skill overlap is computed **only** for manually entered requirement lists and is explicitly not an eligibility score. ATS feeds in this version do not expose verified job requirements: their match score stays `null`. No education, experience, years, achievements, salary, notice period, or resume attachment is invented.

**Authenticated API endpoints**:
- `GET /api/applicant-profile`: read private applicant profile.
- `PUT /api/applicant-profile`: save owner-entered profile, CSRF required.
- `GET /api/application-drafts`: list review-only drafts.
- `POST /api/application-drafts/prepare`: `{"job_source":"manual|ats","job_id":1}`, CSRF required.

**UI**: Job Hunter now includes a private applicant profile editor and application draft previews. Each saved manual lead and ATS listing has a **Prepare draft** action. Existing screens and V5 job feed integration remain. No file upload or external publication/application endpoint is added.

**Safety**: The owner must review the job, the required skills, the resume attachment, profile correctness, and any platform-specific questions and submit manually until authorized and tested application connectors exist. Profile information is stored in local SQLite and protected by session/CSRF and local filesystem permissions, **not encrypted at rest**. Deploy only on trusted hosts with private disk, HTTPS, backups, and strong OS access controls. Never commit `altron_private_data/` or applicant data into GitHub.

**Tests**: `python -m unittest discover -s tests -v` — all 38 tests passed for the V6 local web package, including 9 new unit/API/UI tests. These are mocked/local tests; no live job submission was performed. The `patches/` folder contains standalone changes for the older upstream project and is not automatically merged into the GitHub repository.

**Not complete**: full upstream integration, real applicant-side ATS submission, LinkedIn/Indeed/WorkIndia/Apna auto-apply, employer verification, video creation, live social publishing, voice UI, external messaging, deployment and full production security testing. The GitHub integration previously returned 403 on branch creation.

## V7 — Application owner review, approval, and manual-submission audit

V7 extends the existing V6 package, preserving its existing web app, schema, job leads,
ATS feeds, applicant profile, content drafts, and safety patches.

**Workflow (does not auto-apply):**
1. Save your genuine applicant profile. Add a genuine job lead or import from an employer ATS feed.
2. Select **Prepare draft** in the **Job Hunter** dashboard.
3. Review the original listing, profile facts, cover letter, and genuine resume, then complete four explicit owner checkboxes.
4. Select **Approve for manual submission**. This records authorization locally but **does not send an application**.
5. Apply on the original employer website yourself.
6. Optionally select **Record manual submission (unverified)**. Any reference typed into this form is **owner-reported**, not independently authenticated by the platform.
7. View each draft's immutable (append-only) review history. Repeated manual reports are blocked.

**Accuracy safeguards:**
- Changing your applicant profile, underlying job title/company/URL, or regenerating the draft invalidates the old approval and requires review again.
- Regenerating after a self-reported submission retains submission history and prevents a duplicate approval/report for the same saved job.
- V6 saved drafts migrate non-destructively. Old drafts need to be prepared again before they can be approved.
- Approval, manually typed reference numbers, and self-reported applications **never** increase the dashboard's **Verified job submissions** metric.
- No endpoint accepts an arbitrary `provider_verified` claim. Actual verified submissions remain dependent on an authorized provider adapter returning evidence after real external submission.

**New authenticated API endpoints:**
- `GET /api/application-reviews` — states and audit summary for saved drafts.
- `POST /api/application-reviews/{draft_id}/approve` — four required true attestations; admin session and CSRF required.
- `POST /api/application-reviews/{draft_id}/manual-report` — records owner-reported/unverified status only; admin session and CSRF required.
- `GET /api/application-reviews/{draft_id}/history` — local audit events.

**Local tests:** `python -m unittest discover -s tests -v` — 49 tests passed during V7 packaging, including 11 new review tests. Also syntax-checked `ui.js` with `node --check`. No live employer submission or provider verification was performed.

**Security and deployment:** This is a locally tested development package, **not** production-ready. The app uses HTTPS-only cookie defaults; `ALTRON_SECURE_COOKIES=0` is for localhost HTTP testing only. No applicant data is encrypted at rest. Follow the setup instructions above and do not expose this project directly to the public internet.

**Next task:** authorized platform-specific submission adapters, authenticated provider confirmations, and separate end-to-end tests. Never claim a platform supports auto-apply unless access and conditions are verified. Live external API credentials and GitHub write permission have not been supplied/verified.

---
## V19: Private Communications Studio

The **Communications** dashboard is a local-first contact and message triage workbench.
You can record family/friend/personal contact rules; import email or WhatsApp message text for review; classify recruiter, sensitive, company and unknown messages; prepare a **local** draft; and approve/cancel that draft. Approval requires three explicit checks and does **not** transmit anything.

Provider inbox access, sending messages, real-time notifications, contact directory sync, live WhatsApp Business webhooks and Gmail OAuth are **not yet implemented**. They will require authorized credentials, security verification and provider-specific receipts. A sender imported as unknown and later marked as a protected contact has its prior draft approvals invalidated automatically.

Run V19 tests from the project root:

```bash
python -m unittest discover -s tests -p 'test_communications_v19.py' -v
node --check altron_web/static/ui.js
```

See `V19_RELEASE_NOTES.md` for an explicit separation of implemented versus pending features.


## V20 Interview Management & Calendar Integration

See **V20_RELEASE_NOTES.md**. The Interviews dashboard offers private proposals, owner-reviewed approvals, time changes, collision checks and local reminders. Google Calendar event creation is **explicitly gated** by per-event consent, provider Free/Busy checking and event read-back verification; it does not send recruiter invites. All real Google integration requires your own OAuth authorization and valid credentials. The local package never sends external messages or creates any real calendar events by itself.

---

## V24: deployment-preflight and live worker visibility (new)

V24 adds read-only public `/healthz` and `/readyz` checks and admin-only `/api/ops/status`, persistent worker heartbeats, route-level request IDs and a fail-closed production configuration checker. The Security dashboard displays sanitized operational status, with **no real external integration success claimed**.

Run `python -m altron_web.preflight --strict` with HTTPS-origin environment variables before *attempting* a production-style deployment. See [V24_RELEASE_NOTES.md](V24_RELEASE_NOTES.md) and [V24_DEPLOYMENT_CHECKLIST.md](V24_DEPLOYMENT_CHECKLIST.md). The new Docker/Compose configuration is illustrative and was not deployed in this session; it requires a real HTTPS reverse proxy and proper secret handling. Use `ALTRON_SECURE_COOKIES=0` **only** on localhost for local development. Docker is not required for existing local tests.

**Not a final production ALTRON:** many real APIs, cloud 24/7 hosting, comprehensive browser testing, full original repo merge and security review remain blocked or unverified. Do not upload the demo database or private runtime directory to GitHub.

---

## V26 — Safe staging and read-only provider readiness

From this extracted release folder run:

```bash
python -m altron_web.integration_readiness
python -m altron_web.staging_integration --original /absolute/path/to/hemant7311-altron --output /absolute/path/to/altron-v26-stage
```

The `--output` directory must **not exist** and must be separate from the original checkout and current source. It copies only approved source files into `legacy/` and the dashboard package into `web/`. It intentionally skips `.env`, user data, token files, and Git history. **Never run the old `legacy/main.py` auto-apply commands** until the legacy fake-success logic has been safely replaced and tested. Existing YouTube source is not modified.

The dashboard's Security view now shows provider configuration readiness. This is read-only; `configured_unverified` means a non-placeholder credential was supplied, **not** that any API is connected or working.

Read [V26_RELEASE_NOTES.md](V26_RELEASE_NOTES.md) and [V26_TEST_REPORT.md](V26_TEST_REPORT.md) before staging. No live provider publishing, real job submissions, GitHub merge, browser visual QA, or production deployment has been verified.
