# ALTRON — Production Deployment & Rollback Guide (Task 27)

> [!IMPORTANT]
> **Hosting Compatibility Note**: `vercel.json` serverless functions do not support persistent FFmpeg binaries, large `uploads/` disk storage, or 24/7 background workers. Deploy ALTRON on a persistent Node.js host (Docker, Ubuntu VPS with PM2/systemd, Railway, or Render with persistent disk).

---

## 1. Pre-Deployment Checklist

1. **Rotate Exposed Credentials** (if prior Git commits were ever public):
   - `GEMINI_API_KEY`, `META_ACCESS_TOKEN`, `ELEVENLABS_API_KEY`, Google OAuth `client_secret.json` + refresh token.
2. **Clean Git History of Prior PII** (see `SECURITY_AUDIT.md` for `git filter-repo` steps).
3. **Production Environment Variables** (`.env` on server):
   ```env
   NODE_ENV=production
   PORT=3000
   CORS_ORIGIN=https://your-altron-domain.com
   MONGODB_URI=mongodb+srv://<user>:<pass>@cluster.mongodb.net/altron
   SESSION_SECRET=<64-char-random-hex>
   TOKEN_ENCRYPTION_KEY=<64-char-random-hex>
   ADMIN_USERNAME=admin
   ADMIN_PASSWORD=<strong-unique-password>
   GEMINI_API_KEY=...
   GOOGLE_REDIRECT_URI=https://your-altron-domain.com/api/youtube/callback
   ```
4. **Reverse Proxy & HTTPS**:
   - Terminate TLS via Nginx / Caddy / Cloud load balancer (`X-Forwarded-Proto: https`).
   - `server.js` sets `app.set('trust proxy', 1)` and enforces `cookie.secure = true` when `NODE_ENV=production`.
5. **OAuth & Webhook URLs**:
   - Add `https://your-altron-domain.com/api/youtube/callback` to Google Cloud Console Authorized Redirect URIs.
   - Configure Meta WhatsApp Webhook URL: `https://your-altron-domain.com/api/whatsapp/webhook` with `WHATSAPP_VERIFY_TOKEN` and `WHATSAPP_APP_SECRET`.

---

## 2. Deployment Steps (Persistent Node Host / VPS)

```bash
# 1. Clone and install production dependencies
git clone https://github.com/hemant7311/altron.git
cd altron
npm ci --omit=dev

# 2. Verify yt-dlp and ffmpeg availability
node -e "console.log(require('ffmpeg-static'))"
yt-dlp --version

# 3. Run automated verification before starting
npm test

# 4. Start with PM2 (or systemd)
pm2 start server.js --name altron-core
pm2 save
```

### Health & Monitoring
- **Health endpoint**: `GET /api/health` (returns HTTP `200` when MongoDB is connected, `503` when degraded).
- **Database backups**: Schedule daily `mongodump --uri="$MONGODB_URI" --archive=backups/altron_$(date +%F).gz --gzip` (excluded from Git via `.gitignore`).

---

## 3. Rollback Procedure

1. **Application Rollback**:
   ```bash
   pm2 stop altron-core
   git checkout <previous-verified-commit-or-tag>
   npm ci --omit=dev
   pm2 restart altron-core
   ```
2. **Database Rollback** (if schema/data rollback is required):
   ```bash
   mongorestore --uri="$MONGODB_URI" --archive=backups/altron_<date>.gz --gzip --drop
   ```
3. **Verify Health**:
   - Confirm `GET /api/health` returns `{"status":"ok","database":"connected"}`.
   - Log into the dashboard and verify `Activity Logs` and `Background Video/Publishing` queues.
