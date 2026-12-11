const express = require('express');
const { JobApplication, InterviewRecord, WhatsAppMessage } = require('../db/models');
const { requireAuth } = require('../middleware/auth');
const jobService = require('../services/jobService');
const whatsappService = require('../services/whatsappService');
const calendarGmailService = require('../services/calendarGmailService');

const router = express.Router();

// Public WhatsApp Cloud API webhook verification & receiver
router.get('/whatsapp/webhook', (req, res) => {
  const result = whatsappService.verifyWebhookChallenge(
    req.query['hub.mode'],
    req.query['hub.verify_token'],
    req.query['hub.challenge']
  );
  if (!result.ok) return res.status(result.status).send(result.error);
  return res.status(200).send(result.challenge);
});

router.post('/whatsapp/webhook', async (req, res, next) => {
  try {
    const raw = req.rawBody || Buffer.from(JSON.stringify(req.body || {}));
    if (!whatsappService.verifyWebhookSignature(raw, req.get('x-hub-signature-256'))) {
      return res.status(401).json({ success: false, error: 'Invalid webhook signature.' });
    }
    const processed = await whatsappService.processWebhookPayload(req.body);
    res.status(200).json({ success: true, processedCount: processed.length });
  } catch (err) {
    next(err);
  }
});

// --- Profile (Auth-protected) ---
router.get('/profile', (_req, res) => {
  res.json(jobService.loadApplicantProfile());
});

// --- Real Career / Job Assistant ---
router.get('/jobs', async (req, res, next) => {
  try {
    const filter = {};
    if (req.query.realOnly === 'true') filter.legacySimulated = { $ne: true };
    if (req.query.status) filter.status = req.query.status;
    const jobs = await JobApplication.find(filter).sort({ createdAt: -1, matchScore: -1 }).limit(100).lean();
    res.json({ success: true, jobs });
  } catch (err) {
    next(err);
  }
});

router.post('/jobs/discover', async (req, res, next) => {
  try {
    const { query, location } = req.body || {};
    const result = await jobService.discoverJobs({ query, location });
    res.json({ success: true, ...result });
  } catch (err) {
    next(err);
  }
});

// Backward-compatible route: runs real job discovery instead of faking submissions
router.post('/jobs/apply', async (req, res, next) => {
  try {
    const result = await jobService.discoverJobs({ query: req.body?.query || '' });
    res.json({
      success: true,
      mode: 'discovery_and_approval_required',
      message: 'Real jobs discovered and matched. Review & approve before submitting via official apply links.',
      ...result
    });
  } catch (err) {
    next(err);
  }
});

router.post('/jobs/:id/cover-letter', async (req, res) => {
  try {
    const result = await jobService.generateCoverLetterForJob(req.params.id);
    res.json({ success: true, ...result });
  } catch (err) {
    res.status(400).json({ success: false, error: err.message });
  }
});

router.post('/jobs/:id/approve', async (req, res, next) => {
  try {
    const job = await JobApplication.findByIdAndUpdate(
      req.params.id,
      { $set: { status: 'approved' } },
      { returnDocument: 'after' }
    );
    if (!job) return res.status(404).json({ success: false, error: 'Job not found.' });
    res.json({ success: true, job });
  } catch (err) {
    next(err);
  }
});

router.post('/jobs/:id/mark-submitted', async (req, res, next) => {
  try {
    const { confirmedByUser } = req.body || {};
    if (!confirmedByUser) {
      return res.status(400).json({ success: false, error: 'Explicit user confirmation is required to mark an application submitted.' });
    }
    const job = await JobApplication.findByIdAndUpdate(
      req.params.id,
      { $set: { status: 'submitted_confirmed', appliedAt: new Date() } },
      { returnDocument: 'after' }
    );
    if (!job) return res.status(404).json({ success: false, error: 'Job not found.' });
    res.json({ success: true, job });
  } catch (err) {
    next(err);
  }
});

