# V25 Local Verification Report

Python: 3.13 (test environment). Test runner: unittest. Node.js used for frontend JS syntax and link-safety tests.

| Test batch | Count | Status |
|---|---:|---|
| Core (incl. V25 integration, recovery, UI security and real HTTP smoke) | 222 | PASS |
| Graphics/animation | 69 | PASS |
| Media/video/audio | 57 | PASS |
| Legacy V23 security regression | 13 | PASS |
| **Total** | **361** | **PASS** |

V25's 12 additional tests cover: original clone audit read-only and missing connector behavior; symlink escape protection; backup/isolated SQLite restore with original left unchanged; corrupt/symlink DB refusal; sanitized CLI reporting; preflight DB symlink checks; unsafe frontend external links; genuine localhost Uvicorn setup/login/protected endpoints/logout flow including origin/CSRF rejections.

### Limits

- Local and simulated provider tests are not evidence of real LinkedIn/Indeed/Apna/WorkIndia applications, YouTube/Instagram/Facebook posts, WhatsApp/Gmail sends or Google Calendar events.
- No new GitHub commit, live Docker deployment, reverse proxy verification, independent pentest, or actual mobile/browser visual testing.
- A complete original-repository checkout was not available for executing `integration_audit.py` against the real repo; tests used deterministic fixtures.
- SQL backup/restore drill validates an isolated copy of DB only, **not** private media/credential restoration or user-hosted disaster recovery.
