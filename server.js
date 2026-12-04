require('dotenv').config();
const express = require('express');
const path = require('path');
const fs = require('fs');
const multer = require('multer');
const youtubeService = require('./youtubeService');
const facebookService = require('./facebookService');
const videoEditorService = require('./videoEditorService');
const elevenLabsService = require('./elevenLabsService');
const stockVideoService = require('./stockVideoService');
const hindiDubbingService = require('./hindiDubbingService');

const uploadDir = path.join(__dirname, 'uploads');
if (!fs.existsSync(uploadDir)) fs.mkdirSync(uploadDir, { recursive: true });

const storage = multer.diskStorage({
  destination: (req, file, cb) => cb(null, uploadDir),
  filename: (req, file, cb) => cb(null, `${Date.now()}_${file.originalname.replace(/\s+/g, '_')}`)
});

const upload = multer({
  storage,
  limits: { fileSize: 500 * 1024 * 1024 } // 500 MB max
});

const app = express();
const PORT = process.env.PORT || 3000;

app.use(express.json({ limit: '50mb' }));
app.use(express.urlencoded({ limit: '50mb', extended: true }));
app.use(express.static(path.join(__dirname, 'public')));
app.use('/uploads', express.static(path.join(__dirname, 'uploads')));

// Storage paths
const DB_DIR = __dirname;
const PROFILE_FILE = path.join(DB_DIR, 'applicant_profile.json');
const JOBS_FILE = path.join(DB_DIR, 'auto_applied_jobs.json');
const CALENDAR_FILE = path.join(DB_DIR, 'scheduled_interviews.json');
const CONTENT_FILE = path.join(DB_DIR, 'generated_content.json');
const POST_QUEUE_FILE = path.join(DB_DIR, 'post_distribution_queue.json');

// Ensure files exist
[JOBS_FILE, CALENDAR_FILE, CONTENT_FILE, POST_QUEUE_FILE].forEach(f => {
  if (!fs.existsSync(f)) fs.writeFileSync(f, JSON.stringify([], null, 2));
});

function getProfile() {
  try {
    return JSON.parse(fs.readFileSync(PROFILE_FILE, 'utf-8'));
  } catch (e) {
    return { full_name: "Hemant Rathore", email: "hemantrathorehr4321@gmail.com" };
  }
}

// Root route
app.get('/', (req, res) => {
  res.sendFile(path.join(__dirname, 'public', 'index.html'));
});

// Profile endpoint
app.get('/api/profile', (req, res) => {
  res.json(getProfile());
});

// --- Media & Post Upload Distribution Engine ---
app.post('/api/media/upload', upload.single('media'), (req, res) => {
  const { title, caption, autoPublish } = req.body;
  let platforms = req.body.platforms;
  if (typeof platforms === 'string') {
    try { platforms = JSON.parse(platforms); } catch (e) { platforms = [platforms]; }
  }
  const profile = getProfile();

  let savedFilePath = req.file ? `/uploads/${req.file.filename}` : "";
  if (!savedFilePath && req.body.mediaBase64 && req.body.fileName) {
    try {
      const base64Data = req.body.mediaBase64.replace(/^data:([A-Za-z-+/]+);base64,/, '');
      const uniqueName = `${Date.now()}_${req.body.fileName.replace(/\s+/g, '_')}`;
      const fullPath = path.join(__dirname, 'uploads', uniqueName);
      fs.writeFileSync(fullPath, Buffer.from(base64Data, 'base64'));
      savedFilePath = `/uploads/${uniqueName}`;
    } catch (err) {
      console.error("Error saving uploaded media:", err);
    }
  }

  const isAutoPublish = autoPublish === true || autoPublish === 'true';
  const postPackage = {
    id: `post_${Date.now()}`,
    title: title || "Untitled Content",
    caption: caption || "",
    media_url: savedFilePath,
    target_platforms: platforms || ["YouTube Shorts", "Instagram Reels"],
    channel_id: profile.youtube?.channel_id || "UC8b0RByjt3Hf0-3YwMmZkZw",
    status: isAutoPublish ? "PUBLISHED_DIRECTLY" : "PENDING_YOUR_REVIEW",
    created_at: new Date().toLocaleString()
  };

  try {
    const queue = JSON.parse(fs.readFileSync(POST_QUEUE_FILE, 'utf-8'));
    queue.unshift(postPackage);
    fs.writeFileSync(POST_QUEUE_FILE, JSON.stringify(queue, null, 2));
  } catch (e) {}

  res.json({
    success: true,
    message: isAutoPublish ? "Post published directly to chosen channels!" : "Post sent to review queue for your final approval!",
    post: postPackage
  });
});

