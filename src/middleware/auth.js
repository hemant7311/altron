const crypto = require('crypto');
const bcrypt = require('bcryptjs');
const session = require('express-session');
const connectMongoPkg = require('connect-mongo');
const MongoStore = connectMongoPkg.MongoStore || connectMongoPkg.default || connectMongoPkg;
const { env } = require('../config/env');
const { AdminUser } = require('../db/models');
const logger = require('../utils/logger');

function createSessionMiddleware() {
  const store = env.isTest
    ? undefined
    : MongoStore.create({
        mongoUrl: env.mongodbUri,
        collectionName: 'sessions',
        ttl: 60 * 60 * 24 // 24 hours
      });

  return session({
    name: 'altron.sid',
    secret: env.sessionSecret,
    resave: false,
    saveUninitialized: false,
    rolling: true,
    store,
    cookie: {
      httpOnly: true,
      sameSite: 'lax',
      secure: env.isProd,
      maxAge: 24 * 60 * 60 * 1000
    }
  });
}

function ensureCsrfToken(req) {
  if (!req.session) return '';
  if (!req.session.csrfToken) {
    req.session.csrfToken = crypto.randomBytes(24).toString('hex');
  }
  return req.session.csrfToken;
}

function requireAuth(req, res, next) {
  if (req.session && req.session.userId) {
    return next();
  }
  return res.status(401).json({
    success: false,
    error: 'Authentication required. Please log in.'
  });
}

function requireAdmin(req, res, next) {
  if (!req.session || !req.session.userId) {
    return res.status(401).json({ success: false, error: 'Authentication required.' });
  }
  if (req.session.role !== 'admin') {
    return res.status(403).json({ success: false, error: 'Forbidden: Admin role required.' });
  }
  return next();
}

function verifyCsrf(req, res, next) {
  if (['GET', 'HEAD', 'OPTIONS'].includes(req.method)) return next();
  const pathCheck = req.originalUrl ? req.originalUrl.split('?')[0] : req.path;
  if (pathCheck === '/api/whatsapp/webhook' || pathCheck === '/api/auth/login') return next();
  // Only enforce CSRF when an authenticated session exists (unauthenticated callers hit requireAuth -> 401)
  if (!req.session || !req.session.userId) return next();

  const expected = req.session?.csrfToken;
  const provided = req.get('x-csrf-token');
  if (!expected || !provided || expected !== provided) {
    return res.status(403).json({ success: false, error: 'Invalid or missing CSRF token.' });
  }
  return next();
}

async function authenticateAdmin(username, password) {
  const cleanUser = String(username || '').trim().toLowerCase();
  const cleanPass = String(password || '');
  if (!cleanUser || !cleanPass) {
    return { ok: false, status: 400, error: 'Username and password are required.' };
  }

  const user = await AdminUser.findOne({ username: cleanUser });
  if (!user) {
    // Constant-time work to prevent username enumeration timing differences
    await bcrypt.compare(cleanPass, '$2a$12$abcdefghijklmnopqrstuuABCDEFGHIJKLMNOPQRSTUVWXYZ01234');
    return { ok: false, status: 401, error: 'Invalid credentials.' };
  }

  if (user.lockedUntil && user.lockedUntil > new Date()) {
    return { ok: false, status: 429, error: 'Account temporarily locked due to repeated failed attempts. Try again later.' };
  }

  const valid = await bcrypt.compare(cleanPass, user.passwordHash);
  if (!valid) {
    user.failedLoginAttempts += 1;
    if (user.failedLoginAttempts >= 5) {
      user.lockedUntil = new Date(Date.now() + 15 * 60 * 1000);
      logger.warn('AUTH', 'Admin account locked temporarily after 5 failed login attempts', { username: cleanUser });
    }
    await user.save();
    return { ok: false, status: 401, error: 'Invalid credentials.' };
  }

  user.failedLoginAttempts = 0;
  user.lockedUntil = null;
  user.lastLoginAt = new Date();
  await user.save();

  return {
    ok: true,
    user: {
      id: user._id.toString(),
      username: user.username,
      displayName: user.displayName,
      role: user.role
    }
  };
}

module.exports = {
  createSessionMiddleware,
  ensureCsrfToken,
  requireAuth,
  requireAdmin,
  verifyCsrf,
  authenticateAdmin
};
