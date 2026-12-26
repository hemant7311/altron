# ALTRON V26 — Safe Original Repository Coexistence & Provider Readiness

## What was implemented and verified locally

- `altron_web/staging_integration.py`: safely generates a **new staging directory** with separate `legacy/` and `web/` trees. It does **not** modify the original checkout or replace the existing YouTube connector. It refuses to overwrite existing paths, refuses symlinked legacy sources, refuses likely hard-coded Python credential literals, and copies only allowlisted files. Private `.env`, database, JSON profiles, saved tokens and `.git` metadata are not copied.
- `altron_web/integration_readiness.py`: read-only provider configuration matrix. Values of credentials are never returned or logged. A configured token is explicitly **UNVERIFIED**, not a successful connection.
- Authenticated `GET /api/integrations/readiness` endpoint and a read-only Integration Readiness panel in the Security UI, safely escaping provider data.
- Dedicated integration-security tests and full V25 regression suite.

## Local commands

From the extracted source project root:

```bash
python -m altron_web.integration_readiness
python -m altron_web.staging_integration --original /path/to/original/altron --output /path/to/new/altron-stage
python -m unittest discover -s tests -p 'test_integration_v26.py'
```

For the isolated stage, follow `altron-stage/README.md`. Never run the old CLI's autonomous auto-apply cycle until its false-positive reporting logic is reviewed and replaced. The web dashboard and legacy CLI do not share accounts, queue, storage or token state. No actual provider action occurs during the stage command.

## Scope boundaries and blockers

**V26 is not a production release or an integration merge.** The new dashboard remains a standalone application. The actual original GitHub checkout could not be cloned from this execution container because outbound DNS access was unavailable. The GitHub connector can read files but earlier branch creation returned HTTP 403; this V26 release is local only. No real job submission, social publish, message send, Google Calendar event, Docker deployment, live HTTPS reverse proxy check, or browser/mobile visual QA was conducted as part of V26.

The new staging script is deliberately *non-destructive*. It is a safe migration artifact for a later staging integration test with a locally accessible original clone, not a replacement for actual module reconciliation and live tests. Credential linting is best-effort; an operator must independently review any original repository for embedded secrets.
