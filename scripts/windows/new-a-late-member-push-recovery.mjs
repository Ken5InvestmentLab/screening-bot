// Recover only the still-current, already-published member generation.
import fs from 'node:fs';
import path from 'node:path';
import { spawn } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import { parseArgs } from 'node:util';
import { acquireTaskEntryArbitration } from './task-entry-arbitration.mjs';
import { loadDotEnv } from './weak-early-beta-daily-runner.mjs';

const read = file => JSON.parse(fs.readFileSync(file, 'utf8').replace(/^\uFEFF/, ''));
const check = (ok, why) => { if (!ok) throw Error(why); };

function invoke(exe, args, cwd, env) {
  return new Promise((resolve, reject) => {
    const child = spawn(exe, args, { cwd, env, windowsHide: true, stdio: ['ignore', 'pipe', 'ignore'] });
    let output = '';
    let overflow = false;
    child.stdout.on('data', chunk => {
      if (output.length + chunk.length > 16384) overflow = true;
      else output += chunk.toString('utf8');
    });
    child.on('error', reject);
    // Do not interrupt an owner that may already have sent a notification.
    child.on('close', code => {
      try {
        check(code === 0 && !overflow, 'Member push outcome requires reconciliation');
        resolve(JSON.parse(output));
      } catch (error) { reject(error); }
    });
  });
}

export async function recoverLateMemberPush({ repo, inspect }) {
  repo = fs.realpathSync(repo);
  const config = read(path.join(repo, '.cache/weak_early_beta/daily-runner.config.json'));
  const runtime = fs.realpathSync(config.runtimeDir);
  check(fs.realpathSync(config.repoPath) === repo && runtime.startsWith(repo + path.sep),
    'Canonical member runtime required');
  const env = { ...process.env };
  loadDotEnv(env, path.join(repo, '.env'));
  loadDotEnv(env, path.join(repo, 'weak-early-beta-gate/.env'));
  const args = ['-B', '-m', 'weak_early_beta.new_a.member_push_late_recovery', '--runtime', runtime];
  if (inspect) return invoke(config.pythonPath, [...args, '--inspect'], repo, env);
  check(!['daily.lock', 'fundamental-recovery.lock', 'fundamental-correction.lock']
    .some(name => fs.existsSync(path.join(runtime, name))), 'Another Cloud owner exists');
  const owner = acquireTaskEntryArbitration(runtime, { kind: 'RETAINED_LATE_MEMBER_PUSH' });
  try {
    owner.assertOwner();
    const result = await invoke(config.pythonPath, [...args, '--arbitration-sha256', owner.sha256], repo, env);
    owner.assertOwner();
    check(['verified', 'already-accounted'].includes(result.status), 'Member push requires reconciliation');
    return result;
  } finally { owner.release(); }
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  const { values } = parseArgs({ options: { inspect: { type: 'boolean' }, execute: { type: 'boolean' } } });
  check(Boolean(values.inspect) !== Boolean(values.execute), 'Choose --inspect or --execute');
  recoverLateMemberPush({
    repo: path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../..'), inspect: Boolean(values.inspect),
  }).then(value => console.log(JSON.stringify(value))).catch(() => {
    console.error('Member push outcome requires reconciliation; do not replay.');
    process.exitCode = 1;
  });
}
