const express = require('express');
const fs = require('fs');
const path = require('path');
const { env, validateEnv } = require('../config/env');
const { isDatabaseConnected } = require('../db/connection');
const {
  AutomationSetting,
  Notification,
  ActivityLog,
  ErrorLog,
  VideoJob,
  PublishingHistory,
  GeneratedContent,
  JobApplication,
  InterviewRecord,
  VoiceConversation
} = require('../db/models');
const { requireAuth } = require('../middleware/auth');
const aiAssistantService = require('../services/aiAssistantService');
const jobRunner = require('../workers/jobRunner');
const youtubeService = require('../../youtubeService');
const facebookService = require('../../facebookService');
const calendarGmailService = require('../services/calendarGmailService');

const router = express.Router();

// Public health check (no PII or secrets)
router.get('/health', (_req, res) => {
  const dbOk = isDatabaseConnected();
  res.status(dbOk ? 200 : 503).json({
    status: dbOk ? 'ok' : 'degraded',
    database: dbOk ? 'connected' : 'disconnected',
    uptimeSeconds: Math.round(process.uptime()),
    timestamp: new Date().toISOString()
  });
});

router.get('/status', async (_req, res, next) => {
  try {
    const envCheck = validateEnv();
    const [ytAuthed, fbStatus, igStatus, scopes] = await Promise.all([
      youtubeService.isAuthenticatedAsync(),
      facebookService.getPageStatus().catch(() => ({ connected: false })),
      facebookService.getInstagramStatus().catch(() => ({ connected: false })),
      calendarGmailService.getScopeStatus().catch(() => ({ calendarAuthorized: false, gmailAuthorized: false }))
    ]);

    res.json({
      agent: env.agentName,
      owner: env.ownerName,
      timezone: env.timezone,
      database: isDatabaseConnected() ? 'connected' : 'disconnected',
      youtube_oauth_configured: fs.existsSync(path.resolve(env.rootDir, env.youtubeClientSecretFile)),
      youtube_authorized: ytAuthed,
      facebook_connected: Boolean(fbStatus.connected),
      instagram_connected: Boolean(igStatus.connected),
      calendar_authorized: Boolean(scopes.calendarAuthorized),
      gmail_authorized: Boolean(scopes.gmailAuthorized),
      features: envCheck.features,
      warnings: envCheck.warnings,
      status: 'ONLINE',
      port: env.port,
      timestamp: new Date().toISOString()
    });
  } catch (err) {
    next(err);
  }
});

// --- Conversational Voice & Chat Brain ---
router.post('/chat', async (req, res) => {
  try {
    const { message, sessionId } = req.body || {};
    const result = await aiAssistantService.handleConversation({
      message,
      sessionId: sessionId || req.session?.userId || 'default'
    });
    res.json({ success: true, ...result });
  } catch (err) {
    res.status(400).json({ success: false, error: err.message });
  }
});

router.get('/chat/history', async (req, res, next) => {
  try {
    const sessionId = req.query.sessionId || req.session?.userId || 'default';
    const items = await VoiceConversation.find({ sessionId }).sort({ createdAt: -1 }).limit(30).lean();
    res.json({ success: true, items: items.reverse() });
  } catch (err) {
    next(err);
  }
});

router.delete('/chat/history', async (req, res, next) => {
  try {
    const sessionId = req.query.sessionId || req.session?.userId || 'default';
    await VoiceConversation.deleteMany({ sessionId });
    res.json({ success: true });
  } catch (err) {
    next(err);
  }
});

// --- Central Automation Control ---
router.get('/automation', async (_req, res, next) => {
  try {
    const modules = await AutomationSetting.find().sort({ moduleKey: 1 }).lean();
    res.json({ success: true, modules });
  } catch (err) {
    next(err);
  }
});

router.patch('/automation/:moduleKey', async (req, res, next) => {
  try {
    const allowed = ['enabled', 'paused', 'intervalMinutes', 'timezone', 'requireApproval'];
    const update = {};
    for (const key of allowed) {
      if (req.body[key] !== undefined) update[key] = req.body[key];
    }
    if (update.enabled === true && update.paused !== true) {
      update.nextRunAt = new Date(Date.now() + (Number(update.intervalMinutes) || 60) * 60 * 1000);
    }
    const mod = await AutomationSetting.findOneAndUpdate(
      { moduleKey: req.params.moduleKey },
      { $set: update },
      { returnDocument: 'after' }
    );
    if (!mod) return res.status(404).json({ success: false, error: 'Automation module not found.' });
    res.json({ success: true, module: mod });
  } catch (err) {
    next(err);
  }
});

