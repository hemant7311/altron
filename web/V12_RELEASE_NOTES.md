# ALTRON V12 — Local Video Editing & Production (development milestone)

## Delivered and tested

- New `altron_web/video_editor.py` **real local FFmpeg rendering engine**: precise trim by second, merge compatible MP4 inputs, 16:9/9:16/1:1 aspect padding, audio mute/gain, optional UTF-8 SRT subtitles embedded as **switchable MP4 subtitle tracks**. Audio and video are re-encoded to H.264/AAC, and the output is verified using `ffprobe` before being atomically placed in private storage.
- Private **Video Studio** screen in the responsive UI: edit form, input video metadata inspection, job queue, completed output duration, HTML5 preview and authenticated MP4 output link. Original source MP4s are never overwritten.
- Private authenticated APIs: `GET /api/media-edits`, `GET /api/media-edits/inspect?filename=...`, `POST /api/media-edits`, `GET /api/media-edits/{job_id}/output`.
- Local worker handles media jobs in the opt-in process. SQLite records `QUEUED → RUNNING → RENDERED` or `FAILED`; interrupted renders become `INTERRUPTED` after worker restart. **No automatic retries**, no external platform actions, no arbitrary URL fetches, and no implicit upload.
- Local validation: explicit rights acknowledgment, whitelist of `.mp4` and `.srt` filenames, strict folder confinement, no media symlinks, input size limits, source SHA256 sealed on queue and rechecked before render, duration/time checks, no shell interpolation, FFmpeg protocol allowlist, private output permissions, authenticated download and CSRF for job submissions. Concat inputs require matching stream properties.
- New tests use **real synthetic FFmpeg MP4 inputs** and verify actual rendered duration, aspect ratio, audio removal, subtitles, content hashing, job recovery, access restrictions and worker/API integration. Existing V11 tests remain in the package.

## How to run locally

Requires Python 3.11+, package `requirements.txt`, and **FFmpeg + FFprobe available on PATH**. Production installation must use approved software packages. This is a private development application; **do not expose HTTP port to the public internet**.

```bash
# Windows PowerShell example
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
$env:ALTRON_DATA_DIR = "$pwd\private_data"
$env:ALTRON_MEDIA_DIR = "$pwd\private_media"
$env:ALTRON_SETUP_TOKEN = python -c "import secrets;print(secrets.token_urlsafe(40))"
$env:ALTRON_SECURE_COOKIES = '0'  # only localhost HTTP
New-Item -ItemType Directory -Force $env:ALTRON_MEDIA_DIR
python -m uvicorn altron_web.app:app --host 127.0.0.1 --port 8765
```

In another terminal using **the same** `ALTRON_DATA_DIR` and `ALTRON_MEDIA_DIR`:

```powershell
$env:ALTRON_WORKER_ENABLED = '1'
python -m altron_web.worker
```

1. Copy a video you are authorized to edit to `ALTRON_MEDIA_DIR` (example `demo.mp4`). Put a UTF-8 `.srt` file there if you want optional switchable subtitles. Do not use videos copied from third parties without editing rights.
2. Sign in, open **Video Studio**, choose `Trim`, `Merge` or `Process / resize`, inspect input duration and enter filenames only. Confirm media rights. **Queue local video render**.
3. Run the opt-in worker, select **Refresh render status**, and preview the rendered MP4 when state is `RENDERED`.
4. Finished files live under `ALTRON_DATA_DIR/rendered_video`, and are only available through owner-authenticated output endpoints. Copy the inspected final MP4 to an approved `ALTRON_MEDIA_DIR` path before using the separate V11 publishing authorization workflow.

## Limits and remaining tasks

- **This is not a full advanced video editing suite.** It does not yet provide AI video generation, automatic speech transcription, auto-caption generation, speech dubbing, voice synchronization, 2D/3D animation, scene detection, keyframe timelines, timeline drag-and-drop editing or audio mixing with licensed music. Those remain subsequent development tasks.
- SRT captions are embedded switchable text, **not burned into frames**. To create new captions, provide a valid `.srt` file; this release does not generate transcripts.
- Local media is **not automatically fetched from URLs**. Authorized URL ingestion, server-side upload, expanded codec support and progress percentages remain future work.
- **No fixed maximum video duration.** Individual source files currently have a **2 GiB size limit**, render timeout defaults to 1800 seconds (`ALTRON_MEDIA_RENDER_TIMEOUT` permits 30–86400 seconds), and processing depends on available storage/CPU. Configure limits to suit the device; no 24/7 hosted worker is deployed.
- Existing V11 and older features are included in this standalone package, but were **not merged into the original GitHub repo**. The GitHub integration previously returned 403 on branch creation.
- No live YouTube, Instagram, Facebook, WhatsApp, job-platform or other external action was performed by V12. No end-to-end browser visual test or original upstream full-regression test was performed. The new editor was tested with synthetic local videos.

## Validation

Run `python -m unittest discover -s tests -v`, `python -m compileall -q altron_web tests` and `node --check altron_web/static/ui.js`. Unit/API tests of previously mocked provider adapters do **not** certify live integrations.

## References

- [FFmpeg command-line documentation](https://ffmpeg.org/ffmpeg.html)
- [FFprobe media inspection documentation](https://ffmpeg.org/ffprobe.html)
- [FFmpeg filters documentation](https://ffmpeg.org/ffmpeg-filters.html)
- [FFmpeg concat demuxer documentation](https://ffmpeg.org/ffmpeg-formats.html#concat-1)
