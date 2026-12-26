# V25 Original GitHub Read-Only Audit — 2026-12-21

Source: GitHub connector read access to `hemant7311/altron`, default branch `main`.
GitHub source-file hashes below are Git **blob SHA-1**, not SHA-256 of local files.

| Main-branch file | Git blob SHA | Finding |
|---|---|---|
| `main.py` | `6a9bdafa864baf77bea90422687a7e020be35052` | Legacy interactive entry point; new web app is not its direct replacement. |
| `agent_core.py` | `515284494c8e708ab59031d1c250010eae0dd6ba` | Legacy autonomous orchestration. |
| `auto_apply_bot.py` | `8c6885621110281f52fe139fe7c20c7a57d2feeb` | Contains fake `SUBMITTED_SUCCESSFULLY` application records. Not fixed on `main`. |
| `social_connectors/youtube_connector.py` | `83221b3e022d369d473fc26668dab649a00be1b1` | Must preserve untouched until separately verified. |

The standalone V25 ZIP contains `patches/` with proposed safety fixes; it does **not** include a complete original checkout. The new `integration_audit.py` checks the full original folder **when the operator supplies a local clone**. GitHub repository write/branch creation previously returned 403, so no merge has been performed. Actual installed YouTube connection and token validity have not been inspected.

**Release gate:** original repository comparison, testing and safe Git branch integration remain blocked; V25 source code is a local development artifact only.
