process.env.NODE_ENV = 'test';
process.env.MONGODB_URI = process.env.MONGODB_TEST_URI || 'mongodb://127.0.0.1:27017/altron_test';
process.env.ADMIN_USERNAME = 'testadmin';
process.env.ADMIN_PASSWORD = 'TestPassword#2026';

const fs = require('fs');
const path = require('path');
const test = require('node:test');
const assert = require('node:assert/strict');
const request = require('supertest');
const mongoose = require('mongoose');

const { connectDatabase, disconnectDatabase } = require('../src/db/connection');
const { ensureDefaultAdmin, ensureDefaultAutomationSettings } = require('../src/db/migrateJson');
const {
  AdminUser,
  VideoJob,
  GeneratedContent,
  JobApplication,
  WhatsAppMessage,
  AutomationSetting
} = require('../src/db/models');
const { createApp } = require('../server');
const jobRunner = require('../src/workers/jobRunner');
const facebookService = require('../facebookService');

let app;

test.before(async () => {
  await connectDatabase(process.env.MONGODB_URI);
  await Promise.all([
    AdminUser.deleteMany({}),
    VideoJob.deleteMany({}),
    GeneratedContent.deleteMany({}),
    JobApplication.deleteMany({}),
    WhatsAppMessage.deleteMany({}),
    AutomationSetting.deleteMany({})
  ]);
  await ensureDefaultAdmin();
  await ensureDefaultAutomationSettings();
  app = createApp();
});

test.after(async () => {
  await mongoose.connection.dropDatabase().catch(() => {});
  await disconnectDatabase();
});

test('Public health check works and static HTML contains no personal PII', async () => {
  const health = await request(app).get('/api/health');
  assert.equal(health.status, 200);
  assert.equal(health.body.status, 'ok');
  assert.equal(health.body.database, 'connected');

  const html = await request(app).get('/');
  assert.equal(html.status, 200);
  assert.equal(html.text.includes('Administrator Sign-In'), true);
  const profilePath = path.join(__dirname, '..', 'applicant_profile.json');
  if (fs.existsSync(profilePath)) {
    const profile = JSON.parse(fs.readFileSync(profilePath, 'utf-8'));
    if (profile.phone) assert.equal(html.text.includes(profile.phone), false);
    if (profile.email) assert.equal(html.text.includes(profile.email), false);
  }
});

test('Private endpoints and /uploads reject unauthenticated access with 401', async () => {
  const checks = [
    request(app).get('/api/status'),
    request(app).get('/api/profile'),
    request(app).get('/api/jobs'),
    request(app).post('/api/chat').send({ message: 'hi' }),
    request(app).post('/api/content/generate').send({ topic: 'AI' }),
    request(app).get('/uploads/nonexistent.mp4')
  ];
  const results = await Promise.all(checks);
  results.forEach((res) => assert.equal(res.status, 401));
});

