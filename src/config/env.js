const path = require('path');
const fs = require('fs');
const crypto = require('crypto');

require('dotenv').config({ path: path.resolve(__dirname, '..', '..', '.env') });

function cleanEnvValue(val) {
  if (val === undefined || val === null) return '';
  let str = String(val).trim();
  // Strip accidental inline `# comment` suffixes (e.g. from legacy .env.example)
  const hashIdx = str.indexOf(' #');
  if (hashIdx !== -1) {
    str = str.slice(0, hashIdx).trim();
  }
  return str;
}

function parseBool(val, defaultVal = false) {
  const cleaned = cleanEnvValue(val).toLowerCase();
  if (!cleaned) return defaultVal;
  return cleaned === 'true' || cleaned === '1' || cleaned === 'yes';
}

function parseIntSafe(val, defaultVal) {
  const n = Number.parseInt(cleanEnvValue(val), 10);
  return Number.isFinite(n) && n > 0 ? n : defaultVal;
}

const ROOT_DIR = path.resolve(__dirname, '..', '..');
const NODE_ENV = cleanEnvValue(process.env.NODE_ENV) || 'development';
const PORT = parseIntSafe(process.env.PORT, 3000);

// Persistent local dev secret file fallback (gitignored) so sessions/tokens survive restarts without hardcoding
const DEV_SECRET_FILE = path.join(ROOT_DIR, '.altron.dev.key');
function getOrCreateDevSecret() {
  if (NODE_ENV === 'test') return 'test-ephemeral-session-secret-not-for-prod-32bytes';
  try {
    if (fs.existsSync(DEV_SECRET_FILE)) {
      const existing = fs.readFileSync(DEV_SECRET_FILE, 'utf-8').trim();
      if (existing.length >= 32) return existing;
    }
    const generated = crypto.randomBytes(32).toString('hex');
    fs.writeFileSync(DEV_SECRET_FILE, generated, { mode: 0o600 });
    return generated;
  } catch {
    return crypto.randomBytes(32).toString('hex');
  }
}

const devFallbackSecret = getOrCreateDevSecret();

const env = {
  nodeEnv: NODE_ENV,
  isProd: NODE_ENV === 'production',
  isTest: NODE_ENV === 'test',
  port: PORT,
  rootDir: ROOT_DIR,
  uploadDir: path.join(ROOT_DIR, 'uploads'),

  mongodbUri: cleanEnvValue(process.env.MONGODB_URI) || 'mongodb://127.0.0.1:27017/altron',
  sessionSecret: cleanEnvValue(process.env.SESSION_SECRET) || devFallbackSecret,
  tokenEncryptionKey: cleanEnvValue(process.env.TOKEN_ENCRYPTION_KEY) || devFallbackSecret,
  corsOrigin: cleanEnvValue(process.env.CORS_ORIGIN) || `http://localhost:${PORT}`,

  adminUsername: cleanEnvValue(process.env.ADMIN_USERNAME) || 'admin',
  adminPassword: cleanEnvValue(process.env.ADMIN_PASSWORD) || '',

  geminiApiKey: cleanEnvValue(process.env.GEMINI_API_KEY),
  geminiModel: cleanEnvValue(process.env.GEMINI_MODEL) || 'gemini-3.5-flash-lite',

  youtubeApiKey: cleanEnvValue(process.env.YOUTUBE_API_KEY),
  youtubeChannelId: cleanEnvValue(process.env.YOUTUBE_CHANNEL_ID),
  youtubeClientSecretFile: cleanEnvValue(process.env.YOUTUBE_CLIENT_SECRET_FILE) || 'client_secret.json',
  googleRedirectUri: cleanEnvValue(process.env.GOOGLE_REDIRECT_URI) || `http://localhost:${PORT}/api/youtube/callback`,

  metaAccessToken: cleanEnvValue(process.env.META_ACCESS_TOKEN),
  facebookPageId: cleanEnvValue(process.env.FACEBOOK_PAGE_ID),
  facebookUserId: cleanEnvValue(process.env.FACEBOOK_USER_ID),
  instagramAccountId: cleanEnvValue(process.env.INSTAGRAM_ACCOUNT_ID),

  whatsappPhoneNumberId: cleanEnvValue(process.env.WHATSAPP_PHONE_NUMBER_ID),
  whatsappBusinessAccountId: cleanEnvValue(process.env.WHATSAPP_BUSINESS_ACCOUNT_ID),
  whatsappVerifyToken: cleanEnvValue(process.env.WHATSAPP_VERIFY_TOKEN),
  whatsappAppSecret: cleanEnvValue(process.env.WHATSAPP_APP_SECRET),

  elevenLabsApiKey: cleanEnvValue(process.env.ELEVENLABS_API_KEY),
  elevenLabsVoiceId: cleanEnvValue(process.env.ELEVENLABS_VOICE_ID) || 'ibbx9zDYGvLgtYzRbqqG',
  pexelsApiKey: cleanEnvValue(process.env.PEXELS_API_KEY),
  pixabayApiKey: cleanEnvValue(process.env.PIXABAY_API_KEY),
  adzunaAppId: cleanEnvValue(process.env.ADZUNA_APP_ID),
  adzunaAppKey: cleanEnvValue(process.env.ADZUNA_APP_KEY),

  agentName: cleanEnvValue(process.env.AGENT_NAME) || 'Altron',
  ownerName: cleanEnvValue(process.env.OWNER_NAME) || 'Admin',
  timezone: cleanEnvValue(process.env.TIMEZONE) || 'Asia/Kolkata',
  autoPostMode: parseBool(process.env.AUTO_POST_MODE, false),
  checkIntervalMinutes: parseIntSafe(process.env.CHECK_INTERVAL_MINUTES, 30),
  mediaRetentionHours: parseIntSafe(process.env.MEDIA_RETENTION_HOURS, 72)
};

