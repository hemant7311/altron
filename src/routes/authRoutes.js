const express = require('express');
const bcrypt = require('bcryptjs');
const { AdminUser } = require('../db/models');
const {
  authenticateAdmin,
  ensureCsrfToken,
  requireAuth
} = require('../middleware/auth');
const { loginLimiter } = require('../middleware/security');
const logger = require('../utils/logger');

const router = express.Router();

router.get('/me', (req, res) => {
  const csrfToken = ensureCsrfToken(req);
  if (req.session && req.session.userId) {
    return res.json({
      authenticated: true,
      csrfToken,
      user: {
        id: req.session.userId,
        username: req.session.username,
        displayName: req.session.displayName,
        role: req.session.role
      }
    });
  }
  return res.json({ authenticated: false, csrfToken });
});

router.post('/login', loginLimiter, async (req, res, next) => {
  try {
    const { username, password } = req.body || {};
    const result = await authenticateAdmin(username, password);
    if (!result.ok) {
      return res.status(result.status).json({ success: false, error: result.error });
    }

    req.session.regenerate((err) => {
      if (err) return next(err);
      req.session.userId = result.user.id;
      req.session.username = result.user.username;
      req.session.displayName = result.user.displayName;
      req.session.role = result.user.role;
      const csrfToken = ensureCsrfToken(req);
      logger.info('AUTH', 'Admin logged in', { requestId: req.requestId, username: result.user.username });
      return res.json({
        success: true,
        csrfToken,
        user: result.user
      });
    });
  } catch (err) {
    next(err);
  }
});

router.post('/logout', (req, res) => {
  if (!req.session) {
    return res.json({ success: true });
  }
  const username = req.session.username;
  req.session.destroy(() => {
    res.clearCookie('altron.sid');
    logger.info('AUTH', 'Admin logged out', { username });
    res.json({ success: true });
  });
});

router.post('/change-password', requireAuth, async (req, res, next) => {
  try {
    const { currentPassword, newPassword } = req.body || {};
    if (!currentPassword || !newPassword || String(newPassword).length < 8) {
      return res.status(400).json({
        success: false,
        error: 'Current password and a new password (min 8 chars) are required.'
      });
    }
    const user = await AdminUser.findById(req.session.userId);
    if (!user) return res.status(404).json({ success: false, error: 'User not found.' });

    const valid = await bcrypt.compare(String(currentPassword), user.passwordHash);
    if (!valid) return res.status(401).json({ success: false, error: 'Current password is incorrect.' });

    user.passwordHash = await bcrypt.hash(String(newPassword), 12);
    await user.save();
    logger.info('AUTH', 'Admin password updated', { requestId: req.requestId, username: user.username });
    res.json({ success: true, message: 'Password updated successfully.' });
  } catch (err) {
    next(err);
  }
});

module.exports = router;
