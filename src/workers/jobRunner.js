const fs = require('fs');
const path = require('path');
const crypto = require('crypto');
const { env } = require('../config/env');
const {
  VideoJob,
  PublishingHistory,
  AutomationSetting,
  Notification
} = require('../db/models');
const { isDatabaseConnected } = require('../db/connection');
const { safeDownloadVideoToFile } = require('../utils/urlValidator');
const { assertValidUploadedMedia } = require('../utils/pathGuard');
const videoEditorService = require('../../videoEditorService');
const hindiDubbingService = require('../../hindiDubbingService');
const youtubeService = require('../../youtubeService');
const facebookService = require('../../facebookService');
const contentService = require('../services/contentService');
const jobService = require('../services/jobService');
const logger = require('../utils/logger');

let workerTimer = null;
let automationTimer = null;
let isProcessingVideo = false;
let isProcessingPublish = false;
const activeModuleRuns = new Set();

async function appendJobLog(jobId, text) {
  await VideoJob.updateOne(
    { jobId },
    { $push: { logs: { $each: [{ timestamp: new Date(), text }], $slice: -40 } } }
  ).catch(() => {});
}

async function recoverInterruptedJobs() {
  if (!isDatabaseConnected()) return { recoveredVideos: 0, recoveredPublishes: 0 };

  // Re-queue interrupted processing jobs up to retry limit; mark exceeded ones failed
  const interruptedVideos = await VideoJob.find({ status: 'processing' });
  let recoveredVideos = 0;
  for (const job of interruptedVideos) {
    if (job.attempts < job.maxAttempts) {
      job.status = 'retrying';
      job.stage = 'retrying';
      job.message = 'Server restarted during processing; queued for automatic retry.';
      job.logs.push({ timestamp: new Date(), text: 'Recovered after server restart -> retrying.' });
      await job.save();
      recoveredVideos++;
    } else {
      job.status = 'failed';
      job.stage = 'failed';
      job.error = 'Server restarted and maximum retry attempts were reached.';
      await job.save();
    }
  }

  const interruptedPublishes = await PublishingHistory.find({ status: 'processing' });
  let recoveredPublishes = 0;
  for (const pub of interruptedPublishes) {
    if (pub.attempts < pub.maxAttempts) {
      pub.status = 'retrying';
      pub.error = 'Interrupted by restart; queued for retry.';
      await pub.save();
      recoveredPublishes++;
    } else {
      pub.status = 'failed';
      pub.error = 'Interrupted by restart; retry limit exceeded.';
      await pub.save();
    }
  }

  if (recoveredVideos > 0 || recoveredPublishes > 0) {
    logger.info('WORKER', 'Recovered interrupted background jobs after restart', { recoveredVideos, recoveredPublishes });
  }
  return { recoveredVideos, recoveredPublishes };
}

