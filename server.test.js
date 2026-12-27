const { test, before, after } = require('node:test');
const assert = require('node:assert/strict');
const { execFileSync } = require('node:child_process');
const { once } = require('node:events');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

process.env.VERCEL = '1';
process.env.ALTRON_CONTROL_URL = 'https://private.example.org/';
process.env.META_ACCESS_TOKEN = 'dummy-test-value';
let server, base;

before(async () => {
  server = require('./server').listen(0, '127.0.0.1');
  await once(server, 'listening');
  base = 'http://127.0.0.1:' + server.address().port;
});
after(() => server.close());

function post(route, data) {
  return fetch(base + route, {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data)
  });
}

test('read-only boot loads the app and both media modules without writes', () => {
  execFileSync(process.execPath, ['-e', `
    const assert = require('node:assert/strict');
    const fs = require('node:fs');
    const path = require('node:path');
    const writes = [];
    fs.mkdirSync = fs.writeFileSync = name => {
      writes.push(name);
      throw Object.assign(new Error('read-only'), { code: 'EROFS' });
    };
    require('./server');
    assert.equal(require.cache[require.resolve('./videoEditorService')], undefined);
    assert.equal(require.cache[require.resolve('./youtubeService')], undefined);
    assert.equal(require.cache[require.resolve('./hindiDubbingService')], undefined);
    require('./videoEditorService');
    require('./hindiDubbingService');
    assert.equal(require('./runtimePaths').uploadDir, path.join(require('node:os').tmpdir(), 'altron', 'uploads'));
    assert.deepEqual(writes, []);
  `], { cwd: __dirname });
});

test('Vercel serves the homepage separately and routes API requests to Node', () => {
  const { routes, builds } = require('./vercel.json');
  const route = url => routes.find(r => new RegExp('^' + r.src).test(url))?.dest;
  assert.ok(builds.some(b => b.src === 'public/index.html' && b.use === '@vercel/static'));
  for (const url of ['/', '/index.html']) assert.equal(route(url), '/public/index.html');
  for (const url of ['/api/status', '/healthz', '/api/chat']) assert.equal(route(url), '/server.js');
  for (const url of ['/applicant_profile.json', '/web/', '/.env']) assert.equal(route(url), undefined);
});

test('homepage has self-contained JavaScript and no owner contact details', async () => {
  const res = await fetch(base + '/');
  assert.equal(res.status, 200);
  const page = await res.text();
  assert.match(page, /ALTRON AGENT/);
  assert.doesNotMatch(page, /@gmail\.com|\+91-\d|<script[^>]+src=/i);
  new vm.Script(page.match(/<script>([\s\S]*?)<\/script>/)[1]);
});

test('health and public status work without any account or media provider', async () => {
  assert.deepEqual(await (await fetch(base + '/healthz')).json(), { ok: true });
  const status = await (await fetch(base + '/api/status')).json();
  assert.equal(status.mode, 'public');
  assert.equal(status.status, 'ONLINE');
  assert.equal(status.control_url, 'https://private.example.org/');
  assert.deepEqual(Object.keys(status).sort(), ['agent', 'control_url', 'mode', 'status', 'timestamp']);
  for (const value of ['javascript:alert(1)', 'https://user:pass@example.org/', 'https://example.org/?key=private']) {
    process.env.ALTRON_CONTROL_URL = value;
    assert.equal((await (await fetch(base + '/api/status')).json()).control_url, null);
  }
});

test('public requests cannot access private state or invoke account actions', async () => {
  for (const route of ['/api/profile', '/api/media/queue', '/api/facebook/status', '/api/youtube/auth', '/uploads/example.mp4']) {
    assert.equal((await fetch(base + route)).status, 403, route);
  }
  for (const route of ['/api/media/upload', '/api/jobs/apply', '/api/youtube/upload', '/api/video/edit', '/api/facebook/connect-token']) {
    assert.equal((await post(route, {})).status, 403, route);
  }
});

test('job commands encode search terms without claiming a submission', async () => {
  const result = await (await post('/api/chat', { message: 'Jobs: Sales & SEO' })).json();
  assert.equal(result.action, 'JOB_SEARCH');
  assert.equal(result.data.total_applied, 0);
  assert.equal(new URL(result.data.links.LinkedIn).searchParams.get('keywords'), 'Sales & SEO');
  assert.equal((await post('/api/chat', { message: {} })).status, 400);
});

test('template tools return drafts and do not claim delivery or booking', async () => {
  const reel = await (await post('/api/content/generate', { topic: 'SEO' })).json();
  assert.equal(reel.status, 'DRAFT');
  assert.match(reel.script, /SEO/);
  const reply = await (await post('/api/whatsapp/message', { role: 'Developer' })).json();
  assert.equal(reply.sent, false);
  assert.equal(reply.booked, false);
  assert.match(reply.reply, /Developer/);
});

test('local media storage is lazy and uses only an isolated test directory', async t => {
  const dir = fs.mkdtempSync(path.join(__dirname, '.altron-test-'));
  t.after(() => fs.rmSync(dir, { recursive: true, force: true }));
  for (const name of ['server.js', 'runtimePaths.js']) fs.copyFileSync(path.join(__dirname, name), path.join(dir, name));
  const oldEnv = process.env;
  let local;
  try {
    process.env = { ...oldEnv, VERCEL: '', VERCEL_URL: '', VERCEL_ENV: '', NODE_ENV: 'test' };
    local = require(path.join(dir, 'server.js')).listen(0, '127.0.0.1');
    await once(local, 'listening');
    const url = 'http://127.0.0.1:' + local.address().port;
    const upload = url + '/api/media/upload';
    assert.equal(fs.existsSync(path.join(dir, 'uploads')), false);
    assert.equal((await fetch(upload, { method: 'POST', headers: { Origin: 'https://example.net' } })).status, 403);
    const form = new FormData();
    form.set('media', new Blob(['local media']), 'clip.mp4');
    form.set('autoPublish', 'true');
    const result = await (await fetch(upload, { method: 'POST', body: form })).json();
    assert.equal(result.post.status, 'PENDING_YOUR_REVIEW');
    assert.match(result.post.media_url, /^\/uploads\/[a-f0-9-]+\.mp4$/);
    assert.equal(await (await fetch(url + result.post.media_url)).text(), 'local media');
    const queue = await (await fetch(url + '/api/media/queue')).json();
    assert.equal(queue.length, 1);
  } finally {
    process.env = oldEnv;
    local?.close();
  }
});
