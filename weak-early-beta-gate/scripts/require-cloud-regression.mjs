import { setTimeout as delay } from 'node:timers/promises';
import { pathToFileURL } from 'node:url';

const repository = 'Ken5InvestmentLab/screening-bot';
const branch = 'research/weak-early-beta';
const file = 'weak-early-beta-reliability.yml';

// The branch and deployment tag are pushed atomically. The branch run can
// appear after the tag run. No match is never permission to deploy.
export function acceptedRun(result, sha) {
  if (result.total_count === 0 && result.workflow_runs?.length === 0) return null;
  if (result.total_count !== 1 || result.workflow_runs?.length !== 1)
    throw Error('Missing or ambiguous Cloud regression identity');
  const [run] = result.workflow_runs;
  if (run.repository?.full_name !== repository || run.head_repository?.full_name !== repository ||
      run.path !== `.github/workflows/${file}` || run.event !== 'push' ||
      run.head_branch !== branch || run.head_sha !== sha || !Number.isSafeInteger(run.id) || run.id <= 0)
    throw Error('Cloud regression target differs');
  if (['queued', 'waiting', 'pending', 'requested', 'in_progress'].includes(run.status)) return null;
  if (run.status !== 'completed' || run.conclusion !== 'success')
    throw Error(`Cloud regression ${run.id} did not pass`);
  return run.id;
}

export async function requireRegression(env, get = fetch, wait = delay, attempts = 68) {
  const { GITHUB_SHA: sha, GITHUB_TOKEN: token } = env;
  if (env.GITHUB_REPOSITORY !== repository || !/^[0-9a-f]{40}$/.test(sha) || !token)
    throw Error('Expected a Cloud deployment commit and Actions read token');
  const query = new URLSearchParams({ branch, head_sha: sha, event: 'push', per_page: '2' });
  const url = `https://api.github.com/repos/${repository}/actions/workflows/${file}/runs?${query}`;
  for (let i = 0; i < attempts; i++) {
    if (i) await wait(15000);
    const response = await get(url, {
      headers: { Authorization: `Bearer ${token}`, Accept: 'application/vnd.github+json' },
      redirect: 'error', signal: AbortSignal.timeout(12000),
    });
    if (response.status >= 500 && response.status < 600) continue;
    if (response.status !== 200) throw Error(`Regression lookup failed (HTTP ${response.status})`);
    const run = acceptedRun(await response.json(), sha);
    if (run) return run;
  }
  throw Error('No successful Cloud regression in time');
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  console.log('Verified Cloud regression run', await requireRegression(process.env));
}
