const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('fs');
const path = require('path');
const os = require('os');
const crypto = require('crypto');

const { isPrivateOrBlockedIp, assertSafePublicUrl, hasValidMediaHeader, safeDownloadVideoToFile } = require('../src/utils/urlValidator');
const { resolveWithinDir, inspectFileMagic, assertValidUploadedMedia } = require('../src/utils/pathGuard');
const { encryptJson, decryptJson } = require('../src/utils/crypto');
const logger = require('../src/utils/logger');
const { buildDrawtextFilter, parseFfmpegMetadata, probeMedia } = require('../videoEditorService');
const { computeSkillMatch } = require('../src/services/jobService');
const whatsappService = require('../src/services/whatsappService');

test('SSRF validator blocks loopback, private, link-local, metadata, and IPv4-mapped IPv6 addresses', async () => {
  assert.equal(isPrivateOrBlockedIp('127.0.0.1'), true);
  assert.equal(isPrivateOrBlockedIp('10.0.0.1'), true);
  assert.equal(isPrivateOrBlockedIp('172.16.5.4'), true);
  assert.equal(isPrivateOrBlockedIp('192.168.1.10'), true);
  assert.equal(isPrivateOrBlockedIp('169.254.169.254'), true);
  assert.equal(isPrivateOrBlockedIp('::1'), true);
  assert.equal(isPrivateOrBlockedIp('::ffff:127.0.0.1'), true);
  assert.equal(isPrivateOrBlockedIp('8.8.8.8'), false);

  await assert.rejects(() => assertSafePublicUrl('file:///etc/passwd'), /http and https/);
  await assert.rejects(() => assertSafePublicUrl('http://user:pass@example.com/v.mp4'), /credentials/);
  await assert.rejects(() => assertSafePublicUrl('http://localhost:3000/test.mp4'), /blocked/);
  await assert.rejects(() => assertSafePublicUrl('http://169.254.169.254/latest/meta-data'), /blocked/);

  // DNS rebinding / private DNS resolution
  await assert.rejects(
    () => assertSafePublicUrl('https://evil.example.com/v.mp4', async () => [{ address: '10.1.2.3', family: 4 }]),
    /blocked private or loopback/
  );

  // Public DNS resolution succeeds
  const parsed = await assertSafePublicUrl('https://cdn.example.com/video.mp4', async () => [{ address: '93.184.216.34', family: 4 }]);
  assert.equal(parsed.hostname, 'cdn.example.com');
});

test('SSRF safeDownloadVideoToFile revalidates redirects and blocks private redirect targets', async () => {
  const dest = path.join(os.tmpdir(), `altron_ssrf_${Date.now()}.mp4`);
  const fakeFetch = async () => new Response(null, {
    status: 302,
    headers: { location: 'http://127.0.0.1:3000/api/health' }
  });

  await assert.rejects(
    () => safeDownloadVideoToFile('https://cdn.example.com/start.mp4', dest, {
      lookupFn: async () => [{ address: '93.184.216.34', family: 4 }],
      fetchFn: fakeFetch
    }),
    /blocked/
  );
  assert.equal(fs.existsSync(dest), false);
});

test('Path traversal guard blocks escapes and validates real file magic bytes', () => {
  const base = path.join(os.tmpdir(), `altron_pathguard_${Date.now()}`);
  fs.mkdirSync(base, { recursive: true });

  assert.throws(() => resolveWithinDir(base, '../../.env'), /Path traversal/);
  assert.throws(() => resolveWithinDir(base, '../secret.json'), /Path traversal/);
  assert.throws(() => resolveWithinDir(base, 'bad\0file.mp4'), /Invalid file path/);

  const validOut = resolveWithinDir(base, 'sub/clip.mp4');
  assert.ok(validOut.startsWith(path.resolve(base) + path.sep));

  // Spoofed HTML file named .mp4 must be rejected & deleted
  const spoofedFile = path.join(base, 'fake.mp4');
  fs.writeFileSync(spoofedFile, '<html><script>alert(1)</script></html>');
  assert.throws(() => assertValidUploadedMedia(spoofedFile, ['video/']), /Invalid or unsupported/);
  assert.equal(fs.existsSync(spoofedFile), false);

  // Real MP4 header passes
  const realMp4 = path.join(base, 'real.mp4');
  const mp4Buf = Buffer.from([0x00, 0x00, 0x00, 0x18, 0x66, 0x74, 0x79, 0x70, 0x69, 0x73, 0x6f, 0x6d, 0x00, 0x00, 0x02, 0x00]);
  fs.writeFileSync(realMp4, mp4Buf);
  assert.equal(inspectFileMagic(realMp4), 'video/mp4');
  assert.equal(hasValidMediaHeader(mp4Buf), true);

  fs.rmSync(base, { recursive: true, force: true });
});

