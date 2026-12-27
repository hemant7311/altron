# ALTRON

## Web dashboard

The repository root is the Vercel project. `vercel.json` serves `public/index.html` directly at `/` and `/index.html`. Express handles `/healthz` and `/api/*` through `server.js`. A cold start does not create directories, seed JSON files or initialize media providers.

- **Public site** offers job search links, Hindi reel templates, interview reply drafts and browser voice commands. These tools do not send messages, apply to jobs or publish media. The old simulated success messages have been removed.
- **Local workstation** adds media editing, local review queue and account connectors. Run `npm ci`, `npm test` and `npm start` with Node 22 or 24. Open http://127.0.0.1:3000. Keep this development server on loopback. Editing requires the optional FFmpeg binary or an installed FFmpeg available on PATH or via `FFMPEG_BIN`. Uploads are created on demand.
- **Private V27 dashboard and worker** use the [separate deployment instructions](web/README.md) with persistent storage. To link an existing authenticated deployment, set `ALTRON_CONTROL_URL` to its public HTTPS address and redeploy the root project. The button is optional. Never include a token in the URL. Deploying the root alone does not start the private service or a background worker.

For a production check, confirm that Vercel tracks the intended repository and branch, then check for an HTML response on `/`, `{"ok":true}` on `/healthz` and `"mode":"public"` on `/api/status`. The private profile route should return HTTP 403 on this deployment.

## Python automation project

The following sections describe the original Python tools, which run separately from the public web page.

## 📁 Project Structure

```
Altron/
├── config.py                 # Central configurations & API settings
├── content_brain.py          # Gemini AI brain for scripts, hooks & captions
├── auto_apply_bot.py         # Autonomous applicant for LinkedIn, Indeed, WorkIndia, Apna
├── whatsapp_manager.py       # WhatsApp message processor & Google Calendar sync
├── voice_interface.py        # Voice assistant & speech engine
├── agent_core.py             # 24/7 master autonomous scheduler
├── main.py                   # Interactive dashboard launcher
├── requirements.txt          # Python dependencies
├── .env.example              # API keys and environment template
└── social_connectors/
    ├── youtube_connector.py  # YouTube Shorts & Long videos queue & API
    └── meta_connector.py     # Instagram Reels & Facebook post automation
```

---

## 🚀 Quick Setup & Run

### 1. Install Requirements
```bash
pip install -r requirements.txt
```

### 2. Configure API Keys
Copy `.env.example` to `.env`:
```bash
copy .env.example .env
```
Add your free [Google Gemini API Key](https://aistudio.google.com/) and social/portal credentials.

### 3. Launch Altron
```bash
python main.py
```
From the interactive menu, you can:
- **Option 1**: Run full cycle (Content + Job Hunter + Calendar)
- **Option 2**: Generate daily viral AI & Marketing scripts
- **Option 3**: Auto-apply to LinkedIn, Indeed, WorkIndia, Apna
- **Option 4**: Test WhatsApp auto-replies & Calendar booking
- **Option 5**: Start 24/7 background autonomous loop
