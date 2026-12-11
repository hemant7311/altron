const fs = require('fs');
const path = require('path');
const crypto = require('crypto');
const bcrypt = require('bcryptjs');
const { env } = require('../config/env');
const logger = require('../utils/logger');
const {
  AdminUser,
  GeneratedContent,
  JobApplication,
  InterviewRecord,
  PublishingHistory,
  AutomationSetting,
  ConnectedAccount
} = require('./models');
const { encryptJson } = require('../utils/crypto');

function readJsonSafe(filePath) {
  try {
    if (!fs.existsSync(filePath)) return [];
    const raw = fs.readFileSync(filePath, 'utf-8');
    const parsed = JSON.parse(raw);
    return Array.isArray(parsed) ? parsed : [];
  } catch {
    return [];
  }
}

async function ensureDefaultAdmin() {
  const existing = await AdminUser.findOne({ username: env.adminUsername.toLowerCase() });
  if (existing) return { created: false, username: existing.username };

  // In non-prod if ADMIN_PASSWORD is not explicitly set, generate a random one-time bootstrap password
  const generatedRandom = !env.isProd ? crypto.randomBytes(12).toString('base64url') : '';
  const initialPassword = env.adminPassword || generatedRandom;
  if (!initialPassword) {
    throw new Error('ADMIN_PASSWORD must be configured in production before first boot.');
  }

  const passwordHash = await bcrypt.hash(initialPassword, 12);
  await AdminUser.create({
    username: env.adminUsername.toLowerCase(),
    passwordHash,
    displayName: env.ownerName,
    role: 'admin'
  });

  if (!env.adminPassword) {
    const bootFile = path.join(env.rootDir, '.altron.bootstrap.txt');
    try {
      fs.writeFileSync(bootFile, `username=${env.adminUsername.toLowerCase()}\npassword=${initialPassword}\n`, { mode: 0o600 });
    } catch {}
    logger.warn('AUTH', 'Generated one-time bootstrap admin password in local .altron.bootstrap.txt (gitignored). Change it immediately in Settings or .env.');
  } else {
    logger.info('AUTH', 'Initialized admin user account from environment configuration.');
  }
  return { created: true, username: env.adminUsername.toLowerCase() };
}

async function ensureDefaultAutomationSettings() {
  const defaults = [
    { moduleKey: 'content', label: 'Daily AI Content Generation', intervalMinutes: 1440, requireApproval: true },
    { moduleKey: 'jobs', label: 'Permitted Job Discovery & Matching', intervalMinutes: 360, requireApproval: true },
    { moduleKey: 'youtube_sync', label: 'YouTube Channel Metrics Sync', intervalMinutes: 60, requireApproval: false },
    { moduleKey: 'whatsapp_check', label: 'WhatsApp Inbox Check', intervalMinutes: 15, requireApproval: true },
    { moduleKey: 'media_cleanup', label: 'Temporary Media Retention Cleanup', intervalMinutes: 720, requireApproval: false }
  ];

  for (const item of defaults) {
    await AutomationSetting.updateOne(
      { moduleKey: item.moduleKey },
      { $setOnInsert: { ...item, timezone: env.timezone, enabled: false } },
      { upsert: true }
    );
  }
}

async function migrateLegacyJsonData() {
  const stats = { contents: 0, jobs: 0, interviews: 0, queue: 0, youtubeToken: false };

  // 1. Migrate generated_content.json (only if collection is empty)
  if ((await GeneratedContent.countDocuments()) === 0) {
    const list = readJsonSafe(path.join(env.rootDir, 'generated_content.json'));
    if (list.length > 0) {
      const docs = list.slice(0, 200).map((item) => ({
        platform: 'multi',
        language: 'hinglish',
        topic: item.focus_topic || 'Legacy Generated Topic',
        sourceType: 'legacy',
        payload: item,
        approvalStatus: 'draft',
        legacyImported: true
      }));
      await GeneratedContent.insertMany(docs);
      stats.contents = docs.length;
    }
  }

  // 2. Migrate auto_applied_jobs.json (marked explicitly as legacySimulated: true)
  if ((await JobApplication.countDocuments()) === 0) {
    const jobs = readJsonSafe(path.join(env.rootDir, 'auto_applied_jobs.json'));
    if (jobs.length > 0) {
      const docs = jobs.slice(0, 500).map((j, idx) => ({
        externalJobId: j.id || j.job_id || `legacy_${idx}_${Date.now()}`,
        source: String(j.platform || 'legacy').toLowerCase(),
        title: j.role || j.title || 'Unknown Role',
        company: j.company || 'Legacy Record',
        location: 'India / Remote',
        status: 'legacy_simulated',
        legacySimulated: true,
        matchScore: 0
      }));
      await JobApplication.insertMany(docs, { ordered: false }).catch(() => {});
      stats.jobs = docs.length;
    }
  }

  // 3. Migrate scheduled_interviews.json (marked explicitly as legacySimulated: true)
  if ((await InterviewRecord.countDocuments()) === 0) {
    const interviews = readJsonSafe(path.join(env.rootDir, 'scheduled_interviews.json'));
    if (interviews.length > 0) {
      const docs = interviews.slice(0, 200).map((iv, idx) => ({
        eventId: iv.event_id || iv.id || `legacy_evt_${idx}`,
        title: iv.title || 'Legacy Interview Record',
        scheduledSlotText: iv.scheduled_slot || iv.scheduled_time || '',
        status: 'legacy_simulated',
        source: 'legacy',
        legacySimulated: true
      }));
      await InterviewRecord.insertMany(docs);
      stats.interviews = docs.length;
    }
  }

  // 4. Migrate post_distribution_queue.json
  if ((await PublishingHistory.countDocuments()) === 0) {
    const queue = readJsonSafe(path.join(env.rootDir, 'post_distribution_queue.json'));
    if (queue.length > 0) {
      const docs = queue.slice(0, 200).map((p) => ({
        platform: String((p.target_platforms && p.target_platforms[0]) || 'youtube').toLowerCase().includes('facebook')
          ? 'facebook'
          : (String((p.target_platforms && p.target_platforms[0]) || '').toLowerCase().includes('instagram') ? 'instagram' : 'youtube'),
        title: p.title || 'Legacy Post',
        caption: p.caption || '',
        mediaUrl: p.media_url || '',
        status: 'legacy'
      }));
      await PublishingHistory.insertMany(docs);
      stats.queue = docs.length;
    }
  }

  // 5. Migrate youtube_tokens.json encrypted into ConnectedAccount if not already stored
  const ytTokenPath = path.join(env.rootDir, 'youtube_tokens.json');
  if (fs.existsSync(ytTokenPath)) {
    const existingYt = await ConnectedAccount.findOne({ provider: 'youtube' });
    if (!existingYt || !existingYt.encryptedTokens) {
      try {
        const tokens = JSON.parse(fs.readFileSync(ytTokenPath, 'utf-8'));
        await ConnectedAccount.updateOne(
          { provider: 'youtube' },
          {
            $set: {
              accountId: env.youtubeChannelId || '',
              encryptedTokens: encryptJson(tokens),
              status: 'connected',
              expiresAt: tokens.expiry_date ? new Date(tokens.expiry_date) : null
            }
          },
          { upsert: true }
        );
        stats.youtubeToken = true;
      } catch {}
    }
  }

  logger.info('DB', 'Completed initial JSON-to-MongoDB migration check', stats);
  return stats;
}

module.exports = {
  ensureDefaultAdmin,
  ensureDefaultAutomationSettings,
  migrateLegacyJsonData
};
