require('dotenv').config();
const express = require('express');
const path = require('node:path');
const fs = require('node:fs');
const { randomUUID } = require('node:crypto');
const multer = require('multer');
const { onVercel, uploadDir, ensureDirectory } = require('./runtimePaths');

// Optional integrations load only when a local operation requests them.
const youtubeService = () => require('./youtubeService');
const facebookService = () => require('./facebookService');
const videoEditorService = () => require('./videoEditorService');
const elevenLabsService = () => require('./elevenLabsService');
const stockVideoService = () => require('./stockVideoService');
const hindiDubbingService = () => require('./hindiDubbingService');

const app = express();
const PORT = process.env.PORT || 3000;
app.disable('x-powered-by');
app.get(['/', '/index.html'], (req, res) => {
  res.sendFile(path.join(__dirname, 'public', 'index.html'));
});

app.get('/healthz', (req, res) => res.json({ ok: true }));

function controlUrl() {
  try {
    const url = new URL(process.env.ALTRON_CONTROL_URL);
    if (url.protocol === 'https:' && !url.username && !url.password && !url.search && !url.hash) {
      return url.href;
    }
  } catch { /* Optional private dashboard has not been configured. */ }
  return null;
}

function isLocal(req) {
  return !onVercel && process.env.NODE_ENV !== 'production'
    && ['127.0.0.1', '::1', '::ffff:127.0.0.1'].includes(req.socket.remoteAddress)
    && ['localhost', '127.0.0.1', '[::1]'].includes(req.hostname)
    && !req.headers['x-forwarded-for'] && !req.headers['x-forwarded-host'];
}

app.get('/api/status', (req, res) => {
  const local = isLocal(req);
  res.set('Cache-Control', 'no-store').json({
    agent: 'ALTRON', status: 'ONLINE', mode: local ? 'local' : 'public',
    control_url: controlUrl(),
    ...(local && { youtube_authorized: fs.existsSync(path.join(__dirname, 'youtube_tokens.json')) }),
    timestamp: new Date().toISOString()
  });
});

// Stateless tools must never touch the owner's files, credentials or accounts.
function draftContent(topic) {
  return {
    status: 'DRAFT',
    hook: topic + ' सीख रहे हैं? पहले ये छोटा सा प्रयोग करें।',
    script: 'एक लक्ष्य चुनें और आज का नतीजा लिख लें। ' + topic +
      ' में सिर्फ़ एक बदलाव करें। सात दिन बाद उसी आँकड़े को फिर देखें। क्या बदला और क्या आप अगली बार अलग करेंगे?',
    caption: topic + ' का अपना पहला प्रयोग आज ही शुरू करें। सात दिन बाद नतीजा शेयर करें।'
  };
}

function jobSearch(role) {
  const q = encodeURIComponent(role);
  return {
    role, total_applied: 0,
    links: { LinkedIn: 'https://www.linkedin.com/jobs/search/?keywords=' + q, Indeed: 'https://in.indeed.com/jobs?q=' + q }
  };
}

function interviewDraft(role) {
  return {
    status: 'DRAFT', sent: false, booked: false,
    reply: 'Thank you for considering me for the ' + role +
      ' position. Could you share the interview format, available times and time zone? I’ll confirm a slot after checking my calendar.'
  };
}

function subject(value, fallback) {
  return typeof value === 'string' && value.trim() ? value.trim().slice(0, 120) : fallback;
}