router.post('/jobs/:id/reject', async (req, res, next) => {
  try {
    const job = await JobApplication.findByIdAndUpdate(
      req.params.id,
      { $set: { status: 'rejected' } },
      { returnDocument: 'after' }
    );
    if (!job) return res.status(404).json({ success: false, error: 'Job not found.' });
    res.json({ success: true, job });
  } catch (err) {
    next(err);
  }
});

// --- WhatsApp Assistant ---
router.get('/whatsapp/status', (_req, res) => {
  res.json({
    success: true,
    configured: whatsappService.isConfigured()
  });
});

router.get('/whatsapp/messages', async (_req, res, next) => {
  try {
    const messages = await WhatsAppMessage.find().sort({ createdAt: -1 }).limit(50).lean();
    res.json({ success: true, configured: whatsappService.isConfigured(), messages });
  } catch (err) {
    next(err);
  }
});

router.post('/whatsapp/message', async (req, res, next) => {
  try {
    const { sender, senderNumber, text } = req.body || {};
    if (!text || !String(text).trim()) {
      return res.status(400).json({ success: false, error: 'Message text is required.' });
    }
    const aiSuggestedReply = await whatsappService.draftAiReply(sender || 'Recruiter', text);
    const msg = await WhatsAppMessage.create({
      senderNumber: senderNumber || 'manual_draft',
      senderName: sender || 'Recruiter',
      direction: 'inbound',
      body: String(text).trim(),
      aiSuggestedReply,
      approvalStatus: 'pending_review',
      deliveryStatus: 'draft_only'
    });
    res.json({
      success: true,
      message: 'Drafted AI reply for your approval (not sent or booked in calendar automatically).',
      record: msg
    });
  } catch (err) {
    next(err);
  }
});

router.post('/whatsapp/messages/:id/approve-send', async (req, res) => {
  try {
    const sent = await whatsappService.sendApprovedReply(req.params.id, req.body?.replyText);
    res.json({ success: true, sent });
  } catch (err) {
    const status = String(err.message).startsWith('BLOCKED:') ? 503 : 400;
    res.status(status).json({ success: false, error: err.message });
  }
});

// --- Google Calendar & Gmail ---
router.get('/calendar/status', async (_req, res, next) => {
  try {
    const status = await calendarGmailService.getScopeStatus();
    res.json({ success: true, ...status });
  } catch (err) {
    next(err);
  }
});

router.get('/calendar/events', async (req, res) => {
  try {
    const [googleCal, dbRecords] = await Promise.all([
      calendarGmailService.listUpcomingCalendarEvents().catch(e => ({ connected: false, error: e.message, events: [] })),
      InterviewRecord.find(req.query.realOnly === 'true' ? { legacySimulated: { $ne: true } } : {}).sort({ createdAt: -1 }).limit(50).lean()
    ]);
    res.json({ success: true, googleCalendar: googleCal, records: dbRecords });
  } catch (err) {
    res.status(400).json({ success: false, error: err.message });
  }
});

router.post('/calendar/events', async (req, res) => {
  try {
    const { title, startIso, endIso, attendeeEmail, recruiterName, notes } = req.body || {};
    if (!title || !startIso) {
      return res.status(400).json({ success: false, error: 'Title and startIso are required.' });
    }
    const record = await calendarGmailService.createCalendarInterview({
      title,
      startIso,
      endIso,
      attendeeEmail,
      recruiterName,
      notes
    });
    res.status(201).json({ success: true, record });
  } catch (err) {
    res.status(400).json({ success: false, error: err.message });
  }
});

router.delete('/calendar/events/:id', async (req, res) => {
  try {
    const record = await calendarGmailService.cancelCalendarInterview(req.params.id);
    res.json({ success: true, record });
  } catch (err) {
    res.status(400).json({ success: false, error: err.message });
  }
});

router.get('/gmail/recent', async (_req, res) => {
  try {
    const data = await calendarGmailService.listRecentEmails(8);
    res.json({ success: true, ...data });
  } catch (err) {
    res.status(400).json({ success: false, error: err.message });
  }
});

module.exports = router;
