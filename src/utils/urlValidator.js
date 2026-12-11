const dns = require('dns').promises;
const net = require('net');
const fs = require('fs');
const { Readable } = require('stream');

const BLOCKED_HOSTNAMES = new Set([
  'localhost',
  'localhost.localdomain',
  'metadata.google.internal',
  'metadata',
  '169.254.169.254'
]);

function ipv4ToInt(ip) {
  const parts = ip.split('.').map(Number);
  if (parts.length !== 4 || parts.some(p => !Number.isInteger(p) || p < 0 || p > 255)) {
    return null;
  }
  return ((parts[0] << 24) | (parts[1] << 16) | (parts[2] << 8) | parts[3]) >>> 0;
}

function isPrivateOrBlockedIpv4(ip) {
  const num = ipv4ToInt(ip);
  if (num === null) return true;
  const inRange = (start, maskBits) => {
    const startInt = ipv4ToInt(start);
    const mask = maskBits === 0 ? 0 : (~0 << (32 - maskBits)) >>> 0;
    return (num & mask) === (startInt & mask);
  };
  return (
    inRange('0.0.0.0', 8) ||       // Unspecified
    inRange('10.0.0.0', 8) ||      // RFC1918
    inRange('100.64.0.0', 10) ||   // CGNAT
    inRange('127.0.0.0', 8) ||     // Loopback
    inRange('169.254.0.0', 16) ||  // Link-local / Cloud metadata
    inRange('172.16.0.0', 12) ||   // RFC1918
    inRange('192.0.0.0', 24) ||
    inRange('192.0.2.0', 24) ||
    inRange('192.168.0.0', 16) ||  // RFC1918
    inRange('198.18.0.0', 15) ||   // Benchmarking
    inRange('198.51.100.0', 24) ||
    inRange('203.0.113.0', 24) ||
    inRange('224.0.0.0', 4) ||     // Multicast
    inRange('240.0.0.0', 4)        // Reserved / Broadcast
  );
}

function isPrivateOrBlockedIp(ip) {
  if (!ip) return true;
  const clean = ip.split('%')[0].toLowerCase();
  const ver = net.isIP(clean);
  if (ver === 4) return isPrivateOrBlockedIpv4(clean);
  if (ver === 6) {
    if (clean === '::' || clean === '::1') return true;
    if (clean.startsWith('::ffff:')) {
      const mapped = clean.slice(7);
      if (net.isIP(mapped) === 4) return isPrivateOrBlockedIpv4(mapped);
    }
    // fc00::/7 (Unique Local), fe80::/10 (Link-Local), ff00::/8 (Multicast)
    if (clean.startsWith('fc') || clean.startsWith('fd')) return true;
    if (/^fe[89ab]/.test(clean)) return true;
    if (clean.startsWith('ff')) return true;
    return false;
  }
  return true;
}

async function assertSafePublicUrl(rawUrl, lookupFn = dns.lookup) {
  let parsed;
  try {
    parsed = new URL(String(rawUrl || '').trim());
  } catch {
    throw new Error('Invalid URL format.');
  }

  if (parsed.protocol !== 'http:' && parsed.protocol !== 'https:') {
    throw new Error('Only http and https URLs are permitted.');
  }
  if (parsed.username || parsed.password) {
    throw new Error('URLs containing embedded credentials are not permitted.');
  }

  const hostname = parsed.hostname.replace(/^\[|\]$/g, '').toLowerCase();
  if (!hostname || BLOCKED_HOSTNAMES.has(hostname) || hostname.endsWith('.local') || hostname.endsWith('.internal')) {
    throw new Error('Target hostname is blocked for security reasons.');
  }

  if (net.isIP(hostname)) {
    if (isPrivateOrBlockedIp(hostname)) {
      throw new Error('Private or loopback IP destinations are blocked.');
    }
    return parsed;
  }

  const records = await lookupFn(hostname, { all: true });
  if (!Array.isArray(records) || records.length === 0) {
    throw new Error(`Unable to resolve hostname: ${hostname}`);
  }
  for (const rec of records) {
    if (isPrivateOrBlockedIp(rec.address)) {
      throw new Error('Resolved destination IP is in a blocked private or loopback range.');
    }
  }
  return parsed;
}

