# ALTRON V23 — Local Security & Backend Reliability

**Status:** Integrated local development build. Existing V22 modules are preserved. **331 automated tests passed** in four bounded batches: 192 + 69 + 57 existing tests and 13 V23-specific tests. This is **not** a security certification, public production release, complete eight-phase system, or validated GitHub merge.

## What changed

1. **Durable login brute-force limit** (`altron_web/security_store.py`, `app.py`): per-client address fingerprint stored in the private SQLite database instead of a volatile global Python dictionary. Five failed login attempts trigger a 10-minute lock. IP values themselves are not stored as plaintext; no untrusted `X-Forwarded-For` parsing. The login counter is shared by local processes accessing the same SQLite DB. Behind a trusted reverse proxy, properly configure the actual peer address upstream; test load-balancing and lockout behavior before production use.
2. **Improved session visibility and revocation:** `/api/security/health` returns local database quick-check and current session counts; `/api/security/revoke-other-sessions` requires login and CSRF token and preserves only the current session. These are also available through the **Security & Reliability** dashboard panel. Session credential changes still revoke all sessions.
3. **Failure-safe transaction handling:** the main database context now rolls back on exceptions instead of committing partial mutations, preserving existing successful commits.
4. **Task lease fencing and finite retries** (`task_queue.py`, `worker.py`): each claim receives a fresh internal lease token. Expired or already-reclaimed tasks cannot be marked successful by stale workers; exhausted expired leases become `FAILED`. New field is migrated onto V22 `tasks` tables without discarding existing jobs. This is a local queue reliability fix, not a distributed exactly-once guarantee.
5. **Lower background DB churn:** security/session cleanup runs no more than every 10 minutes, and daily publisher sync tasks are scheduled once per IST day per worker (persistent queue uniqueness remains authoritative).
6. **Restricted operator-only SQLite backup and integrity utility** (`altron_web/maintenance.py`): online WAL-consistent snapshot, SQLite quick-check, private `0700` folder and `0600` files, atomic publish, and a symlink backup-directory rejection. There is **no** web-accessible backup or automatic cloud upload.

## How to run V23 (local machine only)

Prerequisites: Python 3.11+, project dependencies from `requirements.txt`; optional FFmpeg/eSpeak/Pillow for media modules.

```bash
python -m venv .venv
# Windows PowerShell: .venv\Scripts\Activate.ps1
# Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt
```

Configure a private `ALTRON_DATA_DIR` and an unpredictable `ALTRON_SETUP_TOKEN` (one-time bootstrap). Use `ALTRON_SECURE_COOKIES=0` **only on 127.0.0.1 HTTP**; default is secure-only. Never put passwords or tokens in source files or upload them to a repository.

```bash
uvicorn altron_web.app:app --host 127.0.0.1 --port 8765
```

Use the existing Security screen to inspect local health and revoke other sessions.

## Operator-only backups

Set `ALTRON_DATA_DIR` to the **same private directory** used by the running app and run:

```bash
python -m altron_web.maintenance check
python -m altron_web.maintenance backup
```

The backup command snapshots the private control database and, if present, the verified application receipts database into `ALTRON_DATA_DIR/backups/`. It does not capture media, OAuth credentials held elsewhere, external provider data, or non-SQLite files. **Backups contain sensitive user information and password hashes**. Keep them on access-controlled/encrypted storage, implement appropriate retention and offsite strategy, and test restoring a backup to an offline staging copy before trusting it. Do not upload this private directory or backups in a source-code ZIP. There is no automatic restoration, automatic retention pruning, or continuous production backup scheduler yet.

## Tests and integrity

```bash
python run_regression_v23.py a    # 192 existing backend/approval/UI tests
python run_regression_v23.py b    # 69 graphics/animation tests
python run_regression_v23.py c    # 57 video/media tests
python run_regression_v23.py v23  # 13 V23 security/reliability tests
node --check altron_web/static/ui.js
python -m compileall -q altron_web
```

See `V23_TEST_BATCH_A.txt`, `V23_TEST_BATCH_B.txt`, `V23_TEST_BATCH_C.txt` and `V23_TEST_NEW.txt` for test output. ZIP integrity records are in `V23_SHA256_MANIFEST.txt`. No internet-facing penetration test, browser/mobile visual QA, hostile reverse-proxy audit or real platform integration test has been performed.

## Files created / changed

**New:** `altron_web/security_store.py`, `altron_web/maintenance.py`, `tests/test_security_reliability_v23.py`, `run_regression_v23.py`, V23 reports and documentation.

**Modified:** `altron_web/app.py`, `altron_web/task_queue.py`, `altron_web/worker.py`, `altron_web/static/index.html`, `altron_web/static/ui.js`, `README.md`, `DEVELOPMENT_STATUS.md`.

## Unresolved / production blockers

- GitHub repository write integration previously returned HTTP 403, so V23 is **not committed or merged** upstream. This is a local development snapshot; upstream original repo compatibility must be checked before merging.
- Login rate limits use private SQLite and one per-client peer address (not an edge/WAF/distributed multi-host rate limiter). Security deployment still needs trusted reverse-proxy configuration, TLS/HSTS, monitoring, secret management, abuse testing and independent penetration testing.
- Worker tasks can still require tuning of lease durations/heartbeat for very long operations; remote side effects are intentionally not placed in the generic queue.
- Backup snapshots are manual, local and sensitive, with no scheduled encrypted offsite copy or tested automatic disaster recovery.
- Real LinkedIn/Indeed/Apna/WorkIndia submissions, external social publishing, actual Google/WhatsApp/Email integrations, browser voice support and hosted 24/7 deployment remain unverified or incomplete.

**Next suggested milestone:** V24 — original repository integration readiness, production configuration/hardening, browser visual testing, observability and deployment verification. Never describe V23 as a fully completed ALTRON project.
