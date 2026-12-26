# ALTRON V13 — Offline Video Dubbing Studio (local partial milestone)

## Implemented and exercised

- A real subtitle-driven dubbing pipeline: authorized **local MP4 + owner-provided, already-translated UTF-8 SRT** → English or Hindi eSpeak voice → timeline-aligned WAV → FFmpeg muxed MP4 with optional original soundtrack mixing and an embedded selectable subtitle track.
- Does not overwrite original media. All generated files are under `ALTRON_DATA_DIR/rendered_video` with restricted local permissions.
- Authenticated dashboard: Dubbing Studio, queue form, language/voice rate controls, original-audio gain slider, render status, private MP4 preview.
- Authenticated, CSRF-protected HTTP endpoints (`/api/dubbing/capabilities`, `/api/dubbing/jobs`, `/api/dubbing/jobs/{id}/output`).
- SQLite queue state `QUEUED`, `RUNNING`, `RENDERED`, `FAILED`, `INTERRUPTED`; worker restart marks interrupted jobs but never resends/retries them automatically.
- Revalidates source and SRT hashes before rendering. Duplicate queued/running/rendered jobs are rejected.
- Strict authorized media directory and extension checks; no path traversal/symlink inputs; no shell execution; no URL fetching, TTS cloud calls or public publishing.
- SRT parser rejects malformed/overlapping subtitles, empty cues, out-of-range timestamps and oversize inputs. A ceiling on cues and input file bytes bounds resource use; **no fixed source duration limit**.
- Offline generated voice is **basic synthetic eSpeak narration**, not human-quality neural dubbing. Speech longer than a cue is truncated at its cue end. Review timing and audio before use.

## Not implemented or verified

- Automatic speech-to-text transcription / subtitle generation.
- Automatic Hindi ↔ English translation. **The user must provide already-translated SRT**.
- Natural neural TTS, lip synchronization, speaker diarization, multi-speaker overlap, voice cloning, 2D/3D animation.
- Social publication, URL video downloads, external communication. Any real external provider operations require credentials and separate owner consent.
- Browser-based visual QA, production hosting, original-repo merge, live GitHub write permissions.

## Prerequisites

- Python 3.11+ and `pip install -r requirements.txt`.
- Installed executables on `PATH`: `ffmpeg`, `ffprobe`, and **`espeak` or `espeak-ng`** with the English/Hindi voices installed.
- Private, owner-controlled folders for `ALTRON_MEDIA_DIR` (source files) and `ALTRON_DATA_DIR` (SQLite/output).
- `ALTRON_SETUP_TOKEN` (long random secret) for single-admin setup; when serving HTTP on localhost only, set `ALTRON_SECURE_COOKIES=0`. Never use that setting for an internet-exposed deployment.

### Example, on localhost (Linux/macOS)

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
export ALTRON_MEDIA_DIR="$(pwd)/authorized_media"
export ALTRON_DATA_DIR="$(pwd)/private_data"
mkdir -p "$ALTRON_MEDIA_DIR"
export ALTRON_SETUP_TOKEN="$(python -c 'import secrets;print(secrets.token_urlsafe(40))')"
export ALTRON_SECURE_COOKIES=0  # localhost only
uvicorn altron_web.app:app --host 127.0.0.1 --port 8765
```

Then open `http://127.0.0.1:8765`, create your admin, and place your authorized `.mp4` and *translated* `.srt` in `authorized_media/`. The SRT must be valid UTF-8, ordered, non-overlapping and timed within the actual duration of your MP4. Open **Dubbing Studio** to queue the dub.

In a second terminal using the *same* `ALTRON_DATA_DIR` and `ALTRON_MEDIA_DIR`:

```bash
export ALTRON_WORKER_ENABLED=1
python -m altron_web.worker
```

Finished dubbed MP4 files are in `private_data/rendered_video`; use the authenticated dashboard preview. Source files are preserved. The background worker runs only while this process is running, not as a hosted 24/7 service.

### Local tests

```bash
python -m unittest discover -s tests -q
node --check altron_web/static/ui.js
```

The V13 suite includes actual FFmpeg/eSpeak rendering tests and API permissions tests. Test output is in `TEST_RESULTS_V13.txt`. Older patch tests in `patches/` are **not** part of the `tests/` suite; upstream integration is still pending.

## Files changed since V12

- **New:** `altron_web/video_dubbing.py`, `tests/test_video_dubbing.py`, `V13_RELEASE_NOTES.md`, `TEST_RESULTS_V13.txt`.
- **Updated:** `altron_web/app.py`, `altron_web/worker.py`, `altron_web/static/index.html`, `altron_web/static/ui.js`, `README.md`, `DEVELOPMENT_STATUS.md`.
- Existing YouTube connector patches and original GitHub repository remain untouched.

## Next milestone

V14: local/authorized automatic transcription and Hindi–English translation backends (with explicit model installation and language-accuracy review), higher-quality multi-speaker timing and UI validation. No claim of functionality without real model and media tests.