function hasValidMediaHeader(buf) {
  if (!buf || buf.length < 12) return false;
  // MP4 / MOV: 'ftyp' at offset 4
  if (buf.subarray(4, 8).toString('ascii') === 'ftyp') return true;
  // WebM / MKV: 0x1A 0x45 0xDF 0xA3
  if (buf[0] === 0x1a && buf[1] === 0x45 && buf[2] === 0xdf && buf[3] === 0xa3) return true;
  // AVI: RIFF....AVI
  if (buf.subarray(0, 4).toString('ascii') === 'RIFF' && buf.subarray(8, 11).toString('ascii') === 'AVI') return true;
  // FLV
  if (buf.subarray(0, 3).toString('ascii') === 'FLV') return true;
  // MPEG-TS / OGG
  if (buf.subarray(0, 4).toString('ascii') === 'OggS') return true;
  return false;
}

async function safeDownloadVideoToFile(
  rawUrl,
  destPath,
  { maxBytes = 500 * 1024 * 1024, timeoutMs = 120000, maxRedirects = 5, lookupFn = dns.lookup, fetchFn = fetch } = {}
) {
  let currentUrl = (await assertSafePublicUrl(rawUrl, lookupFn)).toString();
  let res = null;

  for (let hop = 0; hop <= maxRedirects; hop++) {
    res = await fetchFn(currentUrl, {
      method: 'GET',
      redirect: 'manual',
      signal: AbortSignal.timeout(timeoutMs),
      headers: {
        'User-Agent': 'AltronMediaFetcher/1.0'
      }
    });

    if (res.status >= 300 && res.status < 400) {
      const loc = res.headers.get('location');
      if (!loc) throw new Error(`Redirect response (HTTP ${res.status}) missing Location header.`);
      const nextUrl = new URL(loc, currentUrl).toString();
      currentUrl = (await assertSafePublicUrl(nextUrl, lookupFn)).toString();
      continue;
    }
    break;
  }

  if (!res || !res.ok) {
    throw new Error(`Failed to download video from URL (HTTP ${res ? res.status : 'unknown'}).`);
  }

  const contentType = (res.headers.get('content-type') || '').toLowerCase();
  if (contentType.includes('text/html') || contentType.includes('application/json') || contentType.includes('text/plain')) {
    throw new Error(`URL returned non-media content-type: ${contentType}`);
  }
  const declaredLen = Number(res.headers.get('content-length') || 0);
  if (declaredLen > maxBytes) {
    throw new Error(`Remote file exceeds maximum allowed size (${Math.round(maxBytes / (1024 * 1024))} MB).`);
  }
  if (!res.body) {
    throw new Error('Remote response has empty body.');
  }

  let totalBytes = 0;
  let headerChecked = false;
  let headerBuf = Buffer.alloc(0);

  const outStream = fs.createWriteStream(destPath);
  const readable = Readable.fromWeb(res.body);

  try {
    await new Promise((resolve, reject) => {
      readable.on('data', (chunk) => {
        totalBytes += chunk.length;
        if (totalBytes > maxBytes) {
          readable.destroy(new Error('Downloaded file exceeded maximum allowed size.'));
          return;
        }
        if (!headerChecked) {
          headerBuf = Buffer.concat([headerBuf, chunk]);
          if (headerBuf.length >= 12) {
            headerChecked = true;
            if (!hasValidMediaHeader(headerBuf)) {
              readable.destroy(new Error('Downloaded file does not match a valid video container signature.'));
              return;
            }
          }
        }
      });
      readable.on('error', reject);
      outStream.on('error', reject);
      outStream.on('finish', resolve);
      readable.pipe(outStream);
    });

    if (!headerChecked && !hasValidMediaHeader(headerBuf)) {
      throw new Error('Downloaded file is too small or invalid video format.');
    }

    return { filePath: destPath, bytes: totalBytes, finalUrl: currentUrl, contentType };
  } catch (err) {
    try { outStream.destroy(); } catch {}
    try { if (fs.existsSync(destPath)) fs.unlinkSync(destPath); } catch {}
    throw err;
  }
}

module.exports = {
  isPrivateOrBlockedIp,
  assertSafePublicUrl,
  hasValidMediaHeader,
  safeDownloadVideoToFile
};