async function processNextVideoJob() {
  if (isProcessingVideo || !isDatabaseConnected()) return null;

  const job = await VideoJob.findOneAndUpdate(
    { status: { $in: ['queued', 'retrying'] } },
    {
      $set: { status: 'processing', stage: 'preparing', startedAt: new Date() },
      $inc: { attempts: 1 }
    },
    { sort: { createdAt: 1 }, returnDocument: 'after' }
  );

  if (!job) return null;
  isProcessingVideo = true;
  let downloadedTempPath = '';

  const updateProgress = async (patch) => {
    const cur = await VideoJob.findOne({ jobId: job.jobId });
    if (!cur || cur.status === 'cancelled') return;
    Object.assign(cur, patch);
    await cur.save();
  };

  try {
    await appendJobLog(job.jobId, `Attempt ${job.attempts} started.`);
    let inputPath = job.inputPath;

    if (!inputPath && job.sourceUrl) {
      const cleanUrl = job.sourceUrl.trim();
      if (/(youtube\.com|youtu\.be|instagram\.com|facebook\.com|fb\.watch)/i.test(cleanUrl)) {
        await updateProgress({ stage: 'downloading', percent: 10, message: 'Downloading video via yt-dlp...' });
        inputPath = await videoEditorService.downloadVideoWithYtDlp(cleanUrl, env.uploadDir, {
          startTime: Number(job.options?.startTime) || 0,
          duration: Number(job.options?.duration) || 0
        });
        downloadedTempPath = inputPath;
      } else {
        await updateProgress({ stage: 'downloading', percent: 10, message: 'Validating & streaming remote video...' });
        const dest = path.join(env.uploadDir, `url_${Date.now()}_${crypto.randomBytes(3).toString('hex')}.mp4`);
        await safeDownloadVideoToFile(cleanUrl, dest, { maxBytes: 450 * 1024 * 1024, timeoutMs: 120000 });
        inputPath = dest;
        downloadedTempPath = dest;
      }
      await updateProgress({ inputPath });
    }

    // Check cancellation before expensive probe/dub/encode
    const checkCancel = await VideoJob.findOne({ jobId: job.jobId });
    if (!checkCancel || checkCancel.status === 'cancelled') {
      throw new Error('Job cancelled by user.');
    }

    assertValidUploadedMedia(inputPath, ['video/']);
    const mediaInfo = await videoEditorService.probeMedia(inputPath);

    let customAudioPath = job.customAudioPath || '';
    let dubbedScript = '';
    let dubbingWarning = '';

    const hindiScriptText = job.options?.hindiScriptText || '';
    const hindiVoice = job.options?.hindiVoice || 'hi-IN-MadhurNeural';
    const autoTranslateHindi = Boolean(job.options?.autoTranslateHindi);

    if (!customAudioPath && hindiScriptText.trim()) {
      try {
        await updateProgress({ stage: 'generating_voice', percent: 30, message: 'Generating Hindi AI Voiceover...' });
        dubbedScript = hindiScriptText.trim();
        const dubAudio = await hindiDubbingService.generateHindiVoice(dubbedScript, hindiVoice);
        customAudioPath = dubAudio.filePath;
      } catch (dubErr) {
        dubbingWarning = `Hindi TTS failed (${dubErr.message}); edited with original/muted audio.`;
      }
    } else if (!customAudioPath && autoTranslateHindi) {
      try {
        await updateProgress({ stage: 'translating_hindi', percent: 25, message: 'Translating audio to Hindi script (Gemini)...' });
        dubbedScript = await hindiDubbingService.translateVideoAudioToHindiScript(inputPath);
        await updateProgress({ stage: 'generating_voice', percent: 40, message: 'Generating AI Voice (Edge-TTS)...' });
        const dubAudio = await hindiDubbingService.generateHindiVoice(dubbedScript, hindiVoice);
        customAudioPath = dubAudio.filePath;
      } catch (dubErr) {
        dubbingWarning = `Auto Hindi dub skipped (${dubErr.message}); edited without dubbing.`;
      }
    }

    await updateProgress({ stage: 'editing_ffmpeg', percent: 45, message: 'Editing video with FFmpeg...' });
    let lastLoggedPct = 45;
    const edited = await videoEditorService.processVideo({
      jobId: job.jobId,
      inputPath,
      customAudioPath,
      muteAudio: Boolean(job.options?.muteAudio),
      hasSourceAudio: mediaInfo.hasAudio,
      convertToVertical: job.options?.convertToVertical !== false,
      cropSquare: Boolean(job.options?.cropSquare),
      startTime: Number(job.options?.startTime) || 0,
      duration: Number(job.options?.duration) || 0,
      speed: Number(job.options?.speed) || 1.0,
      overlayText: job.options?.overlayText || '',
      subtitleText: job.options?.subtitleText || '',
      onProgress: (pct) => {
        const mapped = 45 + Math.round((pct / 100) * 54);
        if (mapped - lastLoggedPct >= 10) {
          lastLoggedPct = mapped;
          updateProgress({ stage: 'editing_ffmpeg', percent: mapped, message: `Editing video with FFmpeg (${pct}%)...` }).catch(() => {});
        }
      }
    });

    const finalCheck = await VideoJob.findOne({ jobId: job.jobId });
    if (finalCheck && finalCheck.status === 'cancelled') {
      try { if (fs.existsSync(edited.filePath)) fs.unlinkSync(edited.filePath); } catch {}
      return null;
    }

    await VideoJob.updateOne(
      { jobId: job.jobId },
      {
        $set: {
          status: 'completed',
          stage: 'completed',
          percent: 100,
          message: 'Video editing complete!',
          output: edited,
          dubbedScript,
          dubbingWarning,
          completedAt: new Date()
        }
      }
    );
    await appendJobLog(job.jobId, `Completed output: ${edited.fileName}`);
    await Notification.create({
      type: 'success',
      category: 'VIDEO',
      title: 'Video Ready',
      message: `Edited video ${edited.fileName} finished processing.`,
      actionView: 'video-studio'
    });
    logger.info('VIDEO', 'Video job completed', { jobId: job.jobId, file: edited.fileName });
    return edited;
  } catch (err) {
    const cur = await VideoJob.findOne({ jobId: job.jobId });
    if (cur && cur.status === 'cancelled') {
      logger.info('VIDEO', 'Video job cancelled cleanly', { jobId: job.jobId });
      return null;
    }
    const willRetry = cur && cur.attempts < cur.maxAttempts && !String(err.message).includes('SSRF') && !String(err.message).includes('Invalid');
    await VideoJob.updateOne(
      { jobId: job.jobId },
      {
        $set: {
          status: willRetry ? 'retrying' : 'failed',
          stage: willRetry ? 'retrying' : 'failed',
          error: err.message,
          message: willRetry ? `Retrying after error: ${err.message}` : `Failed: ${err.message}`
        }
      }
    );
    await appendJobLog(job.jobId, `Error: ${err.message}`);
    if (!willRetry) {
      await Notification.create({
        type: 'error',
        category: 'VIDEO',
        title: 'Video Processing Failed',
        message: `${job.jobId}: ${err.message}`,
        actionView: 'video-studio'
      }).catch(() => {});
    }
    logger.error('VIDEO', 'Video job failed', { jobId: job.jobId, error: err });
    return null;
  } finally {
    // Clean temporary remote-downloaded source file after processing
    if (downloadedTempPath && fs.existsSync(downloadedTempPath)) {
      try { fs.unlinkSync(downloadedTempPath); } catch {}
    }
    isProcessingVideo = false;
  }
}

