# ALTRON — API Documentation

All private `/api/*` endpoints require an authenticated admin session cookie (`altron.sid`) and valid `X-CSRF-Token` header on mutating (`POST`/`PATCH`/`PUT`/`DELETE`) requests.

---

## 1. Public Endpoints

| Method | Path | Description |
| :--- | :--- | :--- |
| `GET` | `/api/health` | Liveness & MongoDB connection status (no PII/secrets). |
| `GET` | `/api/auth/me` | Returns current session state `{ authenticated, csrfToken, user }`. |
| `POST` | `/api/auth/login` | Rate-limited admin login (`{ username, password }`). Sets HTTP-only `altron.sid`. |
| `POST` | `/api/auth/logout` | Destroys active session and clears cookie. |
| `GET` | `/api/youtube/callback` | Google OAuth2 callback saving encrypted tokens to MongoDB. |
| `GET` | `/api/whatsapp/webhook` | Meta WhatsApp Cloud API verification challenge (`hub.mode`, `hub.verify_token`, `hub.challenge`). |
| `POST` | `/api/whatsapp/webhook` | Meta WhatsApp webhook receiver verified via `X-Hub-Signature-256`. |

---

## 2. AI Voice, Chat & Content Studio

| Method | Path | Description |
| :--- | :--- | :--- |
| `POST` | `/api/chat` | Conversational Gemini 2.5 Flash agent with live function-calling tools (`get_youtube_live_metrics`, `get_meta_live_metrics`, `get_video_studio_status`, `get_jobs_and_interviews`, `get_communications_status`, `generate_content_draft`, `discover_real_jobs`). |
| `GET` | `/api/chat/history` | Fetches recent multi-turn voice/chat messages from MongoDB. |
| `DELETE` | `/api/chat/history` | Clears current session conversation history. |
| `POST` | `/api/voice/edge-tts` | Generates Hindi/English Edge-TTS MP3 (`{ text, voice }`). |
| `POST` | `/api/voice/speak` | Synthesizes speech via ElevenLabs with Edge-TTS fallback (`audio/mpeg`). |
| `GET` | `/api/content` | Lists stored `GeneratedContent` drafts/approved items. |
| `POST` | `/api/content/generate` | Generates structured Gemini AI content (`platform`, `language`, `category`, `audience`, `tone`, `topic`). |
| `PATCH` | `/api/content/:id` | Updates draft payload/topic. |
| `POST` | `/api/content/:id/approve` | Marks draft `approved`. |
| `POST` | `/api/content/:id/reject` | Marks draft `rejected`. |

---

## 3. Video AI Studio & Media Workers

| Method | Path | Description |
| :--- | :--- | :--- |
| `GET` | `/api/video/jobs` | Lists persistent MongoDB `VideoJob` records. |
| `GET` | `/api/video/job/:jobId` | Returns real-time job status, progress percentage, logs, and output URL. |
| `POST` | `/api/video/edit` | Validates uploaded video/audio or SSRF-safe public URL, queues persistent FFmpeg job (`202 Accepted`). |
| `POST` | `/api/video/job/:jobId/cancel` | Cancels queued/processing job and terminates active FFmpeg child process. |
| `POST` | `/api/video/job/:jobId/retry` | Re-queues failed or cancelled job. |
| `POST` | `/api/video/cleanup` | Cleans orphaned `.part`/`.ytdl` and expired temporary files. |
| `GET` | `/api/stock/videos` | Searches Pexels/Pixabay (or returns labeled demo clip if API keys are missing). |

---

## 4. Social Media (YouTube, Facebook, Instagram, Manager)

