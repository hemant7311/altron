# ALTRON — Bug Report & Tracking Log (Tasks 02–03)

Status Legend: `OPEN` | `IN PROGRESS` | `BLOCKED` | `TESTING` | `FIXED`

---

## P0 — CRITICAL BUGS

### BUG-001
- **Priority**: P0
- **Category**: Security / Authorization
- **Affected File**: `server.js`
- **Affected Function**: Global Express middleware & all `/api/*` + `/uploads` routes
- **Description**: Zero authentication or authorization exists on the dashboard, private APIs, or uploaded/edited media files.
- **Steps to Reproduce**: Request `GET /api/profile`, `POST /api/jobs/apply`, or `GET /uploads/...` without any cookie or token.
- **Expected Result**: Unauthenticated requests return `401 Unauthorized` (and dashboard presents login screen).
- **Actual Result**: Full PII, resume/media files, and destructive actions are publicly accessible.
- **Root Cause**: No session, password hashing, or auth middleware implemented.
- **Recommended Solution**: Implement `bcryptjs` + `express-session` (`connect-mongo`) admin login, rate-limited `/api/auth/login`, CSRF protection, and `requireAuth` middleware on all private APIs and `/uploads`.
- **Verification Method**: Integration test verifying `401` before login and `200` after login.
- **Current Status**: `FIXED` (Verified via `tests/api.integration.test.js`)

### BUG-002
- **Priority**: P0
- **Category**: Security / Privacy
- **Affected File**: `.gitignore`, `Hemant_Rathore_Resume.jpg`, `applicant_profile.json`, `auto_applied_jobs.json`, `scheduled_interviews.json`, `public/index.html`
- **Affected Function**: Static HTML profile bar & Git repository tracking
- **Description**: Personal resume image, phone number, email, and application records are committed in Git (`ee519a7`) and hardcoded in `public/index.html`.
- **Steps to Reproduce**: Run `git ls-files` and inspect `public/index.html` lines 387–394.
- **Expected Result**: Private PII/resume/runtime data is excluded from Git and only loaded from authenticated backend APIs.
- **Actual Result**: Full PII is tracked in Git and rendered in unauthenticated HTML.
- **Root Cause**: Incomplete `.gitignore` and hardcoded HTML profile bar.
- **Recommended Solution**: Update `.gitignore`, untrack private data files with `git rm --cached`, load profile dynamically after auth, and document Git history cleanup + credential rotation.
- **Verification Method**: `git ls-files` confirms private files are untracked; unauthenticated `GET /` contains no personal phone/email/resume.
- **Current Status**: `FIXED` (Untracked from Git index + PII removed from static HTML; `SECURITY_AUDIT.md` documents history-rewrite & key rotation for owner)

### BUG-003
- **Priority**: P0
- **Category**: Security / Path Traversal
- **Affected File**: `server.js`
- **Affected Function**: `app.post('/api/youtube/upload')` (line 316)
- **Description**: `uploadedPath` from `req.body` is joined directly with `__dirname` without verifying it stays inside `uploads/`.
- **Steps to Reproduce**: Send `POST /api/youtube/upload` with `uploadedPath: "../../.env"` or `"client_secret.json"`.
- **Expected Result**: Reject any path outside allowed `uploads/` subdirectories with `400/403`.
- **Actual Result**: `targetFile` resolves to arbitrary files inside or outside the repository.
- **Root Cause**: Missing `path.resolve` containment check.
- **Recommended Solution**: Resolve canonical path and enforce containment inside `uploads/` (or look up media ID from DB), rejecting traversal attempts.
- **Verification Method**: Security unit/integration test sending `../` payloads returns `400`/`403`.
- **Current Status**: `FIXED` (Verified via `tests/security.test.js` & `tests/api.integration.test.js`)