router.post('/automation/:moduleKey/run', async (req, res) => {
  try {
    const result = await jobRunner.runAutomationModule(req.params.moduleKey);
    res.json({ success: true, result });
  } catch (err) {
    res.status(400).json({ success: false, error: err.message });
  }
});

router.post('/automation/emergency-stop', async (_req, res, next) => {
  try {
    await AutomationSetting.updateMany(
      {},
      { $set: { emergencyStop: true, enabled: false, paused: true, lastStatus: 'stopped' } }
    );
    await Notification.create({
      type: 'warning',
      category: 'AUTOMATION',
      title: 'Emergency Stop Activated',
      message: 'All automation modules have been halted.',
      actionView: 'automation'
    });
    res.json({ success: true, message: 'Emergency stop activated across all modules.' });
  } catch (err) {
    next(err);
  }
});

router.post('/automation/emergency-clear', async (_req, res, next) => {
  try {
    await AutomationSetting.updateMany({}, { $set: { emergencyStop: false } });
    res.json({ success: true, message: 'Emergency stop cleared. Modules remain disabled until manually re-enabled.' });
  } catch (err) {
    next(err);
  }
});

// --- Analytics, Logs, Notifications ---
router.get('/analytics', async (_req, res, next) => {
  try {
    const [
      contentCount,
      videoCounts,
      publishCounts,
      realJobsCount,
      legacyJobsCount,
      realInterviewsCount,
      unreadNotifs,
      ytStats
    ] = await Promise.all([
      GeneratedContent.countDocuments(),
      VideoJob.aggregate([{ $group: { _id: '$status', count: { $sum: 1 } } }]),
      PublishingHistory.aggregate([{ $group: { _id: '$status', count: { $sum: 1 } } }]),
      JobApplication.countDocuments({ legacySimulated: { $ne: true } }),
      JobApplication.countDocuments({ legacySimulated: true }),
      InterviewRecord.countDocuments({ legacySimulated: { $ne: true } }),
      Notification.countDocuments({ read: false }),
      youtubeService.getChannelStats().catch(() => null)
    ]);

    res.json({
      success: true,
      metrics: {
        contentTotal: contentCount,
        videoJobs: videoCounts,
        publishing: publishCounts,
        realJobsDiscovered: realJobsCount,
        legacySimulatedJobs: legacyJobsCount,
        realInterviews: realInterviewsCount,
        unreadNotifications: unreadNotifs,
        youtube: ytStats ? {
          title: ytStats.title,
          subscribers: ytStats.subscribers,
          views: ytStats.views,
          videoCount: ytStats.videoCount
        } : null
      }
    });
  } catch (err) {
    next(err);
  }
});

router.get('/logs', async (req, res, next) => {
  try {
    const type = req.query.type === 'error' ? 'error' : 'activity';
    const filter = req.query.category ? { category: req.query.category } : {};
    const Model = type === 'error' ? ErrorLog : ActivityLog;
    const logs = await Model.find(filter).sort({ createdAt: -1 }).limit(100).lean();
    res.json({ success: true, type, logs });
  } catch (err) {
    next(err);
  }
});

router.get('/notifications', async (_req, res, next) => {
  try {
    const items = await Notification.find().sort({ createdAt: -1 }).limit(50).lean();
    res.json({ success: true, items });
  } catch (err) {
    next(err);
  }
});

router.post('/notifications/:id/read', async (req, res, next) => {
  try {
    await Notification.findByIdAndUpdate(req.params.id, { $set: { read: true } });
    res.json({ success: true });
  } catch (err) {
    next(err);
  }
});

router.post('/notifications/read-all', async (_req, res, next) => {
  try {
    await Notification.updateMany({ read: false }, { $set: { read: true } });
    res.json({ success: true });
  } catch (err) {
    next(err);
  }
});

module.exports = router;
