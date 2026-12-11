const express = require('express');
const fs = require('fs');
const crypto = require('crypto');
const multer = require('multer');
const { env } = require('../config/env');
const {
  GeneratedContent,
  PublishingHistory,
  ConnectedAccount
} = require('../db/models');
const { requireAuth } = require('../middleware/auth');
const { resolveWithinDir, assertValidUploadedMedia } = require('../utils/pathGuard');
const contentService = require('../services/contentService');
const youtubeService = require('../../youtubeService');
const facebookService = require('../../facebookService');

const router = express.Router();

const storage = multer.diskStorage({
  destination: (_req, _file, cb) => cb(null, env.uploadDir),
  filename: (_req, file, cb) => {
    const safeName = String(file.originalname || 'upload').replace(/[^a-zA-Z0-9._-]/g, '_');
    cb(null, `${Date.now()}_${safeName}`);
  }
});

const upload = multer({
  storage,
  limits: { fileSize: 450 * 1024 * 1024 }
});

// Public OAuth callback & redirect must still work cleanly when triggered by logged-in admin
router.get('/youtube/auth', requireAuth, (req, res) => {
  try {
    const redirectUri = `${req.protocol}://${req.get('host')}/api/youtube/callback`;
    const url = youtubeService.getAuthUrl(redirectUri);
    res.redirect(url);
  } catch (err) {
    res.status(500).send(`YouTube Auth Setup Error: ${err.message}`);
  }
});

router.get('/youtube/callback', async (req, res) => {
  const { code, error } = req.query;
  if (error) return res.redirect(`/?yt_error=${encodeURIComponent(error)}`);
  if (!code) return res.redirect('/?yt_error=missing_code');
  try {
    const redirectUri = `${req.protocol}://${req.get('host')}/api/youtube/callback`;
    await youtubeService.handleOAuthCallback(code, redirectUri);
    res.redirect('/?yt=connected');
  } catch (err) {
    res.redirect(`/?yt_error=${encodeURIComponent(err.message)}`);
  }
});

// --- AI Content Studio ---
router.get('/content', async (req, res, next) => {
  try {
    const filter = {};
    if (req.query.status) filter.approvalStatus = req.query.status;
    if (req.query.platform) filter.platform = req.query.platform;
    const items = await GeneratedContent.find(filter).sort({ createdAt: -1 }).limit(40).lean();
    res.json({ success: true, items });
  } catch (err) {
    next(err);
  }
});

router.post('/content/generate', async (req, res) => {
  try {
    const { platform, language, category, audience, tone, topic } = req.body || {};
    const { record, sourceType } = await contentService.generateContent({
      platform,
      language,
      category,
      audience,
      tone,
      topic
    });
    res.json({ success: true, sourceType, item: record });
  } catch (err) {
    res.status(400).json({ success: false, sourceType: 'error', error: err.message });
  }
});

router.patch('/content/:id', async (req, res, next) => {
  try {
    const item = await GeneratedContent.findById(req.params.id);
    if (!item) return res.status(404).json({ success: false, error: 'Content item not found.' });
    if (req.body.payload && typeof req.body.payload === 'object') {
      item.payload = { ...item.payload, ...req.body.payload };
    }
    if (req.body.topic) item.topic = String(req.body.topic).trim();
    await item.save();
    res.json({ success: true, item });
  } catch (err) {
    next(err);
  }
});

router.post('/content/:id/approve', async (req, res, next) => {
  try {
    const item = await GeneratedContent.findByIdAndUpdate(
      req.params.id,
      { $set: { approvalStatus: 'approved', approvedAt: new Date() } },
      { returnDocument: 'after' }
    );
    if (!item) return res.status(404).json({ success: false, error: 'Content item not found.' });
    res.json({ success: true, item });
  } catch (err) {
    next(err);
  }
});

router.post('/content/:id/reject', async (req, res, next) => {
  try {
    const item = await GeneratedContent.findByIdAndUpdate(
      req.params.id,
      { $set: { approvalStatus: 'rejected' } },
      { returnDocument: 'after' }
    );
    if (!item) return res.status(404).json({ success: false, error: 'Content item not found.' });
    res.json({ success: true, item });
  } catch (err) {
    next(err);
  }
});

