const mongoose = require('mongoose');

const adminUserSchema = new mongoose.Schema({
  username: { type: String, required: true, unique: true, trim: true, lowercase: true },
  passwordHash: { type: String, required: true },
  displayName: { type: String, default: 'Administrator' },
  role: { type: String, enum: ['admin'], default: 'admin' },
  failedLoginAttempts: { type: Number, default: 0 },
  lockedUntil: { type: Date, default: null },
  lastLoginAt: { type: Date, default: null }
}, { timestamps: true });

const connectedAccountSchema = new mongoose.Schema({
  provider: {
    type: String,
    required: true,
    unique: true,
    enum: ['youtube', 'google_oauth', 'facebook', 'instagram', 'whatsapp']
  },
  accountId: { type: String, default: '' },
  accountName: { type: String, default: '' },
  encryptedTokens: { type: mongoose.Schema.Types.Mixed, default: null },
  metadata: { type: mongoose.Schema.Types.Mixed, default: {} },
  status: { type: String, enum: ['connected', 'expired', 'disconnected', 'error'], default: 'disconnected' },
  expiresAt: { type: Date, default: null }
}, { timestamps: true });

const generatedContentSchema = new mongoose.Schema({
  platform: { type: String, default: 'multi', index: true },
  language: { type: String, default: 'hinglish' },
  category: { type: String, default: 'AI & Digital Marketing' },
  audience: { type: String, default: 'Creators & Marketers' },
  tone: { type: String, default: 'high-energy' },
  topic: { type: String, required: true },
  sourceType: {
    type: String,
    enum: ['ai_generated', 'cached', 'fallback', 'legacy'],
    default: 'ai_generated',
    index: true
  },
  payload: { type: mongoose.Schema.Types.Mixed, required: true },
  approvalStatus: {
    type: String,
    enum: ['draft', 'approved', 'rejected', 'scheduled', 'published'],
    default: 'draft',
    index: true
  },
  approvedAt: { type: Date, default: null },
  legacyImported: { type: Boolean, default: false }
}, { timestamps: true });

const videoJobSchema = new mongoose.Schema({
  jobId: { type: String, required: true, unique: true, index: true },
  status: {
    type: String,
    enum: ['queued', 'processing', 'completed', 'failed', 'cancelled', 'retrying'],
    default: 'queued',
    index: true
  },
  stage: { type: String, default: 'queued' },
  percent: { type: Number, default: 0, min: 0, max: 100 },
  message: { type: String, default: 'Queued for processing' },
  inputSource: { type: String, enum: ['upload', 'url', 'yt-dlp'], default: 'upload' },
  inputPath: { type: String, default: '' },
  sourceUrl: { type: String, default: '' },
  customAudioPath: { type: String, default: '' },
  options: { type: mongoose.Schema.Types.Mixed, default: {} },
  output: {
    fileName: { type: String, default: '' },
    filePath: { type: String, default: '' },
    publicUrl: { type: String, default: '' }
  },
  dubbedScript: { type: String, default: '' },
  dubbingWarning: { type: String, default: '' },
  attempts: { type: Number, default: 0 },
  maxAttempts: { type: Number, default: 2 },
  error: { type: String, default: '' },
  logs: [{ timestamp: Date, text: String }],
  startedAt: { type: Date, default: null },
  completedAt: { type: Date, default: null }
}, { timestamps: true });

const publishingHistorySchema = new mongoose.Schema({
  platform: { type: String, required: true, enum: ['youtube', 'facebook', 'instagram'], index: true },
  contentId: { type: mongoose.Schema.Types.ObjectId, ref: 'GeneratedContent', default: null },
  videoJobId: { type: String, default: '' },
  title: { type: String, default: '' },
  caption: { type: String, default: '' },
  mediaPath: { type: String, default: '' },
  mediaUrl: { type: String, default: '' },
  privacyStatus: { type: String, default: 'private' },
  status: {
    type: String,
    enum: ['queued', 'processing', 'published', 'failed', 'cancelled', 'retrying', 'pending_review', 'legacy'],
    default: 'pending_review',
    index: true
  },
  externalId: { type: String, default: '' },
  externalUrl: { type: String, default: '' },
  idempotencyKey: { type: String, unique: true, sparse: true },
  attempts: { type: Number, default: 0 },
  maxAttempts: { type: Number, default: 2 },
  error: { type: String, default: '' },
  scheduledFor: { type: Date, default: null },
  publishedAt: { type: Date, default: null }
}, { timestamps: true });

const jobApplicationSchema = new mongoose.Schema({
  externalJobId: { type: String, index: true },
  source: { type: String, default: 'remotive', index: true },
  title: { type: String, required: true },
  company: { type: String, required: true },
  location: { type: String, default: 'Remote' },
  salary: { type: String, default: '' },
  description: { type: String, default: '' },
  applyUrl: { type: String, default: '' },
  matchScore: { type: Number, default: 0, min: 0, max: 100 },
  matchedSkills: [String],
  coverLetter: { type: String, default: '' },
  status: {
    type: String,
    enum: ['discovered', 'draft', 'approved', 'submitted_confirmed', 'rejected', 'legacy_simulated'],
    default: 'discovered',
    index: true
  },
  legacySimulated: { type: Boolean, default: false, index: true },
  appliedAt: { type: Date, default: null }
}, { timestamps: true });

