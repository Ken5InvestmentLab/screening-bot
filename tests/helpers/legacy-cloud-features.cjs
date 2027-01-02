// Test-only snapshots of the pre-retirement Cloud contract (1966c49).
// Deployed code never imports this helper. Tests opt in explicitly.
const fs = require('node:fs');
const path = require('node:path');
const sourceRoot = path.resolve(__dirname, '../../weak-early-beta-gate/src');
const fixtureRoot = path.resolve(__dirname, '../fixtures/legacy-cloud-features');
const names = new Set(['cloud-api', 'index', 'cloud-push', 'cloud-push-dispatch', 'cloud-push-scheduler', 'new-a-owner-notice-queue', 'new-a-member-services', 'new-a-member-storage', 'new-a-role-integration']);

function legacyFile(filename) {
  const resolved = path.resolve(filename);
  const name = path.basename(resolved, '.ts');
  return path.dirname(resolved) === sourceRoot && resolved.endsWith('.ts') && names.has(name)
    ? path.join(fixtureRoot, name + '.ts.fixture') : null;
}
function readCloudSource(filename, legacy = false) {
  return fs.readFileSync((legacy && legacyFile(filename)) || filename, 'utf8');
}
function legacyCloudPlugin() {
  return { name: 'isolated-legacy-cloud-contract', setup(build) {
    build.onLoad({ filter: /[.]ts$/ }, args => {
      const fixture = legacyFile(args.path);
      if (!fixture) return null;
      return { contents: fs.readFileSync(fixture, 'utf8'), loader: 'ts', resolveDir: path.dirname(args.path) };
    });
  } };
}
module.exports = { readCloudSource, legacyCloudPlugin };
