const fs = require('fs');
const path = require('path');
const os = require('os');

function runtimePaths(env = process.env, root = __dirname, temp = os.tmpdir()) {
  const dataDir = env.VERCEL ? path.join(temp, 'altron-runtime') : root;
  return { dataDir, uploadDir: path.join(dataDir, 'uploads'), root };
}
const paths = runtimePaths();
function dataFile(name, seed = false) {
  const target = path.join(paths.dataDir, name);
  if (seed && paths.dataDir !== paths.root && !fs.existsSync(target)) {
    fs.mkdirSync(paths.dataDir, { recursive: true, mode: 0o700 });
    const source = path.join(paths.root, name);
    if (fs.existsSync(source)) {
      try { fs.copyFileSync(source, target, fs.constants.COPYFILE_EXCL); }
      catch (err) { if (err.code !== 'EEXIST') throw err; }
    }
  }
  return target;
}
function resolveUpload(value) {
  if (typeof value !== 'string' || !value.startsWith('/uploads/')) return null;
  const target = path.resolve(paths.uploadDir, value.slice('/uploads/'.length));
  return target.startsWith(paths.uploadDir + path.sep) ? target : null;
}
module.exports = { ...paths, runtimePaths, dataFile, resolveUpload };
