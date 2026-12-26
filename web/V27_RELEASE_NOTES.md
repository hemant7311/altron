# ALTRON V27 — Read-only Integration QA & Frontend Diagnostics

Status: **local development milestone; NOT production-ready**.

## Implemented code

- `altron_web/qa_v27.py`: strict local HTML/CSS/JS structural QA, labeled controls, navigation-to-view coverage, local-only frontend assets, CSP-safe practices, and runtime dependency reporting. Reports *actual installed availability*, never fictional service connectivity.
- `GET /api/qa/readiness`: requires ALTRON admin session and returns non-secret local checks; no provider API requests, no writes, no external actions.
- Security Dashboard: UI QA and local tool-readiness panel; 17 existing modules preserved.
- `tools/browser_qa_v27.py`: optional isolated localhost Playwright desktop/mobile smoke tool (temporary account and database, no external sends, optional local screenshots). Never reads the operator's actual ALTRON credentials or storage.
- `tests/test_qa_v27.py`: 14 new tests, including tampered HTML, remote asset/script injection checks, missing labels, unauthorized API access and credential-safe reporting.

## Run QA

From the unpacked ZIP directory:

```bash
python -m altron_web.qa_v27
node --check altron_web/static/ui.js
python -m unittest discover -s tests -p 'test_qa_v27.py' -v
```

Optional visual browser QA (requires a **working local Chromium** and Playwright):

```bash
pip install -r requirements-qa.txt
python -m playwright install chromium
python tools/browser_qa_v27.py --output ./qa_outputs
```

The browser tool creates a temporary local server and private database; screenshots contain only a temporary dummy account. If Chromium does not launch or any check fails, it exits nonzero and must **not** be described as visual QA passed.

## Verification on this development turn

- **14/14 new V27 tests passed.**
- **55 existing focused tests passed:** UI V22 (10), V26 integration (13), V24 operations (18), V25 HTTP smoke (1), V23 security reliability (13).
- **69 unique focused tests passed** (the 14 V27 tests were rerun once to confirm).
- `node --check` passed.
- HTML/static 13/13 checks passed.
- Full V27 regression suite attempted, but exceeded the execution time limit; **not fully verified here**. Previous V26 release reported 374/374, a historical result, not a new V27 full-suite result.
- Local Chromium startup timed out in this environment, so **browser desktop/mobile visual QA remains pending**; the optional script is provided for a supported local environment.
- No live LinkedIn/Indeed/Apna/WorkIndia submissions, Facebook/Instagram/YouTube publishing, Google Calendar events or Gmail/WhatsApp sends were performed or verified.
- Original GitHub `hemant7311/altron` repository has NOT been merged or modified. Legacy YouTube connector is not overwritten.
- Existing resource warnings from some older tests remain to investigate; no new regression failures were confirmed in the focused groups above.

## Limitations and next work

1. Run visual QA on a machine with working browser and inspect actual screenshots at 1366x900 and 390x844.
2. Restore and run the complete regression suite (grouped as needed) for final merge validation.
3. Configure only authorized provider accounts, perform separately approved live integration tests and verify provider responses. A configured token is not proof of functionality.
4. Complete actual original GitHub staging/merge with branch protection, regression checks and independent security review.
5. Verify production TLS, Docker, worker deployment, backups and restore drill in the target environment.