| Method | Path | Description |
| :--- | :--- | :--- |
| `GET` | `/api/social/overview` | Connected accounts, status counts, and `PublishingHistory`. |
| `GET` | `/api/media/queue` | Lists publishing queue/history. |
| `POST` | `/api/media/upload` | Saves media for review (`pending_review`) or worker dispatch (`queued`). |
| `POST` | `/api/publishing/:id/approve` | Approves pending item and queues worker dispatch. |
| `POST` | `/api/publishing/:id/retry` | Retries failed publish item. |
| `POST` | `/api/publishing/:id/cancel` | Cancels queued publish item. |
| `GET` | `/api/youtube/auth` | Redirects to Google OAuth consent screen (YouTube + Calendar + Gmail scopes). |
| `GET` | `/api/youtube/channel` | Fetches live YouTube channel statistics & recent videos. |
| `POST` | `/api/youtube/upload` | Uploads validated video to YouTube Data API v3 (duplicate-guarded, path-traversal safe). |
| `GET` | `/api/youtube/comments/:videoId` | Lists latest comments on a video. |
| `POST` | `/api/youtube/reply` | Posts reply to a YouTube comment. |
| `GET` | `/api/youtube/research` | Searches YouTube videos (supports `cc=true` Creative Commons filter). |
| `POST` | `/api/facebook/connect-token` | Validates Meta token and stores Page/IG metadata encrypted in MongoDB. |
| `GET` | `/api/facebook/status` | Live Facebook Page status & follower count. |
| `POST` | `/api/facebook/post` | Publishes text post to connected Facebook Page. |
| `POST` | `/api/facebook/upload` | Streams video upload to connected Facebook Page. |
| `GET` | `/api/instagram/status` | Live Instagram Business/Creator account status. |
| `POST` | `/api/instagram/upload` | Creates IG Reel container, polls `status_code=FINISHED`, and publishes. |

---

## 5. Career, WhatsApp, Calendar, Gmail & System

| Method | Path | Description |
| :--- | :--- | :--- |
| `GET` | `/api/profile` | Returns applicant profile (auth-protected). |
| `GET` | `/api/jobs` | Lists job records (`?realOnly=true` filters out legacy simulated entries). |
| `POST` | `/api/jobs/discover` | Queries Remotive, Arbeitnow, and Adzuna APIs and computes profile skill matches. |
| `POST` | `/api/jobs/:id/cover-letter` | Generates tailored cover letter using verified profile facts only. |
| `POST` | `/api/jobs/:id/approve` | Marks job draft approved. |
| `POST` | `/api/jobs/:id/mark-submitted` | Marks submitted only with `{ confirmedByUser: true }`. |
| `GET` | `/api/whatsapp/messages` | Lists inbound/outbound WhatsApp records. |
| `POST` | `/api/whatsapp/message` | Creates AI reply draft (`pending_review`). |
| `POST` | `/api/whatsapp/messages/:id/approve-send` | Sends real Cloud API message after human approval (`503 BLOCKED` if unconfigured). |
| `GET` | `/api/calendar/events` | Lists real Google Calendar events + DB interview records. |
| `POST` | `/api/calendar/events` | Checks `freebusy` availability and creates confirmed Google Calendar event. |
| `DELETE` | `/api/calendar/events/:id` | Cancels Google Calendar event and updates DB record. |
| `GET` | `/api/gmail/recent` | Lists recent inbox headers (requires `gmail.readonly` OAuth scope). |
| `GET` | `/api/automation` | Lists all automation module schedules and run histories. |
| `PATCH` | `/api/automation/:moduleKey` | Updates `enabled`, `paused`, `intervalMinutes`, `timezone`, `requireApproval`. |
| `POST` | `/api/automation/:moduleKey/run` | Triggers manual module run. |
| `POST` | `/api/automation/emergency-stop` | Halts all automation modules immediately. |
| `GET` | `/api/analytics` | Real aggregated MongoDB + live YouTube KPIs. |
| `GET` | `/api/logs` | Redacted `ActivityLog` or `ErrorLog` entries. |
| `GET` | `/api/notifications` | Lists system notifications (`POST /api/notifications/read-all` marks read). |
| `GET` | `/api/status` | Full authenticated integration status & warnings. |
| `POST` | `/api/auth/change-password` | Changes admin password (`currentPassword`, `newPassword`). |
