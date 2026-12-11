# ALTRON — Security Audit Report (Tasks 04–06 Baseline)

## 1. Critical Security Findings

| ID | Severity | Vulnerability | Location | Impact |
| :--- | :--- | :--- | :--- | :--- |
| `SEC-001` | **P0** | Unauthenticated Admin Dashboard, APIs & `/uploads` | `server.js` (all routes) | Anyone reaching the server can view PII, upload/delete/edit media, trigger YouTube/FB posts, and view private tokens/statuses. |
| `SEC-002` | **P0** | PII & Resume Committed in Git | `ee519a7` (`Hemant_Rathore_Resume.jpg`, `applicant_profile.json`, `auto_applied_jobs.json`, `scheduled_interviews.json`) | Personal phone, email, full name, and resume image are exposed in Git history on `github.com/hemant7311/altron`. |
| `SEC-003` | **P0** | Arbitrary File Path Traversal | `server.js:316` (`POST /api/youtube/upload`) | Attacker-controlled `uploadedPath` is concatenated with `__dirname` without containment validation. |
| `SEC-004` | **P0** | Server-Side Request Forgery (SSRF) & Unbounded Memory Download | `server.js:442-493` (`POST /api/video/edit`) | `videoUrl` accepts internal/loopback/metadata IPs (`127.0.0.1`, `169.254.169.254`, private CIDRs) and loads unbounded `arrayBuffer()` into memory. |
| `SEC-005` | **P0** | Stored / Reflected XSS | `public/index.html` (`log`, `fetchYouTubeChannel`, `runAutoVideoEdit`, `findCreativeCommonsVideos`, `searchFreeStockVideos`) | Unescaped HTML/attributes interpolated via `innerHTML`. |
| `SEC-006` | **P1** | FFmpeg Filter-Graph Injection | `videoEditorService.js:101-114` | Unsafely interpolated `overlayText` inside `drawtext=text='...'`. |
| `SEC-007` | **P1** | Missing Upload File Validation & MIME Spoofing | `server.js:16-24` (`multer`) | No extension/MIME/magic-byte allowlist on uploaded files; `/uploads` serves arbitrary uploaded content statically. |
| `SEC-008` | **P1** | Missing Security Headers, Rate Limiting, CORS Policy & CSRF | `server.js` | No `helmet`, no `express-rate-limit`, no CSRF protection, no CORS restriction. |
| `SEC-009` | **P1** | Hardcoded PII in Client HTML & Fallbacks | `public/index.html:387-395`, `server.js:51,250,644` | Owner email, phone, and name hardcoded in frontend/backend fallback paths. |
| `SEC-010` | **P2** | Unencrypted OAuth Tokens on Disk | `youtube_tokens.json`, `facebookService.js` (`meta_tokens.json`) | Tokens stored in plaintext JSON on disk (must be encrypted at rest in DB / protected server-side). |

---

## 2. Credentials Requiring Rotation (Documented — Never Echoed)
Because sensitive credentials exist on disk and the repository is linked to `https://github.com/hemant7311/altron`, the owner should rotate the following keys/tokens before production launch if any `.env` or secret file was ever shared or exposed:
1. `GEMINI_API_KEY`
2. `META_ACCESS_TOKEN`
3. `ELEVENLABS_API_KEY`
4. Google OAuth Client Secret (`client_secret.json`) & refresh token (`youtube_tokens.json`)

## 3. Safe Git History Cleanup Procedure (For User Execution / Explicit Approval)
Since `Hemant_Rathore_Resume.jpg`, `applicant_profile.json`, `auto_applied_jobs.json`, and `scheduled_interviews.json` are already in commit `ee519a7`:
1. Ensure `.gitignore` ignores them and untrack them on the working branch (`git rm --cached ...`).
2. To purge them from existing Git history safely, create a backup clone first, then run:
   ```bash
   git filter-repo --invert-paths \
     --path Hemant_Rathore_Resume.jpg \
     --path applicant_profile.json \
     --path auto_applied_jobs.json \
     --path scheduled_interviews.json
   ```
3. Force-push rewritten history only after team/owner review (`git push --force-with-lease origin main`). *(Never automated without explicit approval.)*