async function processNextPublishJob() {
  if (isProcessingPublish || !isDatabaseConnected()) return null;

  const pub = await PublishingHistory.findOneAndUpdate(
    { status: { $in: ['queued', 'retrying'] }, $or: [{ scheduledFor: null }, { scheduledFor: { $lte: new Date() } }] },
    { $set: { status: 'processing' }, $inc: { attempts: 1 } },
    { sort: { createdAt: 1 }, returnDocument: 'after' }
  );

  if (!pub) return null;
  isProcessingPublish = true;

  try {
    let result;
    if (pub.platform === 'youtube') {
      result = await youtubeService.uploadVideo({
        filePath: pub.mediaPath,
        title: pub.title || 'Altron Video #Shorts',
        description: pub.caption || '',
        privacyStatus: pub.privacyStatus || 'private',
        isShort: true
      });
      pub.externalId = result.videoId;
      pub.externalUrl = result.url;
    } else if (pub.platform === 'facebook') {
      if (pub.mediaPath) {
        result = await facebookService.uploadVideoToPage({
          filePath: pub.mediaPath,
          title: pub.title || 'Altron Video',
          description: pub.caption || ''
        });
        pub.externalId = result.videoId;
        pub.externalUrl = result.url;
      } else {
        result = await facebookService.publishTextToPage({ message: `${pub.title ? pub.title + '\n\n' : ''}${pub.caption}` });
        pub.externalId = result.postId;
        pub.externalUrl = result.url;
      }
    } else if (pub.platform === 'instagram') {
      result = await facebookService.uploadReelToInstagram({
        videoUrl: pub.mediaUrl,
        caption: pub.caption || pub.title || ''
      });
      pub.externalId = result.mediaId;
      pub.externalUrl = result.url || '';
    }

    pub.status = 'published';
    pub.publishedAt = new Date();
    pub.error = '';
    await pub.save();

    await Notification.create({
      type: 'success',
      category: 'SOCIAL',
      title: `Published to ${pub.platform}`,
      message: `${pub.title || 'Post'} published (${pub.externalId}).`,
      actionView: 'social-manager'
    });
    logger.info('SOCIAL', 'Background publish succeeded', { id: pub._id.toString(), platform: pub.platform, externalId: pub.externalId });
    return pub;
  } catch (err) {
    const canRetry = pub.attempts < pub.maxAttempts;
    pub.status = canRetry ? 'retrying' : 'failed';
    pub.error = err.message;
    await pub.save();
    if (!canRetry) {
      await Notification.create({
        type: 'error',
        category: 'SOCIAL',
        title: `${pub.platform} Publish Failed`,
        message: err.message,
        actionView: 'social-manager'
      }).catch(() => {});
    }
    logger.error('SOCIAL', 'Background publish failed', { id: pub._id.toString(), platform: pub.platform, error: err });
    return null;
  } finally {
    isProcessingPublish = false;
  }
}