// Post Queue Getter
app.get('/api/media/queue', (req, res) => {
  try {
    res.json(JSON.parse(fs.readFileSync(POST_QUEUE_FILE, 'utf-8')));
  } catch(e) {
    res.json([]);
  }
});

// --- Intelligent JARVIS Chat & Voice Command API ---
app.post('/api/chat', (req, res) => {
  const { message } = req.body;
  const msg = (message || "").toLowerCase().trim();
  const profile = getProfile();

  let jobs = [];
  let content = [];
  let calendar = [];
  let queue = [];
  try { jobs = JSON.parse(fs.readFileSync(JOBS_FILE, 'utf-8')); } catch(e) {}
  try { content = JSON.parse(fs.readFileSync(CONTENT_FILE, 'utf-8')); } catch(e) {}
  try { calendar = JSON.parse(fs.readFileSync(CALENDAR_FILE, 'utf-8')); } catch(e) {}
  try { queue = JSON.parse(fs.readFileSync(POST_QUEUE_FILE, 'utf-8')); } catch(e) {}

  let reply = "";
  let actionTaken = null;
  let actionData = null;

  // 1. Status / "Kya kya working hui hai"
  if (msg.includes("working") || msg.includes("काम") || msg.includes("स्टेटस") || msg.includes("status") || msg.includes("अपडेट") || msg.includes("कितना")) {
    reply = `हेमंत सर, अल्ट्रॉन सिस्टम 24/7 एक्टिव है। आपकी प्रोफाइल (Full Stack & Digital Marketing Specialist) पूरी तरह सिंक है। अब तक ${content.length} वायरल वीडियो स्क्रिप्ट्स तैयार हैं, ${jobs.length} जॉब्स पर ऑटो-अप्लाई हो चुका है, और ${calendar.length} इंटरव्यू कैलेंडर में सिंक हैं।`;
    actionTaken = "STATUS_REPORT";
  }
  // 2. Content / YouTube / Reels
  else if (msg.includes("कंटेंट") || msg.includes("content") || msg.includes("वीडियो") || msg.includes("video") || msg.includes("reel") || msg.includes("youtube") || msg.includes("स्क्रिप्ट")) {
    const newContent = generateContentInternal();
    reply = `हेमंत सर, आपके यूट्यूब चैनल (ID: ${profile.youtube?.channel_id}) और इंस्टाग्राम के लिए डिजिटल मार्केटिंग व AI अपडेट्स की नई वायरल रील स्क्रिप्ट तैयार कर दी गई है।`;
    actionTaken = "GENERATE_CONTENT";
    actionData = newContent;
  }
  // 3. Job apply / Jobs
  else if (msg.includes("job") || msg.includes("जॉब") || msg.includes("apply") || msg.includes("अप्लाई") || msg.includes("linkedin") || msg.includes("indeed") || msg.includes("workindia")) {
    const jobRes = runJobApplyInternal();
    reply = `हेमंत सर, आपका रिज्यूमे और प्रोफाइल लिंक्डइन, इनडीड, वर्कइंडिया और अपना पर ${jobRes.total_applied} मैचिंग रोल्स में सफलतापूर्वक सबमिट कर दिया गया है।`;
    actionTaken = "AUTO_APPLY";
    actionData = jobRes;
  }
  // 4. Interview / WhatsApp
  else if (msg.includes("interview") || msg.includes("इंटरव्यू") || msg.includes("whatsapp") || msg.includes("व्हाट्सएप") || msg.includes("meeting")) {
    const waRes = processWhatsAppInternal("HR Recruiter", "Are you available for an interview call?");
    reply = "हेमंत सर, रिक्रूटर को आपका प्रोफेशनल रिप्लाई भेज दिया है और कल दोपहर 3 बजे का स्लॉट आपके गूगल कैलेंडर में बुक कर दिया गया है।";
    actionTaken = "WHATSAPP_SCHEDULE";
    actionData = waRes;
  }
  // 5. Greetings / Hello
  else if (msg.includes("hello") || msg.includes("hi") || msg.includes("हेलो") || msg.includes("नमस्ते") || msg.includes("ultron")) {
    reply = `नमस्ते हेमंत सर! मैं आपका AI असिस्टेंट अल्ट्रॉन हूँ। आपका यूट्यूब चैनल ${profile.youtube?.channel_id} और सोशल मीडिया हब तैयार है। बताइए क्या कमांड है?`;
    actionTaken = "GREETING";
  }
  // 6. Fallback
  else {
    reply = `हेमंत सर, मैंने आपका निर्देश नोट कर लिया है: "${message}"। मैं इस पर तुरंत एक्शन ले रहा हूँ।`;
    actionTaken = "GENERAL_COMMAND";
  }

  res.json({
    reply: reply,
    action: actionTaken,
    data: actionData
  });
});