// --- Social Media Management Center ---
router.get('/social/overview', async (_req, res, next) => {
  try {
    const [accounts, history, counts] = await Promise.all([
      ConnectedAccount.find().select('-encryptedTokens').lean(),
      PublishingHistory.find().sort({ createdAt: -1 }).limit(30).lean(),
      PublishingHistory.aggregate([
        { $group: { _id: '$status', count: { $sum: 1 } } }
      ])
    ]);
    res.json({ success: true, accounts, history, counts });
  } catch (err) {
    next(err);
  }
});

router.get('/media/queue', async (_req, res, next) => {
  try {
    const items = await PublishingHistory.find().sort({ createdAt: -1 }).limit(40).lean();
    res.json(items);
  } catch (err) {
    next(err);
  }
});

router.post('/media/upload', upload.single('media'), async (req, res) => {
  try {
    const { title, caption, autoPublish, scheduledFor, privacyStatus, mediaUrl } = req.body || {};
    let platforms = req.body?.platforms;
    if (typeof platforms === 'string') {
      try { platforms = JSON.parse(platforms); } catch { platforms = [platforms]; }
    }
    if (!Array.isArray(platforms) || platforms.length === 0) {
      platforms = ['youtube'];
    }

    let localPath = '';
    if (req.file) {
      assertValidUploadedMedia(req.file.path, ['video/', 'image/']);
      localPath = req.file.path;
    }

    const isAutoPublish = autoPublish === true || autoPublish === 'true';
    const created = [];

    for (const rawPlat of platforms) {
      const pLower = String(rawPlat).toLowerCase();
      const platform = pLower.includes('facebook')
        ? 'facebook'
        : (pLower.includes('instagram') ? 'instagram' : 'youtube');

      const idempotencyKey = crypto
        .createHash('sha256')
        .update(`${platform}:${title || ''}:${localPath || mediaUrl || ''}:${Date.now()}`)
        .digest('hex');

      const record = await PublishingHistory.create({
        platform,
        title: String(title || 'Untitled Content').slice(0, 150),
        caption: String(caption || ''),
        mediaPath: localPath,
        mediaUrl: mediaUrl ? String(mediaUrl).trim() : (req.file ? `/uploads/${req.file.filename}` : ''),
        privacyStatus: privacyStatus || 'private',
        status: isAutoPublish ? 'queued' : 'pending_review',
        scheduledFor: scheduledFor ? new Date(scheduledFor) : null,
        idempotencyKey
      });
      created.push(record);
    }

    res.status(201).json({
      success: true,
      message: isAutoPublish
        ? 'Publishing job(s) queued for real platform worker dispatch.'
        : 'Saved to review queue. Approve in Social Media Manager to publish.',
      posts: created
    });
  } catch (err) {
    if (req.file?.path && fs.existsSync(req.file.path)) {
      try { fs.unlinkSync(req.file.path); } catch {}
    }
    res.status(400).json({ success: false, error: err.message });
  }
});

router.post('/publishing/:id/approve', async (req, res, next) => {
  try {
    const item = await PublishingHistory.findById(req.params.id);
    if (!item) return res.status(404).json({ success: false, error: 'Publish record not found.' });
    if (item.status === 'published') {
      return res.status(409).json({ success: false, error: 'Duplicate prevented: already published.' });
    }
    item.status = 'queued';
    item.error = '';
    await item.save();
    res.json({ success: true, item });
  } catch (err) {
    next(err);
  }
});

router.post('/publishing/:id/retry', async (req, res, next) => {
  try {
    const item = await PublishingHistory.findById(req.params.id);
    if (!item) return res.status(404).json({ success: false, error: 'Publish record not found.' });
    if (item.status === 'published') {
      return res.status(409).json({ success: false, error: 'Already published.' });
    }
    item.status = 'queued';
    item.attempts = 0;
    item.error = '';
    await item.save();
    res.json({ success: true, item });
  } catch (err) {
    next(err);
  }
});

