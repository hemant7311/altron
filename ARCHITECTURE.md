# ALTRON — System Architecture Map

## 1. Current Baseline Architecture (Pre-Hardening)
Currently, ALTRON is split into two disconnected runtimes:
- **Active Web Runtime (`server.js` + `public/index.html`)**: Express server on port `3000` reading/writing local JSON files (`applicant_profile.json`, `auto_applied_jobs.json`, `generated_content.json`, `scheduled_interviews.json`, `post_distribution_queue.json`) and local `uploads/`. Never invokes Python.
- **Standalone Python CLI (`main.py` -> `agent_core.py`)**: Uses `ContentBrain`, `AutoApplyBot`, `WhatsAppInterviewManager`, `YouTubeConnector`, `MetaConnector`, and `VoiceInterface`. (`python.exe` is not installed in the host PATH.)

---

## 2. Target Production Architecture (10 Layers)

```mermaid
flowchart LR
  UI["Web Dashboard (17 Views + Wake-Word Voice UI)"] -->|HTTPS + Session Cookie + CSRF| Sec["Auth, Rate Limit, Helmet, Validation"]
  Sec --> API["Express REST API (/api/*)"]
  API --> AI["Gemini AI Assistant & Content Brain (@google/genai)"]
  API --> Jobs["Career Discovery & Resume Match Service"]
  API --> Social["YouTube v3 / Meta Graph v21 Services"]
  API --> Comms["WhatsApp Cloud API + Google Calendar + Gmail"]
  API --> Worker["Persistent MongoDB Job Worker (FFmpeg / Publish / Automation)"]
  AI -->|Live Tool Calls| Social
  AI -->|Live Tool Calls| Comms
  AI -->|Live Tool Calls| DB["MongoDB (altron database)"]
  Worker --> DB
  API --> DB
  Worker --> Media["Protected Media Storage (uploads/)"]
```

### 1. Frontend Architecture
- Responsive dark-mode SPA shell (`public/index.html`, `public/css/app.css`, `public/js/*`) with collapsible desktop sidebar, mobile drawer, 17 navigation views, login gate, toast/modal confirmations, and safe DOM rendering (`textContent`).

### 2. Backend Architecture
- Modular Express application (`server.js` entry point delegating to `src/routes/*`, `src/middleware/*`, `src/services/*`, `src/workers/*`) with graceful shutdown, centralized error middleware, and health checks (`/api/health`).

### 3. Python Architecture
- Hardened Python modules (`config.py`, `content_brain.py`, `news_scraper.py`, `job_hunter.py`, `auto_apply_bot.py`, `whatsapp_manager.py`, `voice_interface.py`, `agent_core.py`, `social_connectors/`) with atomic JSON writes (`truncate()`), aligned schemas, real API integration hooks, and no fake submission/calendar confirmations.

### 4. API Architecture
- REST JSON API under `/api/*` grouped by domain: `/api/auth/*`, `/api/chat`, `/api/voice/*`, `/api/content/*`, `/api/video/*`, `/api/youtube/*`, `/api/facebook/*`, `/api/instagram/*`, `/api/social/*`, `/api/jobs/*`, `/api/whatsapp/*`, `/api/calendar/*`, `/api/automation/*`, `/api/logs/*`, `/api/notifications/*`, `/api/settings/*`.

### 5. Database Architecture
- Local MongoDB (`altron` database) via `mongodb`/`mongoose` with 12 collections: `admin_users`, `sessions`, `connected_accounts`, `generated_contents`, `video_jobs`, `publishing_history`, `job_applications`, `interview_records`, `automation_settings`, `notifications`, `activity_logs`, `error_logs`. Idempotent migration preserves existing JSON data.

### 6. AI Architecture
- **Node Gemini Brain (`@google/genai`, `gemini-2.5-flash`)**: Powers both **AI Content Studio** (real vs. cached vs. fallback distinction) and **Voice/Chat Assistant** via Gemini Function Calling connected to live YouTube, Meta, MongoDB, FFmpeg, Calendar, and Gmail tools.

### 7. External Service Integrations
- **Google OAuth2 & APIs**: YouTube Data API v3 (`youtubeService.js`), Google Calendar API v3, Gmail API (read-only status).
- **Meta Graph API v21.0**: Facebook Pages video/post upload, Instagram Professional Reels container polling & publish, WhatsApp Business Cloud API webhook & outgoing messages.
- **Media & AI**: Google Gemini API, ElevenLabs TTS API, Microsoft Edge-TTS (`node-edge-tts`), Pexels & Pixabay Stock APIs, Google News RSS, public job feeds (Remotive / Arbeitnow / RemoteOK / Adzuna).

### 8. Authentication Architecture
- Admin credentials hashed with `bcryptjs`; HTTP-only, SameSite=Lax (Secure in production) cookies stored in MongoDB (`connect-mongo`); login rate limiting; CSRF token header validation on mutating requests; protected `/uploads/*` media routes.

### 9. Background Job Architecture
- MongoDB-persisted job queue (`video_jobs`, `publishing_history`, `automation_runs`) processed by an in-process async worker with concurrency limits, active FFmpeg PID tracking for cancellation, exponential retry limits, startup recovery for interrupted `processing` jobs, and temporary file cleanup.

### 10. Deployment Architecture
- Persistent Node.js host (Docker / VPS / Railway / Render) with FFmpeg, `yt-dlp`, persistent volume for `uploads/`, and MongoDB Atlas or managed MongoDB. (`vercel.json` is documented as incompatible with long-running FFmpeg/workers.)
