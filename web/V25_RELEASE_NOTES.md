# ALTRON V25 — Local Integration Audit, Recovery Drill & Security QA

**Classification:** Local development build; **not** a full production release. Original GitHub repository has not been merged, and no social-media/job-message/calendar API was used to perform a live external action.

## Delivered code

1. `altron_web/integration_audit.py` — read-only comparison against an operator-supplied local clone of the original `hemant7311/altron` repository. Reports presence/SHA-256 for critical original files, including the existing YouTube and Meta connectors, and detects four candidate legacy patches without overwriting them. A positive result is **not** runtime-compatibility certification.
2. `altron_web/recovery_drill.py` — uses SQLite's online backup mechanism to snapshot a database, restore it into isolated private temporary storage, check integrity, schema and per-table row counts, then automatically discard temporary copies. It never replaces the production DB. Uploaded media, OAuth secrets and external services are **not** included.
3. `altron_web/operations.py` — production configuration preflight rejects symlinked `control_center.sqlite3` **before** attempting to inspect it.
4. `altron_web/static/ui.js` — external links use `safeExternalHref()` with HTTPS-only, no embedded credentials, and HTML encoding of the resulting URL. Existing dashboard routes/navigation preserved.
5. `tests/test_integration_recovery_v25.py`, `tests/test_ui_security_v25.py`, `tests/test_http_smoke_v25.py` — 12 new tests, including actual localhost Uvicorn HTTP request flow: first setup, secure login, protected APIs, CSRF/origin rejection and logout.

## How to run V25 operator tools

From the extracted package, using the same Python environment as ALTRON:

```bash
# Requires a *separately obtained* LOCAL clone of the original GitHub repo.
python -m altron_web.integration_audit --original /path/to/original/altron

# Run only on a SQLite file you own; restores into a temporary isolated database.
python -m altron_web.recovery_drill --database /private/altron/control_center.sqlite3

# Existing production configuration check, not a production deployment.
python -m altron_web.preflight --strict

# All tests (may take time due to actual video/graphics rendering):
python -m unittest discover -s tests -p 'test_*.py'
```

The integration audit prints only hashes and path metadata; the recovery tool prints aggregate row counts and a schema digest, no record contents. **Do not** run an integration/merge by simply overwriting the original repository.

## V25 test results

- Core tests incl. 12 V25: **222 passed**.
- Graphics and animation: **69 passed**.
- Video and audio rendering: **57 passed**.
- Security/reliability regression: **13 passed**.
- **Total: 361/361 local automated tests passed across isolated groups.**
- Real local HTTP lifecycle test passed via Uvicorn and localhost HTTP requests.
- JavaScript syntax checked with Node.js.
- No automated browser visual / mobile QA was performed.
- No Docker deployment; real TLS/proxy or platform permissions tested.

## Original-repository compatibility findings

Read access through GitHub confirmed that the original repository still exposes the legacy `main.py`, `agent_core.py`, and `auto_apply_bot.py` architecture and `social_connectors/youtube_connector.py`. The `auto_apply_bot.py` contents still contain synthetic successful-submission logic. The `altron_web` package is an independent development application and is **not yet merged into the original program's startup**. A complete current clone is unavailable locally, so the integration audit CLI has been tested with controlled fixtures, not against a live clone.

This means **real automated jobs, social publishing, Gmail/WhatsApp and Google Calendar are not end-to-end verified**, regardless of the passing local/mock tests. GitHub write/branch access has previously returned HTTP 403, so V25 provides a ZIP only.

## Remaining release gates

- Obtain full current original GitHub clone and reconcile legacy vs `altron_web`; preserve YouTube OAuth/config secrets and inspect diffs in a development branch.
- Fix GitHub integration write permission; run both legacy and modern suites after merge.
- Exercise real browsers/mobile devices, keyboard navigation, microphone, screen readers and responsive layouts.
- Configure secrets manager, real TLS proxy, Docker, service health alerts, encrypted media backups and staged recovery exercises.
- Verify actual authorized platform account integrations and provider-receipt reconciling; do not claim simulated confirmations as live.
- Independent security and deployment audit, vulnerability/dependency scanning and rollback rehearsal.