router.post('/publishing/:id/cancel', async (req, res, next) => {
  try {
    const item = await PublishingHistory.findByIdAndUpdate(
      req.params.id,
      { $set: { status: 'cancelled' } },
      { returnDocument: 'after' }
    );
    if (!item) return res.status(404).json({ success: false, error: 'Publish record not found.' });
    res.json({ success: true, item });
  } catch (err) {
    next(err);
  }
});

// --- YouTube Studio APIs ---
router.get('/youtube/channel', async (_req, res) => {
  try {
    const stats = await youtubeService.getChannelStats();
    res.json({ success: true, channel: stats });
  } catch (err) {
    res.status(400).json({ success: false, error: err.message });
  }
});

router.post('/youtube/upload', upload.single('video'), async (req, res) => {
  try {
    const { title, description, tags, privacyStatus, isShort, uploadedPath } = req.body || {};
    let targetFile = null;

    if (req.file) {
      assertValidUploadedMedia(req.file.path, ['video/']);
      targetFile = req.file.path;
    } else if (uploadedPath) {
      // Strictly resolve within uploads/ directory (blocks ../../ traversal)
      targetFile = resolveWithinDir(env.uploadDir, String(uploadedPath).replace(/^\/?uploads[/\\]?/i, ''));
      assertValidUploadedMedia(targetFile, ['video/']);
    }

    if (!targetFile || !fs.existsSync(targetFile)) {
      return res.status(400).json({ success: false, error: 'Please select a valid video file to upload to YouTube.' });
    }

    const cleanTitle = String(title || 'AI & Digital Marketing Update #Shorts').trim();
    const dup = await PublishingHistory.findOne({
      platform: 'youtube',
      title: cleanTitle,
      mediaPath: targetFile,
      status: 'published'
    });
    if (dup) {
      return res.status(409).json({
        success: false,
        error: `Duplicate prevented: "${cleanTitle}" was already published (${dup.externalUrl}).`
      });
    }

    const result = await youtubeService.uploadVideo({
      filePath: targetFile,
      title: cleanTitle,
      description: description || 'Automated upload by Altron Agent',
      tags: Array.isArray(tags) ? tags : (tags ? String(tags).split(',').map(t => t.trim()) : ['AI', 'DigitalMarketing']),
      privacyStatus: privacyStatus || 'private',
      isShort: isShort !== false && isShort !== 'false'
    });

    await PublishingHistory.create({
      platform: 'youtube',
      title: result.title || cleanTitle,
      caption: description || '',
      mediaPath: targetFile,
      privacyStatus: result.privacyStatus || privacyStatus || 'private',
      status: 'published',
      externalId: result.videoId,
      externalUrl: result.url,
      publishedAt: new Date()
    });

    res.json({ success: true, uploaded: result });
  } catch (err) {
    if (req.file?.path && fs.existsSync(req.file.path)) {
      try { fs.unlinkSync(req.file.path); } catch {}
    }
    res.status(400).json({ success: false, error: err.message });
  }
});

router.get('/youtube/comments/:videoId', async (req, res) => {
  try {
    const comments = await youtubeService.getLatestComments(req.params.videoId);
    res.json({ success: true, comments });
  } catch (err) {
    res.status(400).json({ success: false, error: err.message });
  }
});

router.post('/youtube/reply', async (req, res) => {
  try {
    const { parentId, replyText } = req.body || {};
    const data = await youtubeService.replyToComment(parentId, replyText);
    res.json({ success: true, reply: data });
  } catch (err) {
    res.status(400).json({ success: false, error: err.message });
  }
});

router.get('/youtube/research', async (req, res) => {
  try {
    const q = req.query.q || 'digital marketing AI tools';
    const ccOnly = req.query.cc === 'true';
    const results = await youtubeService.researchTopics(q, ccOnly);
    res.json({ success: true, query: q, creativeCommonsOnly: ccOnly, results });
  } catch (err) {
    res.status(400).json({ success: false, error: err.message });
  }
});