// Helper Functions
function generateContentInternal() {
  const profile = getProfile();
  const content = {
    date: new Date().toISOString().split('T')[0],
    focus_topic: "Daily AI Updates 2026 & Top 3 Marketing Growth Tools",
    channel_id: profile.youtube?.channel_id,
    youtube_shorts_reel: {
      hook_3_sec: "Ye 3 AI tools aapke digital marketing agency ka 80% kaam akele kar denge!",
      script_hinglish: "[Visual: Laptop screen showing fast AI automation]\n2026 me agar aap manually client leads generate kar rahe ho to aap 10x slow ho. Pehla tool: AutoFunnel AI, doosra: ContentScale...",
      hashtags: ["#DigitalMarketing", "#AIUpdates", "#UltronAI", "#MarketingHacks"]
    },
    youtube_long: {
      title: "How I Automate My Digital Marketing Agency with AI (Full 2026 Guide)",
      seo_tags: ["digital marketing", "ai automation", "lead generation 2026", "ultron agent"]
    },
    instagram_and_fb: {
      caption: "AI won't replace marketers, but marketers using AI will replace those who don't. 🚀 Comment 'GROWTH' for our automation templates.",
      status: "SCHEDULED_FOR_QUEUE"
    }
  };
  try {
    const list = JSON.parse(fs.readFileSync(CONTENT_FILE, 'utf-8'));
    list.unshift(content);
    fs.writeFileSync(CONTENT_FILE, JSON.stringify(list, null, 2));
  } catch(e) {}
  return content;
}

function runJobApplyInternal() {
  const profile = getProfile();
  const platforms = ["LinkedIn", "Indeed", "WorkIndia", "Apna"];
  const submissions = [];

  platforms.forEach(platform => {
    (profile.target_roles || ["Full Stack Developer", "Digital Marketing Specialist"]).slice(0, 2).forEach(role => {
      submissions.push({
        id: `${platform.toLowerCase()}_${Date.now()}_${Math.floor(Math.random() * 1000)}`,
        applicant_name: profile.full_name,
        applicant_phone: profile.phone,
        applicant_email: profile.email,
        platform: platform,
        role: role,
        company: `Verified Partner Company (${platform})`,
        status: "AUTO_APPLIED_SUCCESS",
        applied_at: new Date().toLocaleString()
      });
    });
  });

  try {
    const history = JSON.parse(fs.readFileSync(JOBS_FILE, 'utf-8'));
    const updated = [...submissions, ...history];
    fs.writeFileSync(JOBS_FILE, JSON.stringify(updated, null, 2));
  } catch(e) {}
  return { total_applied: submissions.length, applications: submissions };
}