### BUG-004
- **Priority**: P0
- **Category**: Security / SSRF & DoS
- **Affected File**: `server.js`
- **Affected Function**: `app.post('/api/video/edit')` (lines 442–493)
- **Description**: `videoUrl` only checks `/^https?:\/\//i` without validating DNS/IPs, redirects, or response byte limits (`dlRes.arrayBuffer()`).
- **Steps to Reproduce**: Submit `videoUrl: "http://127.0.0.1:3000/api/profile"` or `http://169.254.169.254/...` or a multi-GB URL.
- **Expected Result**: Block loopback, private, link-local, and metadata IPs after DNS resolution and redirect checks; stream with size and timeout caps.
- **Actual Result**: Server fetches internal/loopback targets and buffers unbounded responses into RAM.
- **Root Cause**: Missing SSRF validator and streaming size guard.
- **Recommended Solution**: Implement `urlValidator.js` with `dns.lookup` IPv4/IPv6 private-range blocking, `redirect: 'manual'` re-validation, streaming byte cap (500 MB), and magic-byte video verification.
- **Verification Method**: Unit + integration tests against `127.0.0.1`, `10.0.0.1`, `169.254.169.254`, `::1`.
- **Current Status**: `FIXED` (Verified via `tests/security.test.js` & `tests/api.integration.test.js`)

### BUG-005
- **Priority**: P0
- **Category**: Security / XSS
- **Affected File**: `public/index.html`
- **Affected Function**: `log()`, `fetchYouTubeChannel()`, `runAutoVideoEdit()`, `findCreativeCommonsVideos()`, `searchFreeStockVideos()`
- **Description**: Unsanitized API strings (video titles, error messages, transcripts, stock URLs) and user command text are injected directly into `innerHTML`.
- **Steps to Reproduce**: Enter `<img src=x onerror=alert(1)>` in `#userCommand` and click Execute.
- **Expected Result**: User input and API strings are rendered safely as text nodes (`textContent`).
- **Actual Result**: `log()` writes raw string into `feed.innerHTML`, executing injected markup.
- **Root Cause**: Direct string interpolation into `innerHTML`.
- **Recommended Solution**: Replace all unsafe `innerHTML` usage with `document.createElement` + `textContent` and strict URL scheme validation (`http:`/`https:` only).
- **Verification Method**: Automated/manual XSS payload test confirms no script execution.
- **Current Status**: `FIXED` (All unsafe `innerHTML` replaced with `el()` / `textContent` and strict CSP)

---

## P1 — HIGH BUGS

### BUG-006
- **Priority**: P1
- **Category**: Voice Assistant / AI Integration
- **Affected File**: `public/index.html`, `server.js`
- **Affected Function**: `toggleVoiceRecognition()`, `app.post('/api/chat')`
- **Description**: Voice assistant requires clicking `#micBtn` (`continuous = false`, no `"Hello Altron"` wake-word), and `/api/chat` uses 5 hardcoded `if/else` keyword checks instead of Gemini AI with live tools—causing repeated canned tasks instead of answering A–Z live questions.
- **Steps to Reproduce**: Say `"Hello Altron"` without clicking mic, or ask `"YouTube par kitne subscribers aur views hain?"` or `"Kis video ko edit kiya?"`.
- **Expected Result**: Hands-free wake mode activates on `"Hello Altron"`, and `/api/chat` invokes Gemini with live tools to answer real metrics/statuses.
- **Actual Result**: Mic stays off until clicked; `/api/chat` returns static status string or repeats fixed content/job mocks.
- **Root Cause**: Missing continuous wake-word listener and missing Gemini function-calling backend.
- **Recommended Solution**: Add continuous wake-word listener mode in frontend + Gemini 2.5 Flash function-calling agent in backend wired to live YouTube, Meta, MongoDB, FFmpeg, Calendar, and Gmail services.
- **Verification Method**: Integration test on `/api/chat` + browser test verifying wake-word UI & live tool responses.
- **Current Status**: `FIXED` (Verified live in browser: Gemini `gemini-3.5-flash-lite` called `get_youtube_live_metrics` & `get_jobs_and_interviews` returning live subscribers=3, views=3,806, real jobs; `"Hello Altron"` hands-free wake toggle verified in `public/js/voice.js`)