function validateEnv() {
  const errors = [];
  const warnings = [];

  if (env.isProd) {
    if (!cleanEnvValue(process.env.SESSION_SECRET) || env.sessionSecret.length < 32) {
      errors.push('SESSION_SECRET must be set (>= 32 chars) in production.');
    }
    if (!cleanEnvValue(process.env.TOKEN_ENCRYPTION_KEY) || env.tokenEncryptionKey.length < 32) {
      errors.push('TOKEN_ENCRYPTION_KEY must be set (>= 32 chars) in production.');
    }
    if (!cleanEnvValue(process.env.ADMIN_PASSWORD)) {
      warnings.push('ADMIN_PASSWORD is not set; existing MongoDB AdminUser password hash must be present.');
    }
  }

  if (!env.geminiApiKey) warnings.push('GEMINI_API_KEY is missing; AI Content & Voice Assistant will be limited.');
  if (!env.metaAccessToken) warnings.push('META_ACCESS_TOKEN is missing; Facebook & Instagram integrations require manual token connection.');
  if (!env.whatsappPhoneNumberId || !env.metaAccessToken) {
    warnings.push('WhatsApp Cloud API credentials (WHATSAPP_PHONE_NUMBER_ID / META_ACCESS_TOKEN) are incomplete.');
  }

  const clientSecretPath = path.resolve(ROOT_DIR, env.youtubeClientSecretFile);
  const features = {
    gemini: Boolean(env.geminiApiKey),
    youtubeOAuth: fs.existsSync(clientSecretPath),
    youtubeApiKey: Boolean(env.youtubeApiKey),
    metaToken: Boolean(env.metaAccessToken),
    whatsappCloud: Boolean(env.whatsappPhoneNumberId && env.metaAccessToken),
    elevenLabs: Boolean(env.elevenLabsApiKey),
    stockMedia: Boolean(env.pexelsApiKey || env.pixabayApiKey),
    adzunaJobs: Boolean(env.adzunaAppId && env.adzunaAppKey)
  };

  return { valid: errors.length === 0, errors, warnings, features };
}

module.exports = { env, validateEnv, cleanEnvValue };
