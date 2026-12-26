const test = require('node:test');
const assert = require('node:assert/strict');
const path = require('node:path');
const { runtimePaths, resolveUpload, uploadDir } = require('../runtimePaths');
test('Vercel uses writable temporary storage', () => {
  const p = runtimePaths({ VERCEL: '1' }, '/var/task', '/tmp');
  assert.equal(p.uploadDir, path.join('/tmp', 'altron-runtime', 'uploads'));
});
test('local storage remains unchanged', () => {
  assert.equal(runtimePaths({}, '/app', '/tmp').uploadDir, path.join('/app', 'uploads'));
});
test('upload paths stay within upload directory', () => {
  assert.equal(resolveUpload('/uploads/edited/test.mp4'), path.join(uploadDir, 'edited', 'test.mp4'));
  assert.equal(resolveUpload('/uploads/../secret.json'), null);
  assert.equal(resolveUpload('/etc/passwd'), null);
});