const parseDraft = express.json({ limit: '8kb' });
app.post('/api/chat', parseDraft, (req, res) => {
  const message = req.body?.message;
  if (typeof message !== 'string' || !message.trim()) return res.status(400).json({ error: 'Enter a command.' });
  const detail = message.split(':').slice(1).join(':');
  const role = subject(detail, 'Digital Marketing Executive');
  if (/interview|इंटरव्यू|whatsapp|व्हाट्सएप/i.test(message)) {
    return res.json({ reply: 'रिप्लाई का ड्राफ्ट तैयार है।', action: 'INTERVIEW_DRAFT', data: interviewDraft(role) });
  }
  if (/job|जॉब|नौकरी|apply|अप्लाई|linkedin|indeed/i.test(message)) {
    return res.json({ reply: 'सर्च लिंक तैयार हैं। कोई आवेदन नहीं भेजा गया।', action: 'JOB_SEARCH', data: jobSearch(role) });
  }
  if (/कंटेंट|content|वीडियो|video|reel|youtube|स्क्रिप्ट|script|रील/i.test(message)) {
    return res.json({ reply: 'रील का ड्राफ्ट तैयार है।', action: 'GENERATE_CONTENT', data: draftContent(subject(detail, 'Digital marketing')) });
  }
  res.json({ action: 'HELP', reply: 'ALTRON ऑनलाइन है। Jobs, Reel या Interview लिखें। विषय जोड़ने के लिए “Reel: SEO” जैसा कमांड दें।' });
});
app.post('/api/content/generate', parseDraft, (req, res) => res.json(draftContent(subject(req.body?.topic, 'Digital marketing'))));
app.post('/api/jobs/search', parseDraft, (req, res) => res.json(jobSearch(subject(req.body?.role, 'Digital Marketing Executive'))));
app.post('/api/whatsapp/message', parseDraft, (req, res) => res.json(interviewDraft(subject(req.body?.role, 'Digital Marketing Executive'))));

// The legacy media and OAuth endpoints assume a trusted local workstation.
// Public requests stop here, before parsing uploads or touching private data.
app.use((req, res, next) => {
  const origin = req.get('Origin');
  if (!isLocal(req) || (origin && origin !== req.protocol + '://' + req.get('host'))) {
    return res.status(403).json({ success: false, error: 'Use the private dashboard for account operations.' });
  }
  next();
});

app.post('/api/jobs/apply', (req, res) => {
  res.status(409).json({ success: false, total_applied: 0, error: 'This dashboard only prepares job searches.' });
});

app.use(express.json({ limit: '50mb' }));
app.use(express.urlencoded({ limit: '50mb', extended: true }));
app.use('/uploads', express.static(uploadDir, {
  setHeaders(res) {
    res.set('X-Content-Type-Options', 'nosniff');
    res.set('Content-Security-Policy', "default-src 'none'; sandbox");
  }
}));

function mediaName(name) {
  const ext = path.extname(String(name)).toLowerCase();
  return randomUUID() + (/^\.[a-z0-9]{1,10}$/.test(ext) ? ext : '.bin');
}

function resolveVideo(url) {
  const match = typeof url === 'string' && /^\/uploads\/((?:edited\/)?[\w.-]+\.(?:mp4|webm|mov|mkv|avi|m4v))$/i.exec(url);
  return match ? path.join(uploadDir, match[1]) : null;
}

const storage = multer.diskStorage({
  destination: (req, file, cb) => {
    try { ensureDirectory(uploadDir); } catch (error) { return cb(error); }
    cb(null, uploadDir);
  },
  filename: (req, file, cb) => cb(null, mediaName(file.originalname))
});
const upload = multer({ storage, limits: { fileSize: 500 * 1024 * 1024 } });

const PROFILE_FILE = path.join(__dirname, 'applicant_profile.json');
const POST_QUEUE_FILE = path.join(__dirname, 'post_distribution_queue.json');
function getProfile() {
  try { return JSON.parse(fs.readFileSync(PROFILE_FILE, 'utf-8')); }
  catch { return {}; }
}

function readQueue() {
  try { return JSON.parse(fs.readFileSync(POST_QUEUE_FILE, 'utf-8')); }
  catch (error) {
    if (error.code === 'ENOENT') return [];
    throw error;
  }
}

// Profile endpoint
app.get('/api/profile', (req, res) => {
  res.json(getProfile());
});

