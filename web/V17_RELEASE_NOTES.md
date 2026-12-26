# ALTRON V17 — Advanced 2D Motion Graphics & Animation Studio

**Release type:** local development package; not a production deployment or a complete eight-phase ALTRON implementation.

## New V17 functionality

- Added `altron_web/motion_graphics.py`: offline motion rendering using **Pillow per-frame animation and FFmpeg H.264 encoding**. Frames stream to FFmpeg without storing all frames in memory. No untrusted shell commands, URLs or external assets are evaluated.
- **Animated typography**: rise-and-fade, slide-in, fade/dissolve, progressive typewriter reveal.
- **Scene transitions**: crossfade, horizontal wipe, horizontal slide, clean cut. Nominal video duration stays consistent with `scene_count × seconds_per_slide` to preserve prior V16 behavior.
- **Motion templates**: cinematic/editorial, minimal/clean, kinetic/bold. Four V16 palettes are preserved, plus 16:9, 9:16 and 1:1 outputs. Animated brand header, progress bar and optional drift/push decorations.
- **Responsive private Design Studio**: template dropdowns, timing and transition controls, safe scene storyboard preview and estimated duration. User-entered storyboard text is assigned with `textContent`, not injected into HTML markup.
- **Security**: private authenticated API and previews, CSRF-protected create, validated enums and finite numeric timing, restricted render dimensions, 90-second/1350-frame generated-video resource budget, FFmpeg process deadline, job dedup, output SHA-256 integrity validation, strict no-network/no-autopublishing behavior.
- Maintains V16 PNG thumbnail/infographic functionality, project modules, prior tests and original private data isolation.

## Real local test scope

- Genuine FFmpeg MP4 output for wide, portrait and square aspect ratios.
- Real 2D animated titles and timeline transitions; content timing test; crossfade, slide, wipe and clean-cut tests; Hindi animated video output.
- Existing Video Studio, Job Hunter, Research Studio, WhatsApp approval patches, authentication and other local regression tests. **234/234 automated tests passed** (215 prior + 19 new).
- No actual social media post, job application, API model inference, cloud render or GitHub commit was performed.

## Running the package

The source package is standalone and does **not** overwrite the existing GitHub repository.

1. Python 3.11+ recommended, FFmpeg and FFprobe installed on `PATH`.
2. `python -m pip install -r requirements.txt`
3. Set environment variables for private, **localhost-only** use:

   ```bash
   export ALTRON_DATA_DIR="$PWD/altron_private_data"
   export ALTRON_SETUP_TOKEN="$(python -c 'import secrets;print(secrets.token_urlsafe(40))')"
   export ALTRON_SECURE_COOKIES=0  # localhost HTTP only; NEVER public deployment
   python -m uvicorn altron_web.app:app --host 127.0.0.1 --port 8765
   ```

4. Open `http://127.0.0.1:8765`, complete owner-only first-run setup and sign in.
5. In a second terminal using the same `ALTRON_DATA_DIR`:

   ```bash
   export ALTRON_WORKER_ENABLED=1
   python -m altron_web.worker
   ```

6. Choose **Design Studio → Animated explainer (MP4)**. Enter 1–6 scenes in `Title | Short description` format, choose a template, animated text, transition and timing, check content rights and queue a private render. Select the resulting video in the authenticated design gallery.

**On Windows:** set variables with PowerShell `$env:VARIABLE = 'value'` and ensure FFmpeg is on PATH. Never store the one-time token in the ZIP or expose it in screenshots. Remove `ALTRON_SETUP_TOKEN` after initial setup. On a public HTTPS installation, `ALTRON_SECURE_COOKIES=1` is required, alongside a full independent security review.

## Limits / what is NOT complete

- V17 provides genuine local **2D motion graphics**, not 3D/character animation, AI-generated image assets, photorealistic videos or automatic lip-sync.
- It does not automatically create factual scripts, generate licensed background music, download third-party clips or publish videos.
- It does not verify accuracy of the text supplied by the owner.
- Rendering is limited to up to 6 generated slides, 1–15 s each, 15 fps, capped 90 seconds, with resource guardrails. This cap does **not** apply to source-video editing duration elsewhere in ALTRON.
- Host fonts/layout engines can change rendering results, especially for complex Hindi conjuncts; install suitable Devanagari fonts and preview outputs.
- Browser visual QA on actual mobile devices, original repository merge, live social/job APIs, cloud AI models and 24/7 deployment remain outstanding.
- Previous GitHub branch creation attempts returned 403 and no upstream repository changes are claimed.

## Changed files

- New: `altron_web/motion_graphics.py`
- Updated: `altron_web/graphics_studio.py` (V17 validation, capabilities, renderer integration)
- Updated: `altron_web/app.py` (new secure form fields)
- Updated: `altron_web/static/index.html`, `ui.css`, `ui.js` (responsive motion editor and storyboard)
- New: `tests/test_motion_graphics_v17.py`
- New: `demo/V17_*` — three locally rendered MP4 demonstrations and one preview contact sheet
- New: `V17_RELEASE_NOTES.md`, updated status and package checksum files

## Next suggested milestone

V18: more advanced visual asset sourcing/AI graphics where licensed and authorized, then communication/calendar integrations, voice assistant completion, live platform verification, UI browser testing and deployment.