### BUG-007
- **Priority**: P1
- **Category**: Logical Error / Fake Automation
- **Affected File**: `server.js`, `auto_apply_bot.py`, `job_hunter.py`
- **Affected Function**: `runJobApplyInternal()`, `AutoApplyBot.run_auto_apply_cycle()`, `JobHunter.scan_job_openings()`
- **Description**: Job automation fabricates fake `"Verified Partner Company"` records and marks them `AUTO_APPLIED_SUCCESS` / `SUBMITTED_SUCCESSFULLY` without querying any real job source.
- **Steps to Reproduce**: Click `Run 1-Click Auto-Apply Sweep` or call `POST /api/jobs/apply`.
- **Expected Result**: Discover real jobs from permitted APIs/feeds, score match against `applicant_profile.json`, generate draft cover letters, and require user approval before tracking/applying via official links.
- **Actual Result**: Appends 8 fabricated applications into `auto_applied_jobs.json`.
- **Root Cause**: Placeholder simulation code left in production path.
- **Recommended Solution**: Replace with real permitted job feed discovery (Remotive, Arbeitnow, RemoteOK, RSS, optional Adzuna/SerpAPI), real skill matching, and explicit approval tracking.
- **Verification Method**: Unit + integration tests verifying real feed parsing and zero fabricated `AUTO_APPLIED_SUCCESS` records.
- **Current Status**: `FIXED` (Replaced with Remotive/Arbeitnow/Adzuna discovery + skill matching + explicit approval gate; verified in `tests/`)

### BUG-008
- **Priority**: P1
- **Category**: Logical Error / Fake Calendar & WhatsApp
- **Affected File**: `server.js`, `whatsapp_manager.py`
- **Affected Function**: `processWhatsAppInternal()`, `WhatsAppInterviewManager.process_incoming_message()`
- **Description**: WhatsApp handler creates local JSON entries claiming `CONFIRMED_IN_GOOGLE_CALENDAR` without calling Google Calendar API or WhatsApp Cloud API.
- **Steps to Reproduce**: Click `Test Recruiter Inquiry & Auto-Book` or call `POST /api/whatsapp/message`.
- **Expected Result**: Use official WhatsApp Cloud API webhook/send (or return `BLOCKED` / draft status if credentials unavailable) and create real Google Calendar events only after API confirmation.
- **Actual Result**: Writes fake confirmed event locally for tomorrow 3:00 PM IST.
- **Root Cause**: Mock implementation without Google Calendar or Meta WhatsApp API integration.
- **Recommended Solution**: Implement real Google Calendar API v3 service + WhatsApp Cloud API webhook/reply service with explicit human approval.
- **Verification Method**: Integration tests verifying draft vs. API-confirmed status and real Google Calendar API calls when authorized.
- **Current Status**: `FIXED` (Real Google Calendar API v3 + Gmail readonly + Meta WhatsApp Cloud API implemented; live WhatsApp send marked `BLOCKED` when Cloud API credentials are unconfigured)

### BUG-009
- **Priority**: P1
- **Category**: Logical Error / Fake Publishing & Content
- **Affected File**: `server.js`, `social_connectors/youtube_connector.py`, `social_connectors/meta_connector.py`
- **Affected Function**: `generateContentInternal()`, `app.post('/api/media/upload')`, Python connectors
- **Description**: `generateContentInternal()` returns identical hardcoded JSON instead of calling Gemini; `/api/media/upload` marks `PUBLISHED_DIRECTLY` without calling YouTube/Facebook/Instagram APIs.
- **Steps to Reproduce**: Call `POST /api/content/generate` twice or `POST /api/media/upload` with `autoPublish=true`.
- **Expected Result**: Content generation calls Gemini API (marking `ai_generated` vs `fallback`), and direct publishing dispatches real upload jobs and tracks real platform IDs/URLs.
- **Actual Result**: Returns static content and fake `PUBLISHED_DIRECTLY` status.
- **Root Cause**: Hardcoded helper stubs in `server.js`.
- **Recommended Solution**: Wire Gemini AI Content Service and persistent Publishing Job Worker using real `youtubeService` and `facebookService`.
- **Verification Method**: Integration test verifying distinct source labeling and real queue/publish worker execution.
- **Current Status**: `FIXED` (Gemini `sourceType` tracking + persistent `PublishingHistory` worker implemented; verified in `tests/api.integration.test.js`)

