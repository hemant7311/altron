# ALTRON — Changelog

## [2.0.0] - 2026-12-07 (Enterprise Hardening & Full-Stack Upgrade)

### Added
- **Admin Authentication & CSRF (`src/middleware/auth.js`, `src/routes/authRoutes.js`)**: `bcryptjs` password hashing, HTTP-only session cookies stored in MongoDB (`connect-mongo`), login rate limiting, lockout after 5 failures, and CSRF token verification.
- **Security Hardening (`src/middleware/security.js`, `src/utils/urlValidator.js`, `src/utils/pathGuard.js`, `src/utils/crypto.js`)**: Helmet CSP headers, strict CORS allowlist, SSRF DNS/IP/redirect/streaming validator, path traversal containment guard, file magic-byte inspection, and AES-256-GCM token encryption.
- **MongoDB Persistence & Migration (`src/db/models.js`, `src/db/connection.js`, `src/db/migrateJson.js`)**: 13 Mongoose schemas (`AdminUser`, `ConnectedAccount`, `GeneratedContent`, `VideoJob`, `PublishingHistory`, `JobApplication`, `InterviewRecord`, `AutomationSetting`, `Notification`, `ActivityLog`, `ErrorLog`, `WhatsAppMessage`, `VoiceConversation`) plus idempotent legacy JSON migration.
- **Persistent Background Workers (`src/workers/jobRunner.js`)**: Restart-recoverable FFmpeg & publishing queues, job cancellation, retry limits, temp file cleanup, and central automation scheduler with emergency stop.
- **Gemini AI & Hands-Free Voice Brain (`src/services/aiAssistantService.js`, `src/services/contentService.js`, `public/js/voice.js`)**: Continuous `"Hello Altron"` wake-word mode + Gemini 2.5 Flash live function-calling tools for real-time YouTube, Meta, Video, Job, Calendar, WhatsApp, and Gmail queries.
- **Real Integrations (`src/services/jobService.js`, `src/services/whatsappService.js`, `src/services/calendarGmailService.js`, `facebookService.js`)**: Permitted job discovery (Remotive, Arbeitnow, optional Adzuna) with skill matching, Meta WhatsApp Cloud API webhook & human-approved replies, Google Calendar v3 event creation/cancellation, Gmail read-only inbox, and Instagram Reel container polling.
- **17-Section Responsive Dashboard (`public/index.html`, `public/css/app.css`, `public/js/app.js`, `public/js/api.js`)**: Collapsible sidebar, mobile drawer, XSS-safe DOM builder, and LCP optimization (removed blocking CDN Lucide script & `user-scalable=no`).
- **Automated Tests (`tests/security.test.js`, `tests/api.integration.test.js`)**: Unit, security, and Supertest integration test suites.
- **Documentation**: `PROJECT_AUDIT.md`, `ARCHITECTURE.md`, `BUG_REPORT.md`, `ERROR_REPORT.md`, `SECURITY_AUDIT.md`, `PERFORMANCE_REPORT.md`, `IMPLEMENTATION_PLAN.md`, `DEVELOPMENT_PROGRESS.md`, `API_DOCUMENTATION.md`, `DEPLOYMENT_GUIDE.md`, `TEST_REPORT.md`.

### Fixed
- **BUG-001 through BUG-018**: Auth gaps, Git PII tracking (`.gitignore` + `git rm --cached`), Path Traversal in `/api/youtube/upload`, SSRF/OOM in `/api/video/edit`, XSS in frontend `innerHTML`, FFmpeg `drawtext` injection (`textfile=`), hardcoded Voice/Chat replies, fake job/calendar/publishing confirmations, Python `r+` JSON truncation, Mongoose `new: true` deprecation, and UI/mobile layout defects.
