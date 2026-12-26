# ALTRON V14 — Automatic Speech-to-Text & Offline Translation (local milestone)

## Implemented

- New `altron_web/speech_pipeline.py`: a real offline **faster-whisper** backend adapter for authorized local MP4 videos with audio. Transcription detects Hindi/English, produces timestamped SRT, and performs language translation using installed offline **Argos Translate** model packs. Whisper's direct speech-to-English translation is supported as a fallback when Hindi-to-English Argos translation is not installed.
- All model inference uses a **local model directory** (`ALTRON_WHISPER_MODEL_DIR`) and `local_files_only=True`. No automatic model downloads, paid API calls, uploads or outbound content actions.
- Validated source-video file, permissions, source SHA-256, audio stream, model configuration, SRT timestamps and bounded segment size. Missing dependency/model, unsupported language or absent translation direction fails without fabricated transcripts.
- Private SQLite speech job states: `QUEUED`, `RUNNING`, `READY_FOR_REVIEW`, `APPROVED`, `FAILED`, `INTERRUPTED`; no silent retries after interruptions.
- Authenticated API endpoints for job queue, capabilities, private source/target SRT access and CSRF-protected human approval. Reviewed SRTs can be exported into `ALTRON_MEDIA_DIR` for the existing V13 Dubbing Studio.
- New **Speech & Translation** tab with model readiness, Hindi/English language selectors, job cards, protected SRT links, review checkboxes and one-click transfer of approved filenames into Dubbing Studio.
- Original V13 dubbing engine, YouTube connectors and other code remain unchanged.

## Setup — local/private use only

1. Install Python requirements in a venv: `pip install -r requirements.txt`.
2. Install optional packages: `pip install -r requirements-speech.txt`.
3. Install `ffmpeg`, `ffprobe`, plus `espeak` / `espeak-ng` if using V13 dubbing.
4. Obtain a trusted, correctly converted **local CTranslate2 Whisper model directory**. Its folder must contain `model.bin`, `config.json`, `tokenizer.json`. Model downloads and licenses are the operator's responsibility. Do not put model files/secrets in Git.
5. Set `ALTRON_WHISPER_MODEL_DIR` to its absolute directory path. Keep `ALTRON_MEDIA_DIR`, `ALTRON_DATA_DIR`, `ALTRON_SETUP_TOKEN`, cookies and other settings according to `README.md`.
6. For translation **English → Hindi**, install an appropriate Argos Translate offline model pack, if available. For **Hindi → English**, Argos is preferred when installed; faster-whisper speech-translation to English is a fallback. Missing directions are shown in the UI.
7. Start the private FastAPI backend and enable the separate local worker (`ALTRON_WORKER_ENABLED=1`) using the README's run commands.
8. Put a video you own or have permission to process in `ALTRON_MEDIA_DIR`. In **Speech & Translation**, queue the video and select language/target. Inspect **both** generated SRTs and timings. Check the three required approvals. Use the reviewed SRT in **Dubbing Studio** for real local dubbed MP4 rendering.

No fixed video duration limit is used, but CPU, storage, model performance and worker resources still determine which videos can be processed. The app currently runs ASR on CPU and loads the configured model per job; longer video processing may be slow. This build must not be exposed publicly without production hardening.

## What was actually tested

- **182/182 local tests passed** (V13: 164; V14: 18), including real MP4 creation and real V13 dubbed MP4 output from an **explicitly mocked transcript**.
- New ASR/translation inference was **mocked** in automated tests. The development environment did not have `faster-whisper`, Argos Translate packages or trained model weights installed, so genuine automatic speech recognition and translation quality/end-to-end model execution were **NOT VERIFIED**.
- Frontend JavaScript parser, HTML element IDs and Python compilation validated; browser visual QA not performed.
- GitHub write access has previously returned HTTP 403; this standalone package is not merged into the original GitHub repository.

## Security limitations and remaining tasks

- Machine transcript and translation must receive owner review; a local model output is not factually verified just because it exists.
- Natural neural TTS, lip-sync, speaker diarization, professional animation, live social publication, real job submissions and production 24/7 hosting remain pending.
- For production: enforce HTTPS, persistent login rate limits, audit the original repository, secure external providers, add backups/monitoring and perform end-to-end authorized platform tests.

## References

- faster-whisper code and model behavior: https://github.com/SYSTRAN/faster-whisper
- Argos Translate docs: https://argos-translate.readthedocs.io/en/latest/