// --- Media & Post Upload Distribution Engine ---
app.post('/api/media/upload', upload.single('media'), (req, res) => {
  const { title, caption } = req.body;
  let platforms = req.body.platforms;
  if (typeof platforms === 'string') {
    try { platforms = JSON.parse(platforms); } catch (e) { platforms = [platforms]; }
  }
  const profile = getProfile();

  let savedFilePath = req.file ? `/uploads/${req.file.filename}` : "";
  if (!savedFilePath && req.body.mediaBase64 && req.body.fileName) {
    try {
      const base64Data = req.body.mediaBase64.replace(/^data:[^,]+;base64,/, '');
      const uniqueName = mediaName(req.body.fileName);
      const fullPath = path.join(ensureDirectory(uploadDir), uniqueName);
      fs.writeFileSync(fullPath, Buffer.from(base64Data, 'base64'));
      savedFilePath = `/uploads/${uniqueName}`;
    } catch (err) {
      return res.status(500).json({ success: false, error: 'Could not save media.' });
    }
  }

  const postPackage = {
    id: 'post_' + randomUUID(),
    title: title || "Untitled Content",
    caption: caption || "",
    media_url: savedFilePath,
    target_platforms: platforms || ["YouTube Shorts", "Instagram Reels"],
    channel_id: profile.youtube?.channel_id || null,
    status: "PENDING_YOUR_REVIEW",
    created_at: new Date().toLocaleString()
  };

  try {
    const queue = readQueue();
    queue.unshift(postPackage);
    fs.writeFileSync(POST_QUEUE_FILE, JSON.stringify(queue, null, 2));
  } catch (e) {
    return res.status(500).json({ success: false, error: 'Could not save the review queue.' });
  }

  res.json({
    success: true,
    message: "Post sent to review queue for your final approval!",
    post: postPackage
  });
});

// Post Queue Getter
app.get('/api/media/queue', (req, res) => {
  try {
    res.json(readQueue());
  } catch(e) {
    res.status(500).json({ success: false, error: 'Could not read the review queue.' });
  }
});

// --- Real YouTube Automation API ---
app.get('/api/youtube/auth', (req, res) => {
  try {
    const redirectUri = `${req.protocol}://${req.get('host')}/api/youtube/callback`;
    const url = youtubeService().getAuthUrl(redirectUri);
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
    await youtubeService().handleOAuthCallback(code, redirectUri);
    res.redirect('/?yt=connected');
  } catch (err) {
    res.redirect(`/?yt_error=${encodeURIComponent(err.message)}`);
  }
});

app.get('/api/youtube/channel', async (req, res) => {
  try {
    const stats = await youtubeService().getChannelStats();
    res.json({ success: true, channel: stats });
  } catch (err) {
    res.status(400).json({ success: false, error: err.message });
  }
});