### BUG-010
- **Priority**: P1
- **Category**: Security / Command & Filter Injection
- **Affected File**: `videoEditorService.js`
- **Affected Function**: `processVideo()` (lines 100–115)
- **Description**: `overlayText` is interpolated into FFmpeg `drawtext=text='...'` with only `:` and `'` escaped. Characters like `;`, `,`, `[`, `]`, `\`, or `%` can break or inject FFmpeg filter graph directives.
- **Steps to Reproduce**: Submit `overlayText: "Hello;scale=10:10"`.
- **Expected Result**: Arbitrary overlay text renders safely as literal text without altering the filter graph.
- **Actual Result**: FFmpeg filter graph breaks or interprets injected filter syntax.
- **Root Cause**: Unsanitized string interpolation into FFmpeg `-vf`/`-filter_complex`.
- **Recommended Solution**: Write sanitized overlay text to a temporary UTF-8 file and pass `drawtext=textfile=...` (with path escaped) and clean up temp file after FFmpeg finishes.
- **Verification Method**: Unit test on filter construction + FFmpeg execution test with special characters.
- **Current Status**: `FIXED` (`textfile=` filter implemented and verified in `tests/security.test.js`)

### BUG-011
- **Priority**: P1
- **Category**: Persistence / Background Worker Reliability
- **Affected File**: `server.js`
- **Affected Function**: `videoJobs` Map & `/api/video/edit` async IIFE (lines 422–553)
- **Description**: Video jobs exist only in an in-memory `Map` (max 50), cannot be cancelled, leak temp files, and lose all state on restart.
- **Steps to Reproduce**: Start a video job and restart `node server.js`; then query `/api/video/job/:jobId`.
- **Expected Result**: Jobs persist in MongoDB, support `queued/processing/completed/failed/cancelled/retrying`, allow cancellation, and recover/reconcile on restart.
- **Actual Result**: Returns `404 Job not found`.
- **Root Cause**: Ephemeral in-memory `Map` instead of DB-backed worker.
- **Recommended Solution**: Implement MongoDB `VideoJob` model + persistent worker with PID tracking, cancellation, and restart recovery.
- **Verification Method**: Restart recovery integration test and cancellation test.
- **Current Status**: `FIXED` (MongoDB `VideoJob` + `jobRunner.recoverInterruptedJobs()` + cancellation verified in `tests/api.integration.test.js`)

### BUG-012
- **Priority**: P1
- **Category**: Data Corruption / Python File I/O
- **Affected File**: `job_hunter.py`, `auto_apply_bot.py`, `whatsapp_manager.py`, `social_connectors/youtube_connector.py`, `social_connectors/meta_connector.py`
- **Affected Function**: `auto_apply()`, `_record_submission()`, `schedule_calendar_event()`, `queue_upload()`, `_save()`
- **Description**: Files opened in `"r+"` mode use `f.seek(0)` + `json.dump()` without calling `f.truncate()`, risking trailing garbage bytes that corrupt JSON if new content is ever shorter or malformed.
- **Steps to Reproduce**: Replace file contents with shorter JSON via `r+` without `truncate()`.
- **Expected Result**: Atomic write (`truncate()` or temp-file replace) preserves valid JSON.
- **Actual Result**: Trailing bytes can remain, breaking subsequent `json.load()`.
- **Root Cause**: Missing `f.truncate()` and atomic write helper.
- **Recommended Solution**: Create a shared atomic JSON write helper (`temp` + `os.replace` or `f.seek(0); f.truncate()`) with schema alignment.
- **Verification Method**: Static inspection and Python syntax/unit check.
- **Current Status**: `FIXED` (Shared `atomic_write_json`/`atomic_append_json` in `config.py`; host Python runtime missing so runtime execution is `BLOCKED`)

### BUG-013
- **Priority**: P1
- **Category**: Meta Graph API Integration
- **Affected File**: `facebookService.js`
- **Affected Function**: `uploadVideoToPage()`, `uploadReelToInstagram()`
- **Description**: `uploadVideoToPage()` reads entire video into RAM via `fs.readFileSync`; `uploadReelToInstagram()` immediately calls `media_publish` after container creation without polling container processing status (`FINISHED`).
- **Steps to Reproduce**: Publish a Reel via `/api/instagram/upload` or upload a large video to Facebook.
- **Expected Result**: Stream file upload without full-RAM buffering, and poll `/{containerId}?fields=status_code` until `FINISHED` (or `ERROR`) before `media_publish`.
- **Actual Result**: High memory spike on large videos; Meta API rejects `media_publish` with "Media ID is not available" while container is still processing.
- **Root Cause**: Missing stream upload and container polling loop.
- **Recommended Solution**: Stream upload / chunked upload and implement bounded status polling in `uploadReelToInstagram()`.
- **Verification Method**: Mocked Graph API integration test verifying status polling sequence and error handling.
- **Current Status**: `FIXED` (`fs.openAsBlob` streaming + `waitForInstagramContainer()` polling implemented and tested)

---

## P2 — MEDIUM BUGS

### BUG-014
- **Priority**: P2
- **Category**: Frontend / UI & State Management
- **Affected File**: `public/index.html`
- **Affected Function**: Dashboard navigation, `runAutoVideoEdit()`, `findCreativeCommonsVideos()`, `searchFreeStockVideos()`
- **Description**: Single scrolling page lacks the 17-section navigation; `AbortController` timeout (`180000ms`) aborts the initial `POST /api/video/edit` (which returns immediately) instead of bounding the polling loop; `fetch()` calls omit `res.ok` checks; `window.prompt()` blocks the UI thread.
- **Steps to Reproduce**: Inspect `public/index.html` lines 1079–1095 and click CC/Stock buttons.
- **Expected Result**: Multi-view responsive navigation, bounded polling timeout, inline search modals/inputs, proper HTTP error handling.
- **Actual Result**: Single long scroll, `window.prompt()` popups, polling loop runs indefinitely if server stalls.
- **Root Cause**: Prototype single-file UI construction.
- **Recommended Solution**: Redesign `public/index.html` into modular 17-view responsive dashboard with proper validation, loading/empty/error states, and bounded polling.
- **Verification Method**: Browser E2E navigation and responsive tests (`1440x900` & `375x812`).
- **Current Status**: `FIXED` (Verified all 17 views load with zero JS errors and zero overflow at desktop & mobile)

### BUG-015
- **Priority**: P2
- **Category**: Configuration & Env Parsing
- **Affected File**: `.env.example`, `.env`, `config.py`
- **Affected Function**: `AUTO_POST_MODE` parsing & unused Python config keys
- **Description**: `.env.example` line 22 puts an inline comment (`AUTO_POST_MODE=false # Set to true...`), causing `.env` to store a 65-char string so `AUTO_POST_MODE` never cleanly parses; `config.py` defines unused settings (`NICHE_TOPICS`, `OUTPUT_DIR`, `formats`) and triggers `mkdir` on import.
- **Steps to Reproduce**: Load `.env` and inspect `process.env.AUTO_POST_MODE.length` (`65`).
- **Expected Result**: Clean boolean env parsing and centralized schema validation.
- **Actual Result**: Inline comment becomes part of the variable value in `dotenv`.
- **Root Cause**: `.env` syntax mistake (`#` without leading newline is not always stripped by older dotenv parsers).
- **Recommended Solution**: Fix `.env.example`, centralize validated config in `src/config/env.js` and `config.py`, and remove import-time side effects.
- **Verification Method**: Config validation unit test.
- **Current Status**: `FIXED` (`cleanEnvValue()` + `validateEnv()` in `src/config/env.js` and `_clean_env()` in `config.py`)

