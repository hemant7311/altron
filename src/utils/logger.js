const crypto = require('crypto');
const { env } = require('../config/env');

const SENSITIVE_KEY_RE = /(pass(word)?|secret|token|api[_-]?key|authorization|cookie|credential|private[_-]?key|refresh_token|access_token)/i;
const PII_KEY_RE = /(phone|mobile|email)/i;

function redactValue(key, value) {
  if (value === null || value === undefined) return value;
  if (typeof key === 'string') {
    if (SENSITIVE_KEY_RE.test(key)) return '[REDACTED]';
    if (PII_KEY_RE.test(key) && typeof value === 'string') {
      if (value.includes('@')) {
        const [u, d] = value.split('@');
        return `${u.slice(0, 2)}***@${d}`;
      }
      return value.length > 4 ? `***${value.slice(-4)}` : '***';
    }
  }
  if (Array.isArray(value)) {
    return value.slice(0, 50).map((item) => redactObject(item));
  }
  if (typeof value === 'object') {
    return redactObject(value);
  }
  if (typeof value === 'string') {
    // Redact inline Bearer tokens or Google/Meta-style query tokens in URLs
    return value
      .replace(/(access_token|key|api_key|token)=([^&\s]+)/gi, '$1=[REDACTED]')
      .replace(/Bearer\s+[A-Za-z0-9._-]+/gi, 'Bearer [REDACTED]');
  }
  return value;
}

function redactObject(obj, depth = 0) {
  if (obj === null || obj === undefined || depth > 5) return obj;
  if (typeof obj !== 'object') return redactValue('', obj);
  if (obj instanceof Error) {
    return {
      name: obj.name,
      message: redactValue('message', obj.message),
      code: obj.code,
      ...(env.isProd ? {} : { stack: obj.stack })
    };
  }
  if (Array.isArray(obj)) {
    return obj.slice(0, 50).map((v) => redactObject(v, depth + 1));
  }
  const out = {};
  for (const [k, v] of Object.entries(obj)) {
    out[k] = SENSITIVE_KEY_RE.test(k) || PII_KEY_RE.test(k)
      ? redactValue(k, v)
      : redactObject(v, depth + 1);
  }
  return out;
}

let dbSink = null;
function attachDbSink(fn) {
  dbSink = fn;
}

function emit(level, category, message, meta = {}) {
  const safeMeta = redactObject(meta);
  const entry = {
    timestamp: new Date().toISOString(),
    level,
    category,
    message: redactValue('message', String(message)),
    ...safeMeta
  };

  if (!env.isTest || level === 'error') {
    const line = JSON.stringify(entry);
    if (level === 'error') console.error(line);
    else if (level === 'warn') console.warn(line);
    else console.log(line);
  }

  if (typeof dbSink === 'function') {
    Promise.resolve(dbSink(entry)).catch(() => {});
  }
  return entry;
}

const logger = {
  info: (category, message, meta) => emit('info', category, message, meta),
  warn: (category, message, meta) => emit('warn', category, message, meta),
  error: (category, message, meta) => emit('error', category, message, meta),
  redactObject,
  attachDbSink,
  newRequestId: () => crypto.randomUUID()
};

module.exports = logger;