const interviewRecordSchema = new mongoose.Schema({
  eventId: { type: String, required: true, index: true },
  googleEventId: { type: String, default: '' },
  googleCalendarLink: { type: String, default: '' },
  title: { type: String, required: true },
  recruiterName: { type: String, default: '' },
  recruiterContact: { type: String, default: '' },
  scheduledAt: { type: Date, default: null },
  scheduledSlotText: { type: String, default: '' },
  timezone: { type: String, default: 'Asia/Kolkata' },
  status: {
    type: String,
    enum: ['proposed', 'confirmed_google_calendar', 'cancelled', 'legacy_simulated'],
    default: 'proposed',
    index: true
  },
  source: { type: String, enum: ['whatsapp', 'manual', 'google_calendar', 'legacy'], default: 'manual' },
  legacySimulated: { type: Boolean, default: false, index: true },
  notes: { type: String, default: '' }
}, { timestamps: true });

const automationSettingSchema = new mongoose.Schema({
  moduleKey: {
    type: String,
    required: true,
    unique: true,
    enum: ['content', 'jobs', 'youtube_sync', 'whatsapp_check', 'media_cleanup']
  },
  label: { type: String, required: true },
  enabled: { type: Boolean, default: false },
  paused: { type: Boolean, default: false },
  emergencyStop: { type: Boolean, default: false },
  intervalMinutes: { type: Number, default: 60, min: 5, max: 10080 },
  timezone: { type: String, default: 'Asia/Kolkata' },
  requireApproval: { type: Boolean, default: true },
  lastRunAt: { type: Date, default: null },
  nextRunAt: { type: Date, default: null },
  lastStatus: { type: String, enum: ['idle', 'running', 'success', 'failed', 'stopped'], default: 'idle' },
  lastError: { type: String, default: '' },
  runHistory: [{
    startedAt: Date,
    finishedAt: Date,
    status: String,
    summary: String,
    error: String
  }]
}, { timestamps: true });

const notificationSchema = new mongoose.Schema({
  type: { type: String, enum: ['info', 'success', 'warning', 'error'], default: 'info' },
  category: { type: String, default: 'SYSTEM' },
  title: { type: String, required: true },
  message: { type: String, required: true },
  read: { type: Boolean, default: false, index: true },
  actionView: { type: String, default: '' }
}, { timestamps: true });

const activityLogSchema = new mongoose.Schema({
  requestId: { type: String, default: '' },
  category: { type: String, default: 'SYSTEM', index: true },
  level: { type: String, default: 'info' },
  message: { type: String, required: true },
  meta: { type: mongoose.Schema.Types.Mixed, default: {} }
}, { timestamps: true });

const errorLogSchema = new mongoose.Schema({
  requestId: { type: String, default: '' },
  category: { type: String, default: 'SYSTEM', index: true },
  message: { type: String, required: true },
  code: { type: String, default: '' },
  meta: { type: mongoose.Schema.Types.Mixed, default: {} }
}, { timestamps: true });

const whatsappMessageSchema = new mongoose.Schema({
  waMessageId: { type: String, default: '', index: true },
  senderNumber: { type: String, required: true, index: true },
  senderName: { type: String, default: '' },
  direction: { type: String, enum: ['inbound', 'outbound'], required: true },
  body: { type: String, required: true },
  aiSuggestedReply: { type: String, default: '' },
  approvalStatus: {
    type: String,
    enum: ['pending_review', 'approved', 'sent', 'failed', 'ignored', 'opted_out'],
    default: 'pending_review'
  },
  deliveryStatus: { type: String, default: 'received' },
  consentOptOut: { type: Boolean, default: false },
  error: { type: String, default: '' }
}, { timestamps: true });

const voiceConversationSchema = new mongoose.Schema({
  sessionId: { type: String, default: 'default', index: true },
  role: { type: String, enum: ['user', 'assistant'], required: true },
  text: { type: String, required: true },
  toolsUsed: [String],
  actionTaken: { type: String, default: '' }
}, { timestamps: true });

// Index TTL / lookup optimizations
activityLogSchema.index({ createdAt: -1 });
errorLogSchema.index({ createdAt: -1 });
notificationSchema.index({ createdAt: -1 });
videoJobSchema.index({ status: 1, createdAt: 1 });
publishingHistorySchema.index({ status: 1, createdAt: 1 });
jobApplicationSchema.index({ externalJobId: 1, source: 1 }, { unique: true, sparse: true });

module.exports = {
  AdminUser: mongoose.models.AdminUser || mongoose.model('AdminUser', adminUserSchema),
  ConnectedAccount: mongoose.models.ConnectedAccount || mongoose.model('ConnectedAccount', connectedAccountSchema),
  GeneratedContent: mongoose.models.GeneratedContent || mongoose.model('GeneratedContent', generatedContentSchema),
  VideoJob: mongoose.models.VideoJob || mongoose.model('VideoJob', videoJobSchema),
  PublishingHistory: mongoose.models.PublishingHistory || mongoose.model('PublishingHistory', publishingHistorySchema),
  JobApplication: mongoose.models.JobApplication || mongoose.model('JobApplication', jobApplicationSchema),
  InterviewRecord: mongoose.models.InterviewRecord || mongoose.model('InterviewRecord', interviewRecordSchema),
  AutomationSetting: mongoose.models.AutomationSetting || mongoose.model('AutomationSetting', automationSettingSchema),
  Notification: mongoose.models.Notification || mongoose.model('Notification', notificationSchema),
  ActivityLog: mongoose.models.ActivityLog || mongoose.model('ActivityLog', activityLogSchema),
  ErrorLog: mongoose.models.ErrorLog || mongoose.model('ErrorLog', errorLogSchema),
  WhatsAppMessage: mongoose.models.WhatsAppMessage || mongoose.model('WhatsAppMessage', whatsappMessageSchema),
  VoiceConversation: mongoose.models.VoiceConversation || mongoose.model('VoiceConversation', voiceConversationSchema)
};