async function runAutomationModule(moduleKey) {
  if (activeModuleRuns.has(moduleKey)) {
    throw new Error(`Module "${moduleKey}" is already running.`);
  }
  const setting = await AutomationSetting.findOne({ moduleKey });
  if (!setting) throw new Error(`Unknown automation module: ${moduleKey}`);
  if (setting.emergencyStop) throw new Error('Emergency Stop is active. Clear Emergency Stop before running modules.');

  activeModuleRuns.add(moduleKey);
  const startedAt = new Date();
  setting.lastStatus = 'running';
  await setting.save();

  let summary = '';
  try {
    if (moduleKey === 'content') {
      const res = await contentService.generateContent({
        platform: 'multi',
        language: 'hinglish',
        topic: 'Daily AI Updates & Digital Marketing Workflows'
      });
      summary = `Generated ${res.sourceType} draft (${res.record._id}). Awaiting approval.`;
    } else if (moduleKey === 'jobs') {
      const res = await jobService.discoverJobs({});
      summary = `Discovered ${res.count} real jobs (${res.sourceErrors.length} feed warnings). Awaiting approval.`;
    } else if (moduleKey === 'youtube_sync') {
      const stats = await youtubeService.getChannelStats();
      summary = `Synced YouTube: ${stats.subscribers} subs, ${stats.views} views, ${stats.videoCount} videos.`;
    } else if (moduleKey === 'whatsapp_check') {
      summary = 'WhatsApp webhook listener is passive-event driven (Cloud API ready).';
    } else if (moduleKey === 'media_cleanup') {
      const removed = videoEditorService.cleanupTempFiles(env.mediaRetentionHours);
      summary = `Cleaned ${removed.length} expired/orphaned temporary files.`;
    }

    const finishedAt = new Date();
    setting.lastRunAt = finishedAt;
    setting.nextRunAt = new Date(finishedAt.getTime() + setting.intervalMinutes * 60 * 1000);
    setting.lastStatus = 'success';
    setting.lastError = '';
    setting.runHistory = [
      { startedAt, finishedAt, status: 'success', summary, error: '' },
      ...(setting.runHistory || []).slice(0, 19)
    ];
    await setting.save();
    return { moduleKey, status: 'success', summary };
  } catch (err) {
    const finishedAt = new Date();
    setting.lastRunAt = finishedAt;
    setting.nextRunAt = new Date(finishedAt.getTime() + setting.intervalMinutes * 60 * 1000);
    setting.lastStatus = 'failed';
    setting.lastError = err.message;
    setting.runHistory = [
      { startedAt, finishedAt, status: 'failed', summary: '', error: err.message },
      ...(setting.runHistory || []).slice(0, 19)
    ];
    await setting.save();
    await Notification.create({
      type: 'error',
      category: 'AUTOMATION',
      title: `Automation "${setting.label}" Failed`,
      message: err.message,
      actionView: 'automation'
    }).catch(() => {});
    throw err;
  } finally {
    activeModuleRuns.delete(moduleKey);
  }
}

async function checkScheduledAutomations() {
  if (!isDatabaseConnected()) return;
  const due = await AutomationSetting.find({
    enabled: true,
    paused: false,
    emergencyStop: false,
    $or: [{ nextRunAt: null }, { nextRunAt: { $lte: new Date() } }]
  });
  for (const mod of due) {
    runAutomationModule(mod.moduleKey).catch((err) => {
      logger.error('AUTOMATION', `Scheduled run failed for ${mod.moduleKey}`, { error: err });
    });
  }
}

async function startWorkers() {
  if (env.isTest) return;
  await recoverInterruptedJobs();
  if (!workerTimer) {
    workerTimer = setInterval(() => {
      processNextVideoJob().catch(() => {});
      processNextPublishJob().catch(() => {});
    }, 2500);
    workerTimer.unref?.();
  }
  if (!automationTimer) {
    automationTimer = setInterval(() => {
      checkScheduledAutomations().catch(() => {});
    }, 60000);
    automationTimer.unref?.();
  }
  logger.info('WORKER', 'Background video, publish, and automation workers started.');
}

function stopWorkers() {
  if (workerTimer) clearInterval(workerTimer);
  if (automationTimer) clearInterval(automationTimer);
  workerTimer = null;
  automationTimer = null;
}

module.exports = {
  recoverInterruptedJobs,
  processNextVideoJob,
  processNextPublishJob,
  runAutomationModule,
  checkScheduledAutomations,
  startWorkers,
  stopWorkers
};