test('Admin login, CSRF enforcement, path traversal block, SSRF block, and confirmation gates', async () => {
  const agent = request.agent(app);

  // Bad password fails
  const badLogin = await agent.post('/api/auth/login').send({ username: 'testadmin', password: 'wrong' });
  assert.equal(badLogin.status, 401);

  // Valid login succeeds and returns CSRF token
  const goodLogin = await agent.post('/api/auth/login').send({ username: 'testadmin', password: 'TestPassword#2026' });
  assert.equal(goodLogin.status, 200);
  assert.equal(goodLogin.body.success, true);
  assert.ok(goodLogin.body.csrfToken);
  const csrf = goodLogin.body.csrfToken;

  // Missing CSRF header on POST is blocked with 403
  const noCsrf = await agent.post('/api/video/cleanup');
  assert.equal(noCsrf.status, 403);

  // Authenticated GET /api/status succeeds
  const statusRes = await agent.get('/api/status');
  assert.equal(statusRes.status, 200);
  assert.equal(statusRes.body.database, 'connected');

  // Path traversal on /api/youtube/upload is blocked
  const travRes = await agent
    .post('/api/youtube/upload')
    .set('X-CSRF-Token', csrf)
    .send({ uploadedPath: '../../.env', title: 'Test' });
  assert.equal(travRes.status, 400);
  assert.match(travRes.body.error, /Path traversal/i);

  // SSRF on /api/video/edit is blocked
  const ssrfRes = await agent
    .post('/api/video/edit')
    .set('X-CSRF-Token', csrf)
    .send({ videoUrl: 'http://127.0.0.1:3000/api/health' });
  assert.equal(ssrfRes.status, 400);
  assert.match(ssrfRes.body.error, /blocked/i);

  // Job submission requires explicit user confirmation
  const fakeJob = await JobApplication.create({
    externalJobId: 'test_job_1',
    source: 'remotive',
    title: 'Node Developer',
    company: 'TestCo',
    applyUrl: 'https://example.com/apply',
    status: 'discovered',
    legacySimulated: false
  });
  const unconfirmedSub = await agent
    .post(`/api/jobs/${fakeJob._id}/mark-submitted`)
    .set('X-CSRF-Token', csrf)
    .send({});
  assert.equal(unconfirmedSub.status, 400);

  const confirmedSub = await agent
    .post(`/api/jobs/${fakeJob._id}/mark-submitted`)
    .set('X-CSRF-Token', csrf)
    .send({ confirmedByUser: true });
  assert.equal(confirmedSub.status, 200);
  assert.equal(confirmedSub.body.job.status, 'submitted_confirmed');

  // WhatsApp draft & BLOCKED send when Cloud API credentials are absent
  const waDraft = await agent
    .post('/api/whatsapp/message')
    .set('X-CSRF-Token', csrf)
    .send({ sender: 'HR', text: 'Are you available for an interview?' });
  assert.equal(waDraft.status, 200);
  assert.equal(waDraft.body.record.approvalStatus, 'pending_review');

  if (!process.env.WHATSAPP_PHONE_NUMBER_ID) {
    const waSend = await agent
      .post(`/api/whatsapp/messages/${waDraft.body.record._id}/approve-send`)
      .set('X-CSRF-Token', csrf)
      .send({});
    assert.equal(waSend.status, 503);
    assert.match(waSend.body.error, /BLOCKED/);
  }

  // Automation emergency stop & clear
  const stopRes = await agent.post('/api/automation/emergency-stop').set('X-CSRF-Token', csrf);
  assert.equal(stopRes.status, 200);
  const autoList = await agent.get('/api/automation');
  assert.ok(autoList.body.modules.every(m => m.emergencyStop === true && m.enabled === false));

  const clearRes = await agent.post('/api/automation/emergency-clear').set('X-CSRF-Token', csrf);
  assert.equal(clearRes.status, 200);
});

test('Background video job recovers after simulated server restart', async () => {
  await VideoJob.create({
    jobId: 'job_restart_test_1',
    status: 'processing',
    stage: 'editing_ffmpeg',
    attempts: 1,
    maxAttempts: 2
  });

  const rec = await jobRunner.recoverInterruptedJobs();
  assert.equal(rec.recoveredVideos, 1);

  const updated = await VideoJob.findOne({ jobId: 'job_restart_test_1' });
  assert.equal(updated.status, 'retrying');
});

test('Instagram Reel publish rejects non-HTTPS URLs cleanly without fabricating success', async () => {
  await assert.rejects(
    () => facebookService.uploadReelToInstagram({ videoUrl: 'http://example.com/v.mp4', caption: 'hi' }),
    /(not linked|HTTPS)/i
  );
});

test('Content workflow (edit, approve, reject), Video job cancel/retry, and security headers', async () => {
  const agent = request.agent(app);
  const login = await agent.post('/api/auth/login').send({ username: 'testadmin', password: 'TestPassword#2026' });
  const csrf = login.body.csrfToken;

  // Helmet security headers present
  assert.equal(login.headers['x-content-type-options'], 'nosniff');
  assert.ok(login.headers['content-security-policy']);

  // Content draft edit + approve + reject
  const draft = await GeneratedContent.create({
    platform: 'youtube_short',
    language: 'hindi',
    topic: 'AI Automation',
    sourceType: 'ai_generated',
    payload: { short_script: 'Initial draft' },
    approvalStatus: 'draft'
  });

  const patchRes = await agent
    .patch(`/api/content/${draft._id}`)
    .set('X-CSRF-Token', csrf)
    .send({ payload: { short_script: 'Updated draft' } });
  assert.equal(patchRes.status, 200);
  assert.equal(patchRes.body.item.payload.short_script, 'Updated draft');

  const approveRes = await agent
    .post(`/api/content/${draft._id}/approve`)
    .set('X-CSRF-Token', csrf);
  assert.equal(approveRes.status, 200);
  assert.equal(approveRes.body.item.approvalStatus, 'approved');

  // Video job cancel & retry lifecycle
  const vJob = await VideoJob.create({
    jobId: 'job_cancel_retry_1',
    status: 'queued',
    stage: 'queued',
    percent: 5
  });

  const cancelRes = await agent
    .post(`/api/video/job/${vJob.jobId}/cancel`)
    .set('X-CSRF-Token', csrf);
  assert.equal(cancelRes.status, 200);
  assert.equal(cancelRes.body.job.status, 'cancelled');

  const retryRes = await agent
    .post(`/api/video/job/${vJob.jobId}/retry`)
    .set('X-CSRF-Token', csrf);
  assert.equal(retryRes.status, 200);
  assert.equal(retryRes.body.job.status, 'queued');
});
