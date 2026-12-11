# ALTRON — Error Report

Baseline runtime, syntax, and integration errors observed during the initial audit (2026-12-06):

| Error ID | Area | Observed Issue | Severity | Status |
| :--- | :--- | :--- | :--- | :--- |
| `ERR-001` | Python Runtime | `python` / `py` executable is not installed on host PATH (`Python was not found`). Node server operates independently. | P2 | `BLOCKED` (Host Python missing; Python files still maintained & hardened) |
| `ERR-002` | Facebook / Instagram | `GET /api/facebook/status` returns `connected: false` until Page ID / Meta Page token is connected via UI or `.env` (`FACEBOOK_PAGE_ID` / `INSTAGRAM_ACCOUNT_ID` empty). | P1 | `BLOCKED` (Needs valid Meta Page token/ID) |
| `ERR-003` | Stock Video API | `GET /api/stock/videos` returns fallback sample clips (`configured: {pexels: false, pixabay: false}`) because `PEXELS_API_KEY` and `PIXABAY_API_KEY` are empty in `.env`. | P2 | `OPEN` (Configurable via `.env`) |
| `ERR-004` | YouTube API Key | `YOUTUBE_API_KEY` is empty in `.env` (OAuth tokens in `youtube_tokens.json` work for authenticated requests, but unauthenticated fallback fails). | P2 | `OPEN` |
| `ERR-005` | Gemini Video Dub | `hindiDubbingService.js` line 87 used hardcoded REST URL for `gemini-3.5-flash-lite` without SDK validation; migrated to `@google/genai` SDK (`gemini-3.5-flash-lite`). | P1 | `FIXED` |
| `ERR-006` | Video Downloads | `uploads/` contains 3 incomplete `yt-dlp` download fragments (`*.f616.mp4.part`, `*.ytdl`) from prior aborted/failed downloads with no cleanup handler. | P2 | `FIXED` (`cleanupTempFiles()` implemented) |
| `ERR-007` | UI Rendering | `lucide@1.88.0` fails to convert `<i data-lucide="youtube">` leaving a `0x0` element; `--accent-orange` CSS token is undefined. | P3 | `FIXED` |
| `ERR-008` | Error Handling | Empty `catch (e) {}` blocks in `server.js` (lines 103, 116, 131–134, 209, 238, 260) and `facebookService.js` (line 12) silently swallow JSON read/write errors; `process.on('uncaughtException')` logs and continues in a potentially corrupted state. | P1 | `FIXED` (Centralized structured logger + error middleware) |
