# ALTRON V16 — Private Graphics & 2D Motion Studio

**Status:** local development milestone; not production deployed, no third-party publishing, no AI/3D graphics generation. Existing GitHub repository has **not** been updated.

## Implemented and locally tested

- New `altron_web/graphics_studio.py` makes actual **PNG thumbnails** (16:9 / 9:16 / 1:1), **infographics** (up to five concise points), and **silent MP4 2D animated explainers** (up to six scenes; Ken Burns camera motion and cuts between slides).
- Four self-contained palettes: midnight, ocean, violet and ember. Owner-supplied brand name, headline, description, and slide text. Supports available Hindi/Devanagari fonts in the local development environment (Pillow + RAQM + Noto Devanagari fonts). Does not fetch graphics from the internet.
- New authenticated, CSRF-protected `Design Studio` dashboard with responsive forms, render queue, private previews, status and output links.
- Persistent SQLite `design_jobs`, deduplication of identical specifications, worker-only rendering, safe interruption handling and no automatic retry of failed/interrupted jobs.
- User-supplied copy and rights/accuracy check required. No real claims are invented. Outputs have sha256 verification and are restricted to the private `ALTRON_DATA_DIR/graphics_studio/` directory. No uploaded network/remote URLs, no arbitrary filesystem paths or shell commands.
- 18 new local tests (plus prior 197 regression tests), including real PNG and MP4 rendering, Hindi text, vertical motion video, authentication, CSRF, SHA-256 tampering, symlink protection, and existing module regression.

## Setup

From ZIP root after extraction:

```bash
python -m pip install -r requirements.txt
# Install ffmpeg and ffprobe separately through the OS package manager.
# Optional for Devanagari titles: Noto Sans Devanagari fonts and Pillow with RAQM support.
export ALTRON_DATA_DIR="$PWD/altron_private_data"
export ALTRON_SETUP_TOKEN="$(python -c 'import secrets; print(secrets.token_urlsafe(32))')"
export ALTRON_SECURE_COOKIES=0  # LOCAL HTTP ONLY; production requires HTTPS and 1
python -m uvicorn altron_web.app:app --host 127.0.0.1 --port 8000
```

Launch an explicit local worker in a **second** terminal with the **same** `ALTRON_DATA_DIR`:

```bash
export ALTRON_DATA_DIR="$PWD/altron_private_data"
export ALTRON_WORKER_ENABLED=1
python -m altron_web.worker
```

Then open `http://127.0.0.1:8000`, set up your single admin with the setup token, sign in, and select **Design Studio**. For first-run setup token, copy the value you generated in the first terminal before beginning setup. Do not include tokens in screenshots or public commits. For a real deployment, add TLS, storage backup and isolated service credentials.

> On Windows, replace `export` with PowerShell `$env:VARIABLE='value'` and install FFmpeg to PATH.

Run checks: `python -m unittest discover -s tests -v` (215 tests passed locally). `node --check altron_web/static/ui.js` passed.

## Deliberate limitations

- Animated scenes are **silent 2D motion designs**, not AI videos, character animation, 3D modeling, lip-sync or generative image creation. Scenes are linked with cuts, not timeline crossfade editing.
- Text and facts are owner-supplied. The renderer is **not a fact checker**; preview/review the output before any external release.
- A resource cap applies to *generated slides* (up to six slides, each 1–15 seconds), **not** to the duration of any existing video you edit elsewhere in the project.
- Fonts installed on the deployment host affect text appearance; Hindi shaping needs a suitable font + layout engine.
- No external publishing, API credentials, accounts, hosted worker, GitHub commits, browser visual QA, or all-eight-phase production sign-off.
- Private previews are gated by admin session; still do not deploy publicly without independent security review and HTTPS.

## Files changed

- `altron_web/graphics_studio.py` — new local compositor/renderer/queue.
- `altron_web/app.py` — new authenticated design routes, database initialization.
- `altron_web/worker.py` — local design queue worker and interrupted-task recovery.
- `altron_web/static/index.html`, `ui.js`, `ui.css` — responsive Design Studio.
- `requirements.txt` — Pillow dependency.
- `tests/test_graphics_studio_v16.py` — render/API/security tests.
- `demo/` — illustrative sample assets, made locally from supplied sample text.

## Next task

V17: improve advanced animated graphics with timeline transitions, kinetic text and template presets, then implement additional communication and voice modules with explicit permissions. The remaining eight-phase project is not complete.
