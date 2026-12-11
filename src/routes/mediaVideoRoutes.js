const express = require('express');
const fs = require('fs');
const crypto = require('crypto');
const multer = require('multer');
const { env } = require('../config/env');
const { VideoJob } = require('../db/models');
const { requireAuth } = require('../middleware/auth');
const { assertSafePublicUrl } = require('../utils/urlValidator');
const { assertValidUploadedMedia } = require('../utils/pathGuard');
const videoEditorService = require('../../videoEditorService');
const hindiDubbingService = require('../../hindiDubbingService');
const elevenLabsService = require('../../elevenLabsService');
const stockVideoService = require('../../stockVideoService');

const router = express.Router();

const storage = multer.diskStorage({
  destination: (_req, _file, cb) => cb(null, env.uploadDir),
  filename: (_req, file, cb) => {
    const safeName = String(file.originalname || 'media').replace(/[^a-zA-Z0-9._-]/g, '_');
    cb(null, `${Date.now()}_${safeName}`);
  }
});

const upload = multer({
  storage,
  limits: { fileSize: 450 * 1024 * 1024 }
});

router.get('/video/jobs', async (_req, res, next) => {
  try {
    const jobs = await VideoJob.find().sort({ createdAt: -1 }).limit(30).lean();
    res.json({ success: true, jobs });
  } catch (err) {
    next(err);
  }
});

router.get('/video/job/:jobId', async (req, res, next) => {
  try {
    const job = await VideoJob.findOne({ jobId: req.params.jobId }).lean();
    if (!job) {
      return res.status(404).json({ success: false, error: 'Job not found.' });
    }
    res.json({ success: true, ...job });
  } catch (err) {
    next(err);
  }
});

router.post('/video/job/:jobId/cancel', async (req, res, next) => {
  try {
    const job = await VideoJob.findOne({ jobId: req.params.jobId });
    if (!job) return res.status(404).json({ success: false, error: 'Job not found.' });
    if (['completed', 'failed', 'cancelled'].includes(job.status)) {
      return res.json({ success: true, job, message: `Job already ${job.status}.` });
    }
    job.status = 'cancelled';
    job.stage = 'cancelled';
    job.message = 'Cancelled by administrator.';
    job.logs.push({ timestamp: new Date(), text: 'Cancelled by user.' });
    await job.save();
    videoEditorService.cancelVideoProcess(job.jobId);
    res.json({ success: true, job });
  } catch (err) {
    next(err);
  }
});

router.post('/video/job/:jobId/retry', async (req, res, next) => {
  try {
    const job = await VideoJob.findOne({ jobId: req.params.jobId });
    if (!job) return res.status(404).json({ success: false, error: 'Job not found.' });
    job.status = 'queued';
    job.stage = 'queued';
    job.percent = 0;
    job.error = '';
    job.attempts = 0;
    job.message = 'Re-queued for processing.';
    await job.save();
    res.json({ success: true, job });
  } catch (err) {
    next(err);
  }
});

router.post('/video/cleanup', (_req, res) => {
  const removed = videoEditorService.cleanupTempFiles(env.mediaRetentionHours);
  res.json({ success: true, removedCount: removed.length, removed });
});

