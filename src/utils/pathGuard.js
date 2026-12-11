const path = require('path');
const fs = require('fs');

function resolveWithinDir(baseDir, untrustedPath) {
  if (!untrustedPath || typeof untrustedPath !== 'string' || untrustedPath.includes('\0')) {
    throw new Error('Invalid file path.');
  }
  const cleanRel = untrustedPath.replace(/^[/\\]+/, '');
  const resolvedBase = path.resolve(baseDir);
  const resolvedTarget = path.resolve(resolvedBase, cleanRel);

  if (resolvedTarget !== resolvedBase && !resolvedTarget.startsWith(resolvedBase + path.sep)) {
    throw new Error('Path traversal attempt blocked.');
  }
  return resolvedTarget;
}

function inspectFileMagic(filePath) {
  const fd = fs.openSync(filePath, 'r');
  try {
    const buf = Buffer.alloc(16);
    const bytesRead = fs.readSync(fd, buf, 0, 16, 0);
    if (bytesRead < 4) return 'unknown';

    // Images
    if (buf[0] === 0x89 && buf[1] === 0x50 && buf[2] === 0x4e && buf[3] === 0x47) return 'image/png';
    if (buf[0] === 0xff && buf[1] === 0xd8 && buf[2] === 0xff) return 'image/jpeg';
    if (buf.subarray(0, 4).toString('ascii') === 'RIFF' && buf.subarray(8, 12).toString('ascii') === 'WEBP') return 'image/webp';
    if (buf.subarray(0, 4).toString('ascii') === 'GIF8') return 'image/gif';

    // Video
    if (bytesRead >= 8 && buf.subarray(4, 8).toString('ascii') === 'ftyp') return 'video/mp4';
    if (buf[0] === 0x1a && buf[1] === 0x45 && buf[2] === 0xdf && buf[3] === 0xa3) return 'video/webm';
    if (buf.subarray(0, 4).toString('ascii') === 'RIFF' && buf.subarray(8, 11).toString('ascii') === 'AVI') return 'video/avi';

    // Audio
    if (buf.subarray(0, 3).toString('ascii') === 'ID3' || (buf[0] === 0xff && (buf[1] & 0xe0) === 0xe0)) return 'audio/mpeg';
    if (buf.subarray(0, 4).toString('ascii') === 'RIFF' && buf.subarray(8, 12).toString('ascii') === 'WAVE') return 'audio/wav';
    if (buf.subarray(0, 4).toString('ascii') === 'OggS') return 'audio/ogg';
    if (buf.subarray(0, 4).toString('ascii') === 'fLaC') return 'audio/flac';

    return 'unknown';
  } finally {
    fs.closeSync(fd);
  }
}

function assertValidUploadedMedia(filePath, allowedPrefixes = ['video/', 'audio/', 'image/']) {
  if (!filePath || !fs.existsSync(filePath)) {
    throw new Error('Uploaded file not found.');
  }
  const detected = inspectFileMagic(filePath);
  const ok = allowedPrefixes.some(prefix => detected.startsWith(prefix));
  if (!ok) {
    try { fs.unlinkSync(filePath); } catch {}
    throw new Error(`Invalid or unsupported file content (${detected}).`);
  }
  return detected;
}

module.exports = {
  resolveWithinDir,
  inspectFileMagic,
  assertValidUploadedMedia
};
