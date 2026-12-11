# ALTRON — Implementation Plan

See the phased architecture, P0–P3 bug remediation, and Task 01–27 execution roadmap:

1. **Phase 0 (Audit & Architecture Baseline)**: `PROJECT_AUDIT.md`, `ARCHITECTURE.md`, `BUG_REPORT.md`, `ERROR_REPORT.md`, `SECURITY_AUDIT.md`, `PERFORMANCE_REPORT.md`. (`COMPLETED`)
2. **Phase 1 (Security & Foundation — Tasks 04–07)**:
   - Untrack private PII/resume/runtime JSON files from Git via `.gitignore` (preserving local files on disk).
   - Centralized validated environment config (`src/config/env.js`) + fix `.env.example` & `config.py`.
   - Admin authentication (`bcryptjs`, `express-session` + `connect-mongo`, HTTP-only cookies, login rate limiting, protected APIs & `/uploads`, CSRF protection).
   - Security hardening: Path Traversal fix (`/api/youtube/upload`), SSRF & streaming byte-cap validator (`src/utils/urlValidator.js`), FFmpeg `drawtext` safe textfile escaping, Helmet headers, CORS restriction, file upload validation.
3. **Phase 2 (Database, Worker & Logging — Tasks 08–10)**:
   - MongoDB (`altron` database) via Mongoose with 12 collections (`AdminUser`, `Session`, `ConnectedAccount`, `GeneratedContent`, `VideoJob`, `PublishingHistory`, `JobApplication`, `InterviewRecord`, `AutomationSetting`, `Notification`, `ActivityLog`, `ErrorLog`).
   - Idempotent migration of existing JSON data (`auto_applied_jobs.json`, `generated_content.json`, `scheduled_interviews.json`, `post_distribution_queue.json`, `applicant_profile.json`) tagging legacy simulated records clearly.
   - Persistent background job runner (`src/workers/jobRunner.js`) supporting `queued`, `processing`, `completed`, `failed`, `cancelled`, `retrying`, active FFmpeg cancellation, restart recovery, and temp-file cleanup.
   - Structured centralized logger with request IDs, secret/PII redaction, and `/api/health`.
4. **Phase 3 (AI Content Engine & Voice Assistant — Tasks 11–12, 20)**:
   - Real `@google/genai` (`gemini-2.5-flash`) Content Engine distinguishing `ai_generated` vs `cached` vs `error` (never fake success), with draft → review/edit → approve → schedule/publish workflow.
   - Hands-free `"Hello Altron"` continuous wake-word detection + conversational Gemini AI Assistant with live function-calling tools for A–Z real-time queries (YouTube stats, Meta followers, edited videos/jobs, job matches/applications, interviews, Gmail/WhatsApp status) and explicit confirmation for mutations.
5. **Phase 4 (Social, Career, WhatsApp/Calendar, Video Studio & Python Fixes — Tasks 13–19, 21–22)**:
   - YouTube Data API v3 upload/analytics + history + duplicate guard; Meta Graph API v21 streaming upload + IG Reel container polling (`status_code=FINISHED`) + history.
   - Real permitted job discovery (Remotive, Arbeitnow, RemoteOK, RSS + optional Adzuna/SerpAPI) + skill/resume match scoring + tailored AI cover letters + explicit approval workflow (zero fake applications).
   - Google Calendar v3 + Gmail read-only OAuth integration + Meta WhatsApp Business Cloud API webhook/reply/consent module (explicitly `BLOCKED` if Cloud API credentials are unconfigured).
   - Hardened FFmpeg/yt-dlp Video Studio + Python module JSON-truncation & daemon recovery fixes.
6. **Phase 5 (17-Section Responsive Dashboard, LCP Optimization & Automation Center — Tasks 23–24)**:
   - Modular responsive UI with sidebar/mobile drawer covering all 17 views, safe DOM rendering (`textContent`), fixed CSS/a11y/LCP issues, and full Automation Center (schedules, intervals, pause/resume/stop, emergency stop).
7. **Phase 6 (Testing, Browser Verification & Production Docs — Tasks 25–27)**:
   - Static, unit, integration, security, E2E, and responsive tests (`node --test` + live browser verification + LCP trace).
   - Complete `TEST_REPORT.md`, `API_DOCUMENTATION.md`, `DEPLOYMENT_GUIDE.md`, and `CHANGELOG.md`.