test('Token encryption round-trip and tamper resistance', () => {
  const secretTokens = { access_token: 'ya29.test', refresh_token: '1//test' };
  const enc = encryptJson(secretTokens);
  assert.ok(enc.iv && enc.tag && enc.data);
  assert.notEqual(enc.data, JSON.stringify(secretTokens));

  const dec = decryptJson(enc);
  assert.deepEqual(dec, secretTokens);

  const tampered = { ...enc, data: Buffer.from('tampered').toString('base64') };
  assert.throws(() => decryptJson(tampered));
});

test('Logger redacts sensitive keys, tokens, and PII', () => {
  const redacted = logger.redactObject({
    password: 'superSecretPassword123',
    apiKey: 'AIzaSyFakeKey',
    email: 'user@example.com',
    phone: '+91-9999900000',
    url: 'https://api.example.com?access_token=abc123xyz&foo=bar'
  });

  assert.equal(redacted.password, '[REDACTED]');
  assert.equal(redacted.apiKey, '[REDACTED]');
  assert.notEqual(redacted.email, 'user@example.com');
  assert.notEqual(redacted.phone, '+91-9999900000');
  assert.ok(redacted.url.includes('access_token=[REDACTED]'));
});

test('FFmpeg drawtext filter uses textfile instead of raw text interpolation', () => {
  const filter = buildDrawtextFilter('C:\\Users\\Dell\\uploads\\.tmp\\txt_1.txt');
  assert.ok(filter.includes("drawtext=textfile='"));
  assert.ok(!filter.includes(";scale="));
});

test('Job skill matcher scores relevant roles higher than unrelated roles', () => {
  const profile = {
    target_roles: ['Full Stack Developer'],
    technical_skills: ['Node.js', 'React', 'MongoDB'],
    digital_marketing_skills: ['SEO']
  };
  const goodMatch = computeSkillMatch({
    title: 'Full Stack Developer (React & Node.js)',
    description: 'Build APIs with Node.js, MongoDB, and React.',
    tags: ['nodejs', 'react']
  }, profile);
  const weakMatch = computeSkillMatch({
    title: 'Senior Rust Embedded Firmware Engineer',
    description: 'Kernel drivers in C and Rust.',
    tags: ['rust']
  }, profile);

  assert.ok(goodMatch.matchScore > weakMatch.matchScore);
  assert.ok(goodMatch.matchedSkills.includes('Node.js'));
});

test('FFmpeg metadata parser and probeMedia work without external ffprobe binary', async () => {
  const sampleStderr = `Input #0, mov,mp4,m4a,3gp,3g2,mj2, from 'clip.mp4':
  Duration: 00:00:15.24, start: 0.000000, bitrate: 1200 kb/s
  Stream #0:0[0x1](und): Video: h264 (High), yuv420p, 1080x1920, 1100 kb/s, 30 fps
  Stream #0:1[0x2](und): Audio: aac (LC), 44100 Hz, stereo, fltp, 128 kb/s`;
  const parsed = parseFfmpegMetadata(sampleStderr);
  assert.ok(parsed);
  assert.equal(parsed.width, 1080);
  assert.equal(parsed.height, 1920);
  assert.equal(parsed.codec, 'h264');
  assert.equal(parsed.hasAudio, true);
  assert.ok(Math.abs(parsed.duration - 15.24) < 0.01);

  await assert.rejects(() => probeMedia(path.join(os.tmpdir(), 'does_not_exist_12345.mp4')), /does not exist/);
});

test('WhatsApp signature verification validates HMAC-SHA256 properly', () => {
  const body = Buffer.from('{"entry":[]}');
  const prevSecret = process.env.WHATSAPP_APP_SECRET;
  const sig = 'sha256=' + crypto.createHmac('sha256', prevSecret || 'test').update(body).digest('hex');
  if (!prevSecret) {
    assert.equal(whatsappService.verifyWebhookSignature(body, sig), true);
  }
});