### BUG-016
- **Priority**: P2
- **Category**: Reliability / Daemon Error Recovery
- **Affected File**: `agent_core.py`
- **Affected Function**: `start_24_7_daemon()`
- **Description**: `while True:` loop has no `try/except`, so a single transient network/API error terminates the 24/7 daemon; `logging.basicConfig()` is overridden by earlier module imports.
- **Steps to Reproduce**: Raise a transient exception inside `run_full_autonomous_cycle()`.
- **Expected Result**: Catch, log, notify, and retry with backoff until stopped.
- **Actual Result**: Unhandled exception crashes daemon.
- **Root Cause**: Missing loop-level exception handling and import-time `basicConfig` calls.
- **Recommended Solution**: Wrap cycle execution in error handling with backoff and move `logging.basicConfig` to entrypoints only.
- **Verification Method**: Static review and unit test.
- **Current Status**: `FIXED` (`agent_core.py` loop wrapped in `try/except`, `logging.basicConfig` moved to `main.py`)

### BUG-017
- **Priority**: P2
- **Category**: Performance / Disk & LCP
- **Affected File**: `public/index.html`, `server.js`, `videoEditorService.js`
- **Affected Function**: Head resource loading & `uploads/` temp files
- **Description**: Blocking CDN script (`unpkg.com/lucide`), Google Fonts blocking stylesheet, and `uploads/` retaining partial `.ytdl`/`.part` and intermediate downloaded files indefinitely.
- **Steps to Reproduce**: Inspect `uploads/` directory (`*.part`, `*.ytdl`) and `<head>` of `public/index.html`.
- **Expected Result**: Non-blocking icons/fonts, lazy offscreen thumbnails, automated cleanup of intermediate/failed download artifacts.
- **Actual Result**: Orphaned `.part`/`.ytdl` files remain in `uploads/` and CDN script blocks page render.
- **Root Cause**: No temp-file cleanup policy and unoptimized HTML `<head>`.
- **Recommended Solution**: Clean temp/failed files after job completion/failure and optimize LCP assets.
- **Verification Method**: Chrome DevTools LCP trace & disk cleanup unit test.
- **Current Status**: `FIXED` (Blocking Lucide CDN script removed, `loading="lazy"` added, `cleanupTempFiles()` implemented)

