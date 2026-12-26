# ALTRON V24 — Integration Readiness, Operations & Deployment Safeguards

**Scope:** additive improvements to the V23 *local development package*, not a production release or verification of all eight requested phases. Original `hemant7311/altron` repository has not been merged because GitHub writes were previously rejected (HTTP 403). This package intentionally keeps all external job applications, real social publishing and recruiter communication behind explicit provider authorizations.

## Implemented in V24

1. `altron_web/operations.py`: SQLite worker heartbeat registry, stale detection (90-second window), old heartbeat cleanup, sanitized worker status and fail-closed *configuration-only* production preflight.
2. `altron_web/preflight.py`: CLI with `--strict`, exits nonzero when HTTPS origin, secure cookies, private data directory or initial owner setup secret is not configured correctly. Rejects placeholder environment values. Does not inspect TLS termination or remotely connect to platforms.
3. `altron_web/app.py`: `/healthz` liveness and `/readyz` SQLite-readiness endpoints with minimal unauthenticated response. `/api/ops/status` is admin-only and reports database, queue counts, worker heartbeats and preflight issues but no individual messages, passwords, job information, access tokens or personal identifiers. Generated `X-Request-ID` on responses; sanitized route-level request logs, optional HSTS for secure deployment configuration and a restrictive browser Permissions-Policy.
4. `altron_web/worker.py`: registers worker heartbeat, updates it each polling cycle, prunes old records and marks graceful STOPPED. **Heartbeat may appear stale during a long blocking render**. This is process-level liveness telemetry, not remote task completion evidence.
5. `altron_web/static/`: operations health summary in the existing Security & Reliability dashboard; no redesign or claimed browser visual QA.
6. `Dockerfile`, `compose.yaml`, `.dockerignore`, `.env.production.example`: example non-root build, persistent SQLite data volume shared between web/worker, host **localhost-only** port binding, restrictive container capabilities, healthcheck, and strictly validated startup. An HTTPS reverse proxy, trusted proxy configuration, real domain and secret management must still be set up by the operator.
7. `tests/test_operations_v24.py`: preflight, malformed origins, placeholder secrets, private permissions, worker state, access controls, dashboard markers, liveness/readiness and deploy-file safety checks.

## Verification

349/349 automated unit/API/media tests passed across four bounded groups (210 core incl. 18 V24 tests, 69 graphics, 57 media, 13 V23 security). Local Uvicorn HTTP smoke passed. Docker is unavailable and has **not** been built or run. See `V24_TEST_REPORT.txt`.

## Local run (unchanged)

Use the README's `uvicorn altron_web.app:app --host 127.0.0.1 --port 8765` and `python -m altron_web.worker` with *local-only* `ALTRON_SECURE_COOKIES=0`. Never bind the development server to a public network or enable implicit provider publishing.

## Production-style operator validation (not deployed/tested on a public server)

1. Make backups of existing data and do **not** put them in source ZIP or Git.
2. Set a genuine HTTPS origin, private `ALTRON_DATA_DIR`, `ALTRON_SECURE_COOKIES=1`, and an unpredictable 32+ character `ALTRON_SETUP_TOKEN` on first startup. Remove the token from configuration after owner setup.
3. `python -m altron_web.preflight --strict` must exit with code 0. This checks *configuration* only: it cannot verify your domain certificate, reverse proxy or API connections.
4. Optional `docker compose --env-file .env.production up --build -d` is an **example**, not a deployment executed in this session. Compose reads `.env.production` inside each container; ensure the reverse proxy does HTTPS termination before exposing ALTRON to users. Docker host port maps only to `127.0.0.1:8765`.
5. Check `/healthz` and `/readyz` locally. After admin login, open the Security panel to check `/api/ops/status`. If the background worker does not run, report that fact; do not show fake job applications or publishing successes.
6. Protect reverse proxy, backups and provider API credentials, configure observability, and run real browser/mobile checks plus independent penetration and integration tests before serving internet traffic.
7. Restore a **copy** of backup SQLite files on a staging environment and test app load; this package does not implement automated disaster recovery or remotely encrypted backups.

## Known limitations / follow-up

- **Not production-ready:** TLS proxy, IP trust/forwarded headers, hosted infrastructure, actual Docker build/healthcheck, browser/mobile visual QA, external auth integration, pentest, on-call alerting and live third-party API verification remain untested.
- Preflight success does **not** prove reverse proxy is configured correctly; never send arbitrary `X-Forwarded-*` headers straight to Uvicorn as if they were trusted.
- Worker heartbeat interval is polling-cycle based: long render may trigger a false offline/stale indicator; full heartbeat thread and long-job telemetry remain future work.
- No new email, WhatsApp, LinkedIn, job application or social media message has been sent. YouTube/Instagram/Facebook access must be validated with user-authorized live accounts separately.
- Docker example is a *starting point*, not hardened and audited full cloud infrastructure. Use external encrypted backup and secret management.
- Original repository branch creation and upload still require working GitHub permissions; no original repo files were overwritten by this ZIP.