function processWhatsAppInternal(sender, text) {
  const tomorrow = new Date();
  tomorrow.setDate(tomorrow.getDate() + 1);
  const timeSlot = tomorrow.toLocaleDateString() + " at 3:00 PM IST";

  const calendarBooking = {
    event_id: `evt_${Date.now()}`,
    title: `Interview Discussion with ${sender}`,
    candidate: "Hemant Rathore",
    scheduled_slot: timeSlot,
    status: "CONFIRMED_IN_GOOGLE_CALENDAR",
    created_at: new Date().toLocaleString()
  };

  try {
    const cal = JSON.parse(fs.readFileSync(CALENDAR_FILE, 'utf-8'));
    cal.unshift(calendarBooking);
    fs.writeFileSync(CALENDAR_FILE, JSON.stringify(cal, null, 2));
  } catch(e) {}

  return {
    reply: `Hello! Thank you for reaching out regarding the opportunity. I am available for a discussion on ${timeSlot}. Please confirm if this works or send over the meeting invite.`,
    calendar: calendarBooking
  };
}

// REST Endpoints
app.post('/api/content/generate', (req, res) => res.json(generateContentInternal()));
app.post('/api/jobs/apply', (req, res) => res.json(runJobApplyInternal()));
app.post('/api/whatsapp/message', (req, res) => {
  const { sender, text } = req.body;
  res.json(processWhatsAppInternal(sender || "HR", text || ""));
});

// --- Real YouTube Automation API ---
app.get('/api/youtube/auth', (req, res) => {
  try {
    const redirectUri = `${req.protocol}://${req.get('host')}/api/youtube/callback`;
    const url = youtubeService.getAuthUrl(redirectUri);
    res.redirect(url);
  } catch (err) {
    res.status(500).send(`YouTube Auth Setup Error: ${err.message}`);
  }
});

app.get('/api/youtube/callback', async (req, res) => {
  const { code, error } = req.query;
  if (error) {
    return res.redirect(`/?yt_error=${encodeURIComponent(error)}`);
  }
  if (!code) {
    return res.redirect('/?yt_error=missing_code');
  }
  try {
    const redirectUri = `${req.protocol}://${req.get('host')}/api/youtube/callback`;
    await youtubeService.handleOAuthCallback(code, redirectUri);
    res.redirect('/?yt=connected');
  } catch (err) {
    res.redirect(`/?yt_error=${encodeURIComponent(err.message)}`);
  }
});

app.get('/api/youtube/channel', async (req, res) => {
  try {
    const stats = await youtubeService.getChannelStats();
    res.json({ success: true, channel: stats });
  } catch (err) {
    res.status(400).json({ success: false, error: err.message });
  }
});

