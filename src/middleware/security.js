const helmet = require('helmet');
const rateLimit = require('express-rate-limit');
const cors = require('cors');
const { env } = require('../config/env');
const logger = require('../utils/logger');

function createHelmetMiddleware() {
  return helmet({
    contentSecurityPolicy: {
      directives: {
        defaultSrc: ["'self'"],
        scriptSrc: ["'self'"],
        styleSrc: ["'self'", "'unsafe-inline'", 'https://fonts.googleapis.com'],
        fontSrc: ["'self'", 'https://fonts.gstatic.com', 'data:'],
        imgSrc: ["'self'", 'data:', 'https://i.ytimg.com', 'https://*.pexels.com', 'https://*.pixabay.com'],
        mediaSrc: ["'self'", 'blob:', 'https:'],
        connectSrc: ["'self'"],
        objectSrc: ["'none'"],
        frameAncestors: ["'none'"]
      }
    },
    crossOriginEmbedderPolicy: false
  });
}

function createCorsMiddleware() {
  const allowed = env.corsOrigin.split(',').map(s => s.trim()).filter(Boolean);
  return cors({
    origin(origin, callback) {
      if (!origin || allowed.includes(origin)) {
        return callback(null, true);
      }
      return callback(new Error('Origin not allowed by CORS policy'));
    },
    credentials: true,
    methods: ['GET', 'POST', 'PUT', 'PATCH', 'DELETE'],
    allowedHeaders: ['Content-Type', 'X-CSRF-Token']
  });
}

const loginLimiter = rateLimit({
  windowMs: 15 * 60 * 1000,
  max: 15,
  standardHeaders: true,
  legacyHeaders: false,
  skip: () => env.isTest,
  message: { success: false, error: 'Too many login attempts. Please wait 15 minutes.' }
});

const apiLimiter = rateLimit({
  windowMs: 60 * 1000,
  max: 120,
  standardHeaders: true,
  legacyHeaders: false,
  skip: () => env.isTest,
  message: { success: false, error: 'Rate limit exceeded. Slow down and retry.' }
});

function requestContextMiddleware(req, res, next) {
  req.requestId = logger.newRequestId();
  res.setHeader('X-Request-Id', req.requestId);
  next();
}

function centralizedErrorHandler(err, req, res, _next) {
  const status = err.statusCode || err.status || 500;
  logger.error('HTTP', err.message || 'Unhandled server error', {
    requestId: req.requestId,
    method: req.method,
    path: req.path,
    status,
    error: err
  });
  res.status(status).json({
    success: false,
    requestId: req.requestId,
    error: status >= 500 && env.isProd ? 'Internal server error' : (err.message || 'Request failed')
  });
}

module.exports = {
  createHelmetMiddleware,
  createCorsMiddleware,
  loginLimiter,
  apiLimiter,
  requestContextMiddleware,
  centralizedErrorHandler
};
