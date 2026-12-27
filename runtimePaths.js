const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');

// Deployed functions have a read-only application directory. Scratch space is
// for individual media operations only. Never store accounts or queues there.
const onVercel = Boolean(process.env.VERCEL || process.env.VERCEL_ENV || process.env.VERCEL_URL);
const uploadDir = onVercel
  ? path.join(os.tmpdir(), 'altron', 'uploads')
  : path.join(__dirname, 'uploads');

function ensureDirectory(dir) {
  fs.mkdirSync(dir, { recursive: true, mode: 0o700 });
  return dir;
}

function findFfmpeg() {
  if (process.env.FFMPEG_BIN) return process.env.FFMPEG_BIN;
  try {
    const binary = require('ffmpeg-static');
    if (binary && fs.existsSync(binary)) return binary;
  } catch (error) {
    if (error.code !== 'MODULE_NOT_FOUND') throw error;
  }
  // An optional binary download can fail on restricted build machines.
  return 'ffmpeg';
}

module.exports = { onVercel, uploadDir, ensureDirectory, findFfmpeg };
