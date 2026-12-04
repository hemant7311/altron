# ⚡ ALTRON - Autonomous AI Agent (JARVIS / Ultron Persona)

An intelligent, 24/7 autonomous agent built in Python that acts as your personal executive operator:
1. **Social Media Producer**: Plans, writes, and publishes content for **YouTube (Shorts & Long-form)**, **Instagram Reels**, and **Facebook**. Focused on **Digital Marketing** and **Daily AI Updates**.
2. **Career & Job Hunter**: Automates job discovery and 1-Click / Easy Apply on **LinkedIn**, **Indeed**, **WorkIndia**, and **Apna**.
3. **WhatsApp & Interview Manager**: Monitors incoming recruiter messages, drafts smart responses, and books interview slots into **Google Calendar**.
4. **JARVIS Voice Interface**: Gives audible status briefings and voice updates.

---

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