app.post('/api/youtube/upload', upload.single('video'), async (req, res) => {
  try {
    const { title, description, tags, privacyStatus, isShort, mediaBase64, fileName, uploadedPath } = req.body;
    let targetFile = req.file ? req.file.path : resolveVideo(uploadedPath);

    if (!targetFile && mediaBase64 && fileName) {
      const base64Data = mediaBase64.replace(/^data:([A-Za-z-+/0-9]+);base64,/, '');
      const uniqueName = mediaName(req.body.fileName);
      targetFile = path.join(ensureDirectory(uploadDir), uniqueName);
      fs.writeFileSync(targetFile, Buffer.from(base64Data, 'base64'));
    }

    if (!targetFile || !fs.existsSync(targetFile)) {
      return res.status(400).json({ success: false, error: 'Please select a video file to upload to YouTube.' });
    }

    const result = await youtubeService().uploadVideo({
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
    const comments = await youtubeService().getLatestComments(req.params.videoId);
    res.json({ success: true, comments });
  } catch (err) {
    res.status(400).json({ success: false, error: err.message });
  }
});

app.post('/api/youtube/reply', async (req, res) => {
  try {
    const { parentId, replyText } = req.body;
    const data = await youtubeService().replyToComment(parentId, replyText);
    res.json({ success: true, reply: data });
  } catch (err) {
    res.status(400).json({ success: false, error: err.message });
  }
});

app.get('/api/youtube/research', async (req, res) => {
  try {
    const q = req.query.q || 'digital marketing AI tools';
    const ccOnly = req.query.cc === 'true';
    const results = await youtubeService().researchTopics(q, ccOnly);
    res.json({ success: true, query: q, creativeCommonsOnly: ccOnly, results });
  } catch (err) {
    res.status(400).json({ success: false, error: err.message });
  }
});

// --- Real Facebook & Instagram Automation API ---
app.post('/api/facebook/connect-token', async (req, res) => {
  try {
    const { token } = req.body;
    const saved = await facebookService().connectWithToken(token);
    res.json({ success: true, data: { pageName: saved.pageName, userName: saved.userName, pageId: saved.pageId } });
  } catch (err) {
    res.status(400).json({ success: false, error: err.message });
  }
});

app.get('/api/facebook/status', async (req, res) => {
  try {
    const status = await facebookService().getPageStatus();
    const { connected, page, instagramAccountId, error } = status;
    res.json({ success: true, connected, page, instagramAccountId, error });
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
    const result = await facebookService().uploadVideoToPage({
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
    const result = await facebookService().uploadReelToInstagram({ videoUrl, caption });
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

    const jobId = 'job_' + randomUUID();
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
            inputPath = await videoEditorService().downloadVideoWithYtDlp(cleanUrl, uploadDir, {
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
            const dlPath = path.join(ensureDirectory(uploadDir), `url_${randomUUID()}.mp4`);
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
            const dubAudio = await hindiDubbingService().generateHindiVoice(dubbedScript, hindiVoice);
            customAudioPath = dubAudio.filePath;
          } catch (dubErr) {
            dubbingWarning = `Hindi TTS failed (${dubErr.message}); video edited with original/muted audio.`;
          }
        } else if (!customAudioPath && (autoTranslateHindi === 'true' || autoTranslateHindi === true)) {
          try {
            updateJob({ stage: 'translating_hindi', percent: 25, message: 'Translating English audio to Hindi script (Gemini)...' });
            dubbedScript = await hindiDubbingService().translateVideoAudioToHindiScript(inputPath);
            updateJob({ stage: 'generating_voice', percent: 40, message: 'Generating Hindi AI Voice (Edge-TTS)...' });
            const dubAudio = await hindiDubbingService().generateHindiVoice(dubbedScript, hindiVoice);
            customAudioPath = dubAudio.filePath;
          } catch (dubErr) {
            dubbingWarning = `Auto Hindi Dub skipped (${dubErr.message}); video edited without dubbing.`;
          }
        }

        updateJob({ stage: 'editing_ffmpeg', percent: 45, message: 'Editing video with FFmpeg (0%)...' });
        const edited = await videoEditorService().processVideo({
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
    const data = await stockVideoService().searchStockVideos(query);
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
    const audio = await hindiDubbingService().generateHindiVoice(text, voice);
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
      const audioBuffer = await elevenLabsService().synthesizeSpeech(text, voiceId);
      res.setHeader('Content-Type', 'audio/mpeg');
      return res.send(audioBuffer);
    } catch (_) {
      const fallback = await hindiDubbingService().generateHindiVoice(text, 'hi-IN-MadhurNeural');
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
    const pages = (accounts.data || []).map(({ id, name, instagram_business_account }) => ({ id, name, instagram_business_account }));
    res.json({ valid: !me.error, me: { id: me.id, name: me.name }, accounts: { data: pages } });
  } catch (err) {
    res.status(500).json({ valid: false, error: err.message });
  }
});

// Keep parser and storage errors useful without returning local paths or stack traces.
app.use((error, req, res, next) => {
  if (res.headersSent) return next(error);
  const status = error.code === 'LIMIT_FILE_SIZE' ? 413 : (error.status || 500);
  const message = status === 413 ? 'Request too large.' : status === 400 ? 'Invalid request.' : 'Request failed.';
  res.status(status).json({ success: false, error: message });
});

module.exports = app;

if (require.main === module && !onVercel) {
  app.listen(PORT, '127.0.0.1', () => {
    console.log('ALTRON dashboard running on http://127.0.0.1:' + PORT);
  });
}