router.post('/video/edit', upload.fields([{ name: 'video', maxCount: 1 }, { name: 'audio', maxCount: 1 }]), async (req, res, next) => {
  try {
    const videoFile = req.files?.video?.[0];
    const audioFile = req.files?.audio?.[0];
    const {
      videoUrl,
      convertToVertical,
      cropSquare,
      muteAudio,
      startTime,
      duration,
      speed,
      overlayText,
      subtitleText,
      autoTranslateHindi,
      hindiScriptText,
      hindiVoice
    } = req.body || {};

    const cleanUrl = videoUrl ? String(videoUrl).trim() : '';
    if (!videoFile && !cleanUrl) {
      return res.status(400).json({ success: false, error: 'Please select a video file or enter a public video URL.' });
    }

    if (videoFile) {
      assertValidUploadedMedia(videoFile.path, ['video/']);
    }
    if (audioFile) {
      assertValidUploadedMedia(audioFile.path, ['audio/']);
    }
    if (!videoFile && cleanUrl) {
      await assertSafePublicUrl(cleanUrl);
    }

    const jobId = `job_${Date.now()}_${crypto.randomBytes(3).toString('hex')}`;
    const isYtDlp = Boolean(cleanUrl && /(youtube\.com|youtu\.be|instagram\.com|facebook\.com|fb\.watch)/i.test(cleanUrl));

    const job = await VideoJob.create({
      jobId,
      status: 'queued',
      stage: 'queued',
      percent: 5,
      message: videoFile ? 'Queued uploaded video for FFmpeg...' : 'Queued remote URL for validation & download...',
      inputSource: videoFile ? 'upload' : (isYtDlp ? 'yt-dlp' : 'url'),
      inputPath: videoFile ? videoFile.path : '',
      sourceUrl: cleanUrl,
      customAudioPath: audioFile ? audioFile.path : '',
      options: {
        convertToVertical: convertToVertical !== 'false' && convertToVertical !== false,
        cropSquare: cropSquare === 'true' || cropSquare === true,
        muteAudio: muteAudio === 'true' || muteAudio === true,
        startTime: Math.max(0, Number(startTime) || 0),
        duration: Math.max(0, Number(duration) || 0),
        speed: Math.min(2.0, Math.max(0.5, Number(speed) || 1.0)),
        overlayText: String(overlayText || '').slice(0, 120),
        subtitleText: String(subtitleText || '').slice(0, 1000),
        autoTranslateHindi: autoTranslateHindi === 'true' || autoTranslateHindi === true,
        hindiScriptText: String(hindiScriptText || '').slice(0, 2000),
        hindiVoice: String(hindiVoice || 'hi-IN-MadhurNeural')
      },
      logs: [{ timestamp: new Date(), text: 'Job created and queued in MongoDB.' }]
    });

    res.status(202).json({ success: true, jobId: job.jobId, job });
  } catch (err) {
    if (req.files?.video?.[0]?.path && fs.existsSync(req.files.video[0].path)) {
      try { fs.unlinkSync(req.files.video[0].path); } catch {}
    }
    if (req.files?.audio?.[0]?.path && fs.existsSync(req.files.audio[0].path)) {
      try { fs.unlinkSync(req.files.audio[0].path); } catch {}
    }
    res.status(400).json({ success: false, error: err.message });
  }
});

router.get('/stock/videos', async (req, res) => {
  try {
    const query = req.query.q || 'technology digital marketing';
    const data = await stockVideoService.searchStockVideos(query);
    res.json({ success: true, ...data });
  } catch (err) {
    res.status(400).json({ success: false, error: err.message });
  }
});

router.post('/voice/edge-tts', async (req, res) => {
  try {
    const { text, voice } = req.body || {};
    if (!text) return res.status(400).json({ success: false, error: 'Text is required.' });
    const audio = await hindiDubbingService.generateHindiVoice(text, voice);
    res.json({ success: true, audio });
  } catch (err) {
    res.status(400).json({ success: false, error: err.message });
  }
});

router.post('/voice/speak', async (req, res) => {
  try {
    const { text, voiceId, voice } = req.body || {};
    if (!text) return res.status(400).json({ success: false, error: 'Text is required.' });
    try {
      const audioBuffer = await elevenLabsService.synthesizeSpeech(text, voiceId);
      res.setHeader('Content-Type', 'audio/mpeg');
      return res.send(audioBuffer);
    } catch {
      const fallback = await hindiDubbingService.generateHindiVoice(text, voice || 'hi-IN-MadhurNeural');
      const buf = fs.readFileSync(fallback.filePath);
      res.setHeader('Content-Type', 'audio/mpeg');
      return res.send(buf);
    }
  } catch (err) {
    res.status(400).json({ success: false, error: err.message });
  }
});

module.exports = router;