// --- Facebook & Instagram APIs ---
router.post('/facebook/connect-token', async (req, res) => {
  try {
    const { token } = req.body || {};
    const saved = await facebookService.connectWithToken(token);
    res.json({ success: true, data: saved });
  } catch (err) {
    res.status(400).json({ success: false, error: err.message });
  }
});

router.get('/facebook/status', async (_req, res) => {
  try {
    const status = await facebookService.getPageStatus();
    res.json({ success: true, ...status });
  } catch (err) {
    res.status(400).json({ success: false, error: err.message });
  }
});

router.post('/facebook/post', async (req, res) => {
  try {
    const { message } = req.body || {};
    if (!message || !String(message).trim()) {
      return res.status(400).json({ success: false, error: 'Post message is required.' });
    }
    const result = await facebookService.publishTextToPage({ message });
    await PublishingHistory.create({
      platform: 'facebook',
      title: String(message).slice(0, 80),
      caption: message,
      status: 'published',
      externalId: result.postId,
      externalUrl: result.url,
      publishedAt: new Date()
    });
    res.json({ success: true, published: result });
  } catch (err) {
    res.status(400).json({ success: false, error: err.message });
  }
});

router.post('/facebook/upload', upload.single('video'), async (req, res) => {
  try {
    const { title, description } = req.body || {};
    if (!req.file) {
      return res.status(400).json({ success: false, error: 'Please select a video file (.mp4) to upload to Facebook.' });
    }
    assertValidUploadedMedia(req.file.path, ['video/']);
    const result = await facebookService.uploadVideoToPage({
      filePath: req.file.path,
      title: title || req.file.originalname,
      description: description || ''
    });
    await PublishingHistory.create({
      platform: 'facebook',
      title: title || req.file.originalname,
      caption: description || '',
      mediaPath: req.file.path,
      status: 'published',
      externalId: result.videoId,
      externalUrl: result.url,
      publishedAt: new Date()
    });
    res.json({ success: true, uploaded: result });
  } catch (err) {
    if (req.file?.path && fs.existsSync(req.file.path)) {
      try { fs.unlinkSync(req.file.path); } catch {}
    }
    res.status(400).json({ success: false, error: err.message });
  }
});

router.get('/instagram/status', async (_req, res) => {
  try {
    const status = await facebookService.getInstagramStatus();
    res.json({ success: true, ...status });
  } catch (err) {
    res.status(400).json({ success: false, error: err.message });
  }
});

router.post('/instagram/upload', async (req, res) => {
  try {
    const { videoUrl, caption } = req.body || {};
    const result = await facebookService.uploadReelToInstagram({ videoUrl, caption });
    await PublishingHistory.create({
      platform: 'instagram',
      title: String(caption || 'Instagram Reel').slice(0, 80),
      caption: caption || '',
      mediaUrl: videoUrl,
      status: 'published',
      externalId: result.mediaId,
      externalUrl: result.url || '',
      publishedAt: new Date()
    });
    res.json({ success: true, published: result });
  } catch (err) {
    res.status(400).json({ success: false, error: err.message });
  }
});

router.get('/meta/verify', async (_req, res) => {
  const token = env.metaAccessToken;
  if (!token) {
    return res.status(400).json({ valid: false, error: 'META_ACCESS_TOKEN is not set in .env' });
  }
  try {
    const [meRes, accRes] = await Promise.all([
      fetch(`https://graph.facebook.com/v21.0/me?fields=id,name&access_token=${encodeURIComponent(token)}`, { signal: AbortSignal.timeout(15000) }),
      fetch(`https://graph.facebook.com/v21.0/me/accounts?fields=id,name,instagram_business_account&access_token=${encodeURIComponent(token)}`, { signal: AbortSignal.timeout(15000) })
    ]);
    const me = await meRes.json();
    const accounts = await accRes.json();
    res.json({ valid: !me.error, me, accounts });
  } catch (err) {
    res.status(500).json({ valid: false, error: err.message });
  }
});

module.exports = router;
