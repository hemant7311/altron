const express = require('express');
const path = require('path');
const fs = require('fs');
const { env, validateEnv } = require('./src/config/env');
const { connectDatabase } = require('./src/db/connection');
const {
  ensureDefaultAdmin,
  ensureDefaultAutomationSettings,
  migrateLegacyJsonData
} = require('./src/db/migrateJson');
const {
  createSessionMiddleware,
  requireAuth,
  verifyCsrf
} = require('./src/middleware/auth');
const { isDatabaseConnected } = require('./src/db/connection');
const {
  createHelmetMiddleware,
  createCorsMiddleware,
  apiLimiter,
  requestContextMiddleware,
  centralizedErrorHandler
} = require('./src/middleware/security');
const authRoutes = require('./src/routes/authRoutes');
const mediaVideoRoutes = require('./src/routes/mediaVideoRoutes');
const socialContentRoutes = require('./src/routes/socialContentRoutes');
const careerCommsRoutes = require('./src/routes/careerCommsRoutes');
const systemAutomationRoutes = require('./src/routes/systemAutomationRoutes');
const jobRunner = require('./src/workers/jobRunner');
const logger = require('./src/utils/logger');

if (!fs.existsSync(env.uploadDir)) {
  fs.mkdirSync(env.uploadDir, { recursive: true });
}

function createApp() {
  const app = express();

  app.set('trust proxy', 1);
  app.use(requestContextMiddleware);
  app.use(createHelmetMiddleware());
  app.use(createCorsMiddleware());

  app.use(express.json({
    limit: '10mb',
    verify: (req, _res, buf) => {
      // Preserve raw body buffer for Meta WhatsApp webhook HMAC verification
      req.rawBody = buf;
    }
  }));
  app.use(express.urlencoded({ limit: '10mb', extended: true }));

  app.use(createSessionMiddleware());
  app.use('/api', apiLimiter);

  // Static dashboard shell (contains no PII; data fetched after admin login)
  app.use(express.static(path.join(env.rootDir, 'public')));

  // Protected private uploads & edited media
  app.use('/uploads', requireAuth, express.static(env.uploadDir));

  // Public API routes (Health, Auth, OAuth callback, Meta Webhook)
  app.get('/api/health', (_req, res) => {
    const dbOk = isDatabaseConnected();
    res.status(dbOk ? 200 : 503).json({
      status: dbOk ? 'ok' : 'degraded',
      database: dbOk ? 'connected' : 'disconnected',
      uptimeSeconds: Math.round(process.uptime()),
      timestamp: new Date().toISOString()
    });
  });
  app.use('/api/auth', verifyCsrf, authRoutes);

  // Mount OAuth callback & WhatsApp webhooks explicitly before global requireAuth
  const whatsappService = require('./src/services/whatsappService');
  const youtubeService = require('./youtubeService');
  app.get('/api/youtube/callback', async (req, res) => {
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
  app.get('/api/whatsapp/webhook', (req, res) => {
    const result = whatsappService.verifyWebhookChallenge(
      req.query['hub.mode'],
      req.query['hub.verify_token'],
      req.query['hub.challenge']
    );
    if (!result.ok) return res.status(result.status).send(result.error);
    return res.status(200).send(result.challenge);
  });
  app.post('/api/whatsapp/webhook', async (req, res, next) => {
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

  // Protected API routes (Auth + CSRF enforced on all remaining /api/* endpoints)
  app.use('/api', requireAuth, verifyCsrf);
  app.use('/api', mediaVideoRoutes);
  app.use('/api', socialContentRoutes);
  app.use('/api', careerCommsRoutes);
  app.use('/api', systemAutomationRoutes);

  app.get('/', (_req, res) => {
    res.sendFile(path.join(env.rootDir, 'public', 'index.html'));
  });

  app.use(centralizedErrorHandler);
  return app;
}

async function bootstrap({ startServer = true } = {}) {
  const envStatus = validateEnv();
  if (!envStatus.valid) {
    throw new Error(`Invalid environment configuration: ${envStatus.errors.join(' ')}`);
  }
  envStatus.warnings.forEach(w => logger.warn('CONFIG', w));

  await connectDatabase();
  await ensureDefaultAdmin();
  await ensureDefaultAutomationSettings();
  await migrateLegacyJsonData();

  const app = createApp();
  let server = null;

  if (startServer) {
    await jobRunner.startWorkers();
    server = app.listen(env.port, () => {
      logger.info('SYSTEM', `ALTRON Core Server listening on http://localhost:${env.port}`);
      console.log(`\n==================================================`);
      console.log(`⚡ ALTRON Enterprise Server Running`);
      console.log(`🌐 Live Dashboard: http://localhost:${env.port}`);
      console.log(`🗄️  MongoDB: Connected`);
      console.log(`==================================================\n`);
    });
    server.requestTimeout = 0;
    server.headersTimeout = 0;
  }

  return { app, server };
}

const app = createApp();
module.exports = { app, createApp, bootstrap };

process.on('unhandledRejection', (err) => {
  logger.error('SYSTEM', 'Unhandled promise rejection', { error: err });
});
process.on('uncaughtException', (err) => {
  logger.error('SYSTEM', 'Uncaught exception', { error: err });
});

if (require.main === module) {
  bootstrap({ startServer: true }).catch((err) => {
    logger.error('SYSTEM', 'Fatal startup failure', { error: err });
    process.exit(1);
  });
}