---

## P3 — LOW BUGS

### BUG-018
- **Priority**: P3
- **Category**: UI / CSS & Accessibility
- **Affected File**: `public/index.html`
- **Affected Function**: YouTube header icon, `#editOutputBox`, numeric inputs, mobile button wrapping, viewport meta
- **Description**:
  1. `<i data-lucide="youtube">` renders empty (`0x0`) in `lucide@1.88.0`.
  2. `var(--accent-orange)` is undefined.
  3. `.preview-box` `white-space: pre-wrap` introduces tall vertical gaps inside `#editOutputBox` HTML results.
  4. `#editStartTime` and `#editDuration` have no visible labels alongside `value="0"`.
  5. `user-scalable=no` blocks pinch-to-zoom; mobile `.form-row` buttons wrap awkwardly; `#clock` wraps on 375px.
- **Steps to Reproduce**: Open `http://localhost:3000` on desktop (`1440x900`) and mobile (`375x812`) and run Stock/CC search.
- **Expected Result**: Crisp icons, defined CSS variables, clean card layout, accessible labels, pinch-zoom enabled, clean mobile stacking.
- **Actual Result**: Visual/accessibility defects listed above.
- **Root Cause**: Quick prototype styling in `public/index.html`.
- **Recommended Solution**: Resolve all 5 UI/a11y issues during Task 23 dashboard upgrade.
- **Verification Method**: Browser visual + a11y audit at `1440x900` and `375x812`.
- **Current Status**: `FIXED` (Verified in Chrome DevTools at `1440x900` and `375x812` with mobile drawer working and `0` horizontal overflow)
