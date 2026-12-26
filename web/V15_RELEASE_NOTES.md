# ALTRON V15 — Local Voice Quality and Synchronization Milestone

## What's new

- The existing V13–V14 **Dubbing Studio** gains an optional **Piper offline neural TTS** adapter (`altron_web/voice_quality.py`). Natural voice synthesis requires the owner to install the `piper` executable and compatible, licensed ONNX voice files separately; **no model, executable, voice identity, API credential, or large artifact is bundled**.
- `ALTRON_PIPER_VOICES_DIR` must name an absolute directory containing trusted `<voice-id>.onnx` and `<voice-id>.onnx.json` files. The directory must not be a symlink. Files must be regular, non-symlinked and within that directory; no client-supplied paths or downloads are allowed.
- The voice catalog reads each voice's config language and exposes only `en` / `hi` voices to the authenticated admin. A model SHA-256 and config SHA-256 are stored with queued jobs; the worker revalidates the selected model before producing any audio. The UI filters voice options by selected dubbing language.
- **Synchronization modes:** `fit` can accelerate an overlong cue into the SRT window (at most 4x; no pitch-shifting to imitate specific people), `strict` rejects overlong cues, and legacy `trim` clips overflow. The original translated SRT remains authoritative. Not every subtitle will sound natural at 4x; correct subtitles or re-time the source when necessary.
- **Narration gain:** configurable 0.5–2.0 factor. FFmpeg limits the rendered mix to reduce digital clipping. Existing soundtrack gain remains separately configurable.
- The default eSpeak path is preserved for backward compatibility and requires no neural models. No original source media is overwritten; outputs remain local and owner-only.
- Existing admin session/CSRF protections and worker queue remain in effect; nothing is uploaded, posted, or sent externally.

## How to try V15 locally

1. Install Python dependencies from `requirements.txt`, plus system FFmpeg, FFprobe, and eSpeak as described in the main README. For neural voices, separately install a reputable `piper` executable compatible with CLI options `--model`, `--config`, `--output_file`, and `--length_scale`.
2. Obtain a model for your target language from a trusted provider and **check its specific license and consent requirements** before use. Place both `.onnx` and `.onnx.json` in a private, absolute directory; do not commit voice models to GitHub.
3. Configure the environment: `ALTRON_PIPER_VOICES_DIR=/absolute/path/to/voices`. On Windows PowerShell: `$env:ALTRON_PIPER_VOICES_DIR="C:\\path\\to\\voices"`.
4. Start the existing API/worker with owner authentication. In **Dubbing Studio**, choose language and `Piper`; select a matching installed voice, choose `Fit` for short cue windows, confirm media rights and queue the local render. If Piper is absent, use built-in eSpeak instead.
5. Review the output video/audio, subtitle accuracy and pronunciation before publication anywhere. No public publishing is triggered by this module.

## Verification and known limitations

- **197/197 local automated tests passed** (182 baseline + 15 V15-specific), including actual FFmpeg video renders using installed eSpeak, unit tests for Piper adapter invocation with a **simulated CLI**, model tamper checking, selection safety, subtitle timing, authentication/CSRF and UI structure checks.
- **Real Piper neural model inference and voice quality were NOT tested** in this environment because no Piper executable or compatible licensed ONNX voice model was installed. A fake test model is not a neural voice quality demonstration.
- This is not real-time lip-sync, emotion-preserving translation, voice cloning, or advanced animation. Naturalness depends on the installed model and translation quality. Neural model loading once per subtitle cue may be slow for long video segments.
- End-to-end visual browser QA and hosted deployment remain outstanding. Live platform publishing, job submission, the full original GitHub repository integration and all eight production phases also remain outstanding.

### Technical notes

- Python module: `altron_web/voice_quality.py`
- Changes: `altron_web/video_dubbing.py`, `altron_web/app.py`, `altron_web/static/index.html`, `altron_web/static/ui.js`
- New tests: `tests/test_voice_quality_v15.py`
- Run: `python -m unittest discover -s tests -q`.
- Piper CLI reference: https://github.com/rhasspy/piper/blob/master/src/cpp/main.cpp
- Treat every voice model and its config as trusted executable-adjacent local data; verify third-party downloads out of band.
