# ALTRON V18 — Licensed Visual Asset Library & Editorial Graphics

**Scope:** Local standalone development milestone built on V17. This is not the finished eight-phase autonomous ALTRON project or a deployed production service. The upstream `hemant7311/altron` repository has **not** been modified (prior write authorization returned 403).

## Implemented in V18

- Owner-only **Visual Asset Library** with authenticated upload and CSRF protection (`POST /api/design/assets`).
- PNG/JPEG/WebP static image imports, **3 MiB upload limit**, decoded dimensions constrained to 10 million pixels, normalized to safe metadata-stripped RGB PNG (max side 3000 px).
- **Owner-declared license records**: owned, CC0, CC BY (credit/reference required), licensed stock (reference required). These are not independently verified. Never assume a source is licensed merely because an asset imported.
- SHA-256 checks on read, private files, immutable asset IDs, duplicate content detection, metadata-stripping, symlink and path-tamper rejection.
- **Editorial**, **Split**, and existing **Classic** graphic layouts; cover/contain image fitting; adjustable editorial dark-overlay opacity for text readability; 16:9, 9:16, 1:1 output.
- Real PNG export and private preview in Design Studio. CC BY images have visible credit and credit/license source recorded in PNG metadata.
- Existing V17 animated explainer features retained (not extended to uploaded photo layers in V18).
- 17 V18 dedicated API/render/security tests, plus 234 existing V17 tests, totaling 251. All tested locally; no live external services.

## Local setup

Install Python 3.11+ dependencies and FFmpeg/FFprobe for older video modules as documented in `README.md`.

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
export ALTRON_SETUP_TOKEN="$(python -c 'import secrets; print(secrets.token_urlsafe(40))')"
export ALTRON_DATA_DIR="$(pwd)/private_data"
export ALTRON_SECURE_COOKIES=0  # localhost HTTP ONLY
uvicorn altron_web.app:app --host 127.0.0.1 --port 8765
```

In a second terminal, with same `ALTRON_DATA_DIR`:

```bash
ALTRON_WORKER_ENABLED=1 python -m altron_web.worker
```

Open `http://127.0.0.1:8765`, perform protected single-admin setup, then visit **Design Studio**. Upload a permitted image to your **Licensed Visual Asset Library**, choose an asset and layout, and queue an offline render. The worker produces a private PNG; retrieve it from the authenticated dashboard.

On Windows use PowerShell environment variable syntax. Never expose the local development server to the internet, and do not set `ALTRON_SECURE_COOKIES=0` for public deployments. No assets, API keys, logins or passwords are preloaded.

## Local API contracts

- `GET /api/design/assets`: authorized listing, with license metadata.
- `POST /api/design/assets`: `title`, `image_base64`, `license_type`, `license_ref`, `attribution`, `rights_checked=true` (login + CSRF).
- `GET /api/design/assets/{id}/preview`: owner-only PNG preview, SHA verified.
- `POST /api/design/jobs`: existing design parameters plus optional `layout`, `asset_id`, `asset_fit`, `overlay_opacity` for static PNG. The server pins asset digest, license declaration and credit metadata into the job record. Worker rejects changed assets.
- `GET /api/design/jobs/{id}/output`: owner-only rendered PNG or previous MP4.

## Security and limitations

1. The system **does not search, download or generate AI images**. Users must supply imagery they can legally use. Asset license metadata is declarative, not a license verification service.
2. A public CDN, external publishing, a generative image model, animated background images, vector/SVG uploads and professional layered PSD export are **not implemented**.
3. Automated browser/mobile visual QA and external penetration testing are **not completed**. The V18 tests include actual PNG exports and mocked browser HTTP requests, not a production UI browser test.
4. Pre-existing speech and social connectors retain their earlier limitations. No actual job submission, social post, calendar booking, external API mutation or background hosting was performed in V18.
5. Local SQLite/data storage and owner login must be production-hardened and backed up before deployment. Do not replace original GitHub code blindly: this is a standalone local snapshot plus selective patches.

## Verification

```bash
python -m unittest discover -s tests -p 'test_*.py' -q
node --check altron_web/static/ui.js
python generate_v18_demos.py  # optional local procedurally generated sample media
```

The `demo/V18_*` images are **procedural sample assets**, not photos scraped from the web or AI-generated output. All source assets in this ZIP are synthetic demonstration data. The packaged demo PNGs show the actual local compositor's output.

**Extracted-package verification:** all 251 tests passed in smaller groups (59 + 38 + 44 + 95 + 15). The initial single-process extracted test attempt timed out; after splitting the tests and setting the tests import path for module-name invocation, all groups passed. Details are in `V18_TEST_RESULTS.txt`.