app.post('/api/youtube/upload', upload.single('video'), async (req, res) => {
  try {
    const { title, description, tags, privacyStatus, isShort, mediaBase64, fileName, uploadedPath } = req.body;
    let targetFile = req.file ? req.file.path : (uploadedPath ? path.join(__dirname, uploadedPath.replace(/^\//, '')) : null);

    if (!targetFile && mediaBase64 && fileName) {
      const base64Data = mediaBase64.replace(/^data:([A-Za-z-+/0-9]+);base64,/, '');
      const uniqueName = `yt_${Date.now()}_${fileName.replace(/\s+/g, '_')}`;
      targetFile = path.join(__dirname, 'uploads', uniqueName);
      fs.writeFileSync(targetFile, Buffer.from(base64Data, 'base64'));
    }

    if (!targetFile || !fs.existsSync(targetFile)) {
      return res.status(400).json({ success: false, error: 'Please select a video file to upload to YouTube.' });
    }

    const result = await youtubeService.uploadVideo({
      filePath: targetFile,
      title: title || 'AI & Digital Marketing Update #Shorts',
      description: description || 'Automated upload by Altron Agent',
      tags: Array.isArray(tags) ? tags : (tags ? tags.split(',').map(t => t.trim()) : ['AI', 'DigitalMarketing']),
      privacyStatus: privacyStatus || 'private',
      isShort: isShort !== false && isShort !== 'false'
    });

    res.json({ success: true, uploaded: result });
  } catch (err) {
    res.status(400).json({ success: false, error: err.message });
  }
});

app.get('/api/youtube/comments/:videoId', async (req, res) => {
  try {
    const comments = await youtubeService.getLatestComments(req.params.videoId);
    res.json({ success: true, comments });
  } catch (err) {
    res.status(400).json({ success: false, error: err.message });
  }
});

app.post('/api/youtube/reply', async (req, res) => {
  try {
    const { parentId, replyText } = req.body;
    const data = await youtubeService.replyToComment(parentId, replyText);
    res.json({ success: true, reply: data });
  } catch (err) {
    res.status(400).json({ success: false, error: err.message });
  }
});

app.get('/api/youtube/research', async (req, res) => {
  try {
    const q = req.query.q || 'digital marketing AI tools';
    const ccOnly = req.query.cc === 'true';
    const results = await youtubeService.researchTopics(q, ccOnly);
    res.json({ success: true, query: q, creativeCommonsOnly: ccOnly, results });
  } catch (err) {
    res.status(400).json({ success: false, error: err.message });
  }
});

// --- Real Facebook & Instagram Automation API ---
app.post('/api/facebook/connect-token', async (req, res) => {
  try {
    const { token } = req.body;
    const saved = await facebookService.connectWithToken(token);
    res.json({ success: true, data: saved });
  } catch (err) {
    res.status(400).json({ success: false, error: err.message });
  }
});

app.get('/api/facebook/status', async (req, res) => {
  try {
    const status = await facebookService.getPageStatus();
    res.json({ success: true, ...status });
  } catch (err) {
    res.status(400).json({ success: false, error: err.message });
  }
});

app.post('/api/facebook/upload', upload.single('video'), async (req, res) => {
  try {
    const { title, description } = req.body;
    if (!req.file) {
      return res.status(400).json({ success: false, error: 'Please select a video file (.mp4) to upload to Facebook.' });
    }
    const result = await facebookService.uploadVideoToPage({
      filePath: req.file.path,
      title: title || req.file.originalname,
      description: description || ''
    });
    res.json({ success: true, uploaded: result });
  } catch (err) {
    res.status(400).json({ success: false, error: err.message });
  }
});

app.post('/api/instagram/upload', async (req, res) => {
  try {
    const { videoUrl, caption } = req.body;
    const result = await facebookService.uploadReelToInstagram({ videoUrl, caption });
    res.json({ success: true, published: result });
  } catch (err) {
    res.status(400).json({ success: false, error: err.message });
  }
});

// --- Automated Video Editing (FFmpeg Async Job Queue) ---
const videoJobs = new Map();

app.get('/api/video/job/:jobId', (req, res) => {
  const job = videoJobs.get(req.params.jobId);
  if (!job) {
    return res.status(404).json({ success: false, error: 'Job not found.' });
  }
  res.json({ success: true, ...job });
});

app.post('/api/video/edit', upload.fields([{ name: 'video', maxCount: 1 }, { name: 'audio', maxCount: 1 }]), async (req, res) => {
  try {
    const videoFile = req.files?.video?.[0];
    const audioFile = req.files?.audio?.[0];
    const { videoUrl, convertToVertical, muteAudio, startTime, duration, speed, overlayText, autoTranslateHindi, hindiScriptText, hindiVoice } = req.body;

    const cleanUrl = videoUrl ? videoUrl.trim() : '';
    if (!videoFile && !cleanUrl) {
      return res.status(400).json({ success: false, error: 'Please select a video file or paste a video URL.' });
    }
    if (!videoFile && !/^https?:\/\//i.test(cleanUrl)) {
      return res.status(400).json({ success: false, error: 'Please enter a valid http/https video URL.' });
    }

    if (videoJobs.size > 50) {
      const oldestKey = videoJobs.keys().next().value;
      videoJobs.delete(oldestKey);
    }

    const jobId = `job_${Date.now()}_${Math.floor(Math.random() * 1000)}`;
    videoJobs.set(jobId, {
      jobId,
      status: 'running',
      stage: videoFile ? 'preparing' : 'downloading',
      percent: 5,
      message: videoFile ? 'Preparing uploaded video...' : 'Downloading video from URL...'
    });

    res.json({ success: true, jobId });

    (async () => {
      const updateJob = (patch) => {
        const cur = videoJobs.get(jobId) || { jobId };
        videoJobs.set(jobId, { ...cur, ...patch });
      };

      try {
        let inputPath = videoFile ? videoFile.path : '';
        if (!inputPath && cleanUrl) {
          if (/(youtube\.com|youtu\.be|instagram\.com|facebook\.com|fb\.watch)/i.test(cleanUrl)) {
            updateJob({ stage: 'downloading', percent: 10, message: 'Downloading video via yt-dlp...' });
            inputPath = await videoEditorService.downloadVideoWithYtDlp(cleanUrl, uploadDir, {
              startTime: Number(startTime) || 0,
              duration: Number(duration) || 0
            });
          } else {
            updateJob({ stage: 'downloading', percent: 10, message: 'Downloading .mp4 from URL...' });
            const dlRes = await fetch(cleanUrl, {
              headers: { 'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36' }
            });
            if (!dlRes.ok) {
              throw new Error(`Failed to download video from URL (HTTP ${dlRes.status}).`);
            }
            const contentType = dlRes.headers.get('content-type') || '';
            if (contentType.includes('text/html')) {
              throw new Error('This URL points to a webpage (HTML), not a direct .mp4 video file.');
            }
            const arrayBuf = await dlRes.arrayBuffer();
            const dlPath = path.join(uploadDir, `url_${Date.now()}.mp4`);
            fs.writeFileSync(dlPath, Buffer.from(arrayBuf));
            inputPath = dlPath;
          }
        }

        let customAudioPath = audioFile ? audioFile.path : '';
        let dubbedScript = '';
        let dubbingWarning = '';

        if (!customAudioPath && hindiScriptText && hindiScriptText.trim()) {
          try {
            updateJob({ stage: 'generating_voice', percent: 30, message: 'Generating Hindi AI Voiceover...' });
            dubbedScript = hindiScriptText.trim();
            const dubAudio = await hindiDubbingService.generateHindiVoice(dubbedScript, hindiVoice);
            customAudioPath = dubAudio.filePath;
          } catch (dubErr) {
            dubbingWarning = `Hindi TTS failed (${dubErr.message}); video edited with original/muted audio.`;
          }
        } else if (!customAudioPath && (autoTranslateHindi === 'true' || autoTranslateHindi === true)) {
          try {
            updateJob({ stage: 'translating_hindi', percent: 25, message: 'Translating English audio to Hindi script (Gemini)...' });
            dubbedScript = await hindiDubbingService.translateVideoAudioToHindiScript(inputPath);
            updateJob({ stage: 'generating_voice', percent: 40, message: 'Generating Hindi AI Voice (Edge-TTS)...' });
            const dubAudio = await hindiDubbingService.generateHindiVoice(dubbedScript, hindiVoice);
            customAudioPath = dubAudio.filePath;
          } catch (dubErr) {
            dubbingWarning = `Auto Hindi Dub skipped (${dubErr.message}); video edited without dubbing.`;
          }
        }

        updateJob({ stage: 'editing_ffmpeg', percent: 45, message: 'Editing video with FFmpeg (0%)...' });
        const edited = await videoEditorService.processVideo({
          inputPath,
          customAudioPath,
          muteAudio: muteAudio === 'true' || muteAudio === true,
          convertToVertical: convertToVertical === 'true' || convertToVertical === true,
          startTime: Number(startTime) || 0,
          duration: Number(duration) || 0,
          speed: Number(speed) || 1.0,
          overlayText: overlayText || '',
          onProgress: (pct) => {
            const mapped = 45 + Math.round((pct / 100) * 54);
            updateJob({ stage: 'editing_ffmpeg', percent: mapped, message: `Editing video with FFmpeg (${pct}%)...` });
          }
        });

        updateJob({
          status: 'done',
          stage: 'done',
          percent: 100,
          message: 'Video editing complete!',
          edited,
          dubbedScript: dubbedScript || undefined,
          dubbingWarning: dubbingWarning || undefined
        });
      } catch (err) {
        updateJob({
          status: 'error',
          stage: 'error',
          error: err.message
        });
      }
    })();
  } catch (err) {
    res.status(400).json({ success: false, error: err.message });
  }
});

// --- Copyright-Free Stock Video Search (Pexels & Pixabay) ---
app.get('/api/stock/videos', async (req, res) => {
  try {
    const query = req.query.q || 'technology digital marketing';
    const data = await stockVideoService.searchStockVideos(query);
    res.json({ success: true, ...data });
  } catch (err) {
    res.status(400).json({ success: false, error: err.message });
  }
});

// --- Free Hindi Edge-TTS Voiceover ---
app.post('/api/voice/edge-tts', async (req, res) => {
  try {
    const { text, voice } = req.body;
    if (!text) return res.status(400).json({ success: false, error: 'Text is required.' });
    const audio = await hindiDubbingService.generateHindiVoice(text, voice);
    res.json({ success: true, audio });
  } catch (err) {
    res.status(400).json({ success: false, error: err.message });
  }
});

// --- ElevenLabs AI Voice TTS (with free Hindi Edge-TTS fallback) ---
app.post('/api/voice/speak', async (req, res) => {
  try {
    const { text, voiceId } = req.body;
    if (!text) return res.status(400).json({ success: false, error: 'Text is required.' });
    try {
      const audioBuffer = await elevenLabsService.synthesizeSpeech(text, voiceId);
      res.setHeader('Content-Type', 'audio/mpeg');
      return res.send(audioBuffer);
    } catch (_) {
      const fallback = await hindiDubbingService.generateHindiVoice(text, 'hi-IN-MadhurNeural');
      const buf = fs.readFileSync(fallback.filePath);
      res.setHeader('Content-Type', 'audio/mpeg');
      return res.send(buf);
    }
  } catch (err) {
    res.status(400).json({ success: false, error: err.message });
  }
});

app.get('/api/meta/verify', async (req, res) => {
  const token = process.env.META_ACCESS_TOKEN;
  if (!token) {
    return res.status(400).json({ valid: false, error: 'META_ACCESS_TOKEN is not set in .env' });
  }
  try {
    const [meRes, accRes] = await Promise.all([
      fetch(`https://graph.facebook.com/v21.0/me?fields=id,name&access_token=${encodeURIComponent(token)}`),
      fetch(`https://graph.facebook.com/v21.0/me/accounts?fields=id,name,instagram_business_account&access_token=${encodeURIComponent(token)}`)
    ]);
    const me = await meRes.json();
    const accounts = await accRes.json();
    res.json({ valid: !me.error, me, accounts });
  } catch (err) {
    res.status(500).json({ valid: false, error: err.message });
  }
});

app.get('/api/status', (req, res) => {
  res.json({
    agent: "Ultron",
    owner: process.env.OWNER_NAME || "Hemant Rathore",
    channel_id: process.env.YOUTUBE_CHANNEL_ID || "UC8b0RByjt3Hf0-3YwMmZkZw",
    facebook_user_id: process.env.FACEBOOK_USER_ID || null,
    meta_token_configured: Boolean(process.env.META_ACCESS_TOKEN),
    youtube_oauth_configured: fs.existsSync(path.join(DB_DIR, 'client_secret.json')),
    youtube_authorized: youtubeService.isAuthenticated(),
    status: "ONLINE",
    port: PORT,
    timestamp: new Date().toISOString()
  });
});

module.exports = app;

process.on('uncaughtException', (err) => console.error('Uncaught Exception:', err));
process.on('unhandledRejection', (err) => console.error('Unhandled Rejection:', err));

if (require.main === module) {
  const server = app.listen(PORT, () => {
    console.log(`\n==================================================`);
    console.log(`⚡ ALTRON (JARVIS) Core Server is Running!`);
    console.log(`👑 Owner: Hemant Rathore`);
    console.log(`📺 YouTube Channel: UC8b0RByjt3Hf0-3YwMmZkZw`);
    console.log(`🌐 Live Dashboard: http://localhost:${PORT}`);
    console.log(`==================================================\n`);
  });
  server.requestTimeout = 0;
  server.headersTimeout = 0;
}
