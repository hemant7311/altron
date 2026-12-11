const crypto = require('crypto');
const { env } = require('../config/env');

function deriveKey(secret = env.tokenEncryptionKey) {
  return crypto.createHash('sha256').update(String(secret)).digest();
}

function encryptJson(data) {
  const iv = crypto.randomBytes(12);
  const key = deriveKey();
  const cipher = crypto.createCipheriv('aes-256-gcm', key, iv);
  const plaintext = Buffer.from(JSON.stringify(data), 'utf-8');
  const encrypted = Buffer.concat([cipher.update(plaintext), cipher.final()]);
  const tag = cipher.getAuthTag();
  return {
    v: 1,
    iv: iv.toString('base64'),
    tag: tag.toString('base64'),
    data: encrypted.toString('base64')
  };
}

function decryptJson(payload) {
  if (!payload || !payload.iv || !payload.tag || !payload.data) {
    return null;
  }
  const key = deriveKey();
  const decipher = crypto.createDecipheriv(
    'aes-256-gcm',
    key,
    Buffer.from(payload.iv, 'base64')
  );
  decipher.setAuthTag(Buffer.from(payload.tag, 'base64'));
  const decrypted = Buffer.concat([
    decipher.update(Buffer.from(payload.data, 'base64')),
    decipher.final()
  ]);
  return JSON.parse(decrypted.toString('utf-8'));
}

module.exports = { encryptJson, decryptJson };
