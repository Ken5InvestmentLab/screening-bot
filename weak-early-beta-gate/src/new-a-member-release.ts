import type { OperationalBuild } from './operational-readback';
import type { MemberTier } from './new-a-role-facade';

type WorkerVersion = { id?: string; tag?: string };
type PolicyRow = {
  revision: number;
  mode: string;
  source_commit: string;
  worker_version_id: string;
  canary_nonce: string | null;
  canary_subject_hmac: string | null;
  canary_free_subject_hmac: string | null;
};

const readPolicy = 'SELECT revision, mode, source_commit, worker_version_id, canary_nonce, canary_subject_hmac, canary_free_subject_hmac'
  + ' FROM new_a_member_release_policy WHERE singleton = 1';
const commit = /^[a-f0-9]{40}$/;
const version = /^[a-f0-9]{8}-(?:[a-f0-9]{4}-){3}[a-f0-9]{12}$/;
const hex256 = /^[a-f0-9]{64}$/;
const encoder = new TextEncoder();

function decodeHex64(value: string): Uint8Array<ArrayBuffer> {
  return Uint8Array.from({ length: 32 }, (_, i) => parseInt(value.slice(i * 2, i * 2 + 2), 16));
}

export type MemberReleaseScope = 'enabled' | 'canary' | 'continuity' | false;

export async function memberReleaseScope(
  db: Pick<D1Database, 'withSession'> | undefined,
  build: OperationalBuild,
  metadata: WorkerVersion | undefined,
  subject: string,
  tier: MemberTier = 'premium',
  viewContinuity = false,
): Promise<MemberReleaseScope> {
  const source = build.source_commit;
  const workerVersion = metadata?.id;
  if (!db || !workerVersion || !version.test(workerVersion) || metadata?.tag !== source
    || build.target.worker !== 'tentei-kyokuchi-cloud' || !commit.test(source) || !/^\d{17,20}$/.test(subject)) return false;

  try {
    // A fresh first-primary query on every authorization sees off and new policy revisions.
    const row = await db.withSession('first-primary').prepare(readPolicy).first<PolicyRow>();
    if (!row || !Number.isSafeInteger(row.revision) || row.revision < 1
      || !commit.test(row.source_commit) || !version.test(row.worker_version_id)) return false;
    if (row.source_commit !== source || row.worker_version_id !== workerVersion) {
      // OFF and canary retain their exact historical refusal. An enabled
      // predecessor is a publication cutover, never a different-login hint.
      if (row.mode !== 'enabled' || row.canary_nonce !== null || row.canary_subject_hmac !== null
        || row.canary_free_subject_hmac !== null) return false;
      return viewContinuity && await runnerContinuity(db, row, build, workerVersion) ? 'continuity' : false;
    }
    if (row.mode === 'enabled') return row.canary_nonce === null && row.canary_subject_hmac === null
      && row.canary_free_subject_hmac === null ? 'enabled' : false;
    if (row.mode !== 'canary' || typeof row.canary_nonce !== 'string' || !hex256.test(row.canary_nonce)
      || typeof row.canary_subject_hmac !== 'string' || !hex256.test(row.canary_subject_hmac)
      || typeof row.canary_free_subject_hmac !== 'string' || !hex256.test(row.canary_free_subject_hmac)
      || row.canary_subject_hmac === row.canary_free_subject_hmac) return false;

    const key = await crypto.subtle.importKey('raw', decodeHex64(row.canary_nonce), { name: 'HMAC', hash: 'SHA-256' }, false, ['verify']);
    const message = encoder.encode(JSON.stringify(['new-a-member-rollout-subject-v1', source, workerVersion, subject]));
    const target = tier === 'free' ? row.canary_free_subject_hmac : row.canary_subject_hmac;
    return await crypto.subtle.verify('HMAC', key, decodeHex64(target), message) ? 'canary' : false;
  } catch {
    return false;
  }
}

type RunnerTransition = {
  transition_kind: 'runner_only' | 'reviewed_worker';
  old_policy_revision: number; old_source_commit: string; old_worker_version_id: string;
  new_source_commit: string; new_worker_version_id: string;
  old_build_sha256: string; new_build_sha256: string;
  owner_database_id: string; member_database_id: string; state_database_id: string;
  approved_review_sha256: string; approval_message_sha256: string; unchanged_auth_sha256: string;
  starts_at_ms: number; expires_at_ms: number; projection_identity: string; projection_digest: string;
  selected_identity: string; selected_digest: string;
};
const readRunnerTransition = 'SELECT t.*, r.identity AS selected_identity, r.digest AS selected_digest'
  + ' FROM new_a_member_runner_transition t JOIN private_projection_ready r ON r.singleton = 1'
  + ' JOIN new_a_member_release_policy p ON p.singleton = 1'
  + " WHERE t.singleton = 1 AND p.mode = 'enabled' AND p.revision = t.old_policy_revision"
  + ' AND p.source_commit = t.old_source_commit AND p.worker_version_id = t.old_worker_version_id'
  + ' AND p.canary_nonce IS NULL AND p.canary_subject_hmac IS NULL AND p.canary_free_subject_hmac IS NULL';

async function runnerContinuity(db: Pick<D1Database, 'withSession'>, policy: PolicyRow,
  build: OperationalBuild, workerVersion: string): Promise<boolean> {
  try {
    const row = await db.withSession('first-primary').prepare(readRunnerTransition).first<RunnerTransition>();
    const now = Date.now();
    if (!row || row.old_policy_revision !== policy.revision || row.old_source_commit !== policy.source_commit
      || row.old_worker_version_id !== policy.worker_version_id || row.new_source_commit !== build.source_commit
      || row.new_worker_version_id !== workerVersion || row.old_source_commit === row.new_source_commit
      || row.old_worker_version_id === row.new_worker_version_id || !hex256.test(build.build_input_sha256)
      || !hex256.test(row.old_build_sha256) || row.new_build_sha256 !== build.build_input_sha256
      || !['runner_only','reviewed_worker'].includes(row.transition_kind)
      || (row.transition_kind === 'runner_only' && row.old_build_sha256 !== row.new_build_sha256)
      || (row.transition_kind === 'reviewed_worker' && row.old_build_sha256 === row.new_build_sha256)
      || build.target.database !== 'tentei-cloud-settings'
      || row.owner_database_id !== 'e0cdb3a7-b682-4db8-96ac-f2afcc9c23cb'
      || row.member_database_id !== 'b2dd18ff-3424-4132-8d38-f10596902d8a'
      || row.state_database_id !== '7f3ee8d9-f935-44c9-b27b-1f4166e27767'
      || !hex256.test(row.approved_review_sha256) || !hex256.test(row.approval_message_sha256)
      || !hex256.test(row.unchanged_auth_sha256)
      || !Number.isSafeInteger(row.starts_at_ms) || !Number.isSafeInteger(row.expires_at_ms)
      || row.expires_at_ms <= row.starts_at_ms || row.expires_at_ms - row.starts_at_ms > 90 * 60_000
      || now < row.starts_at_ms || now >= row.expires_at_ms
      || row.projection_identity !== row.selected_identity || !hex256.test(row.projection_digest)
      || row.projection_digest !== row.selected_digest) return false;
    // Re-read the ordinary policy after the independent transition lookup.
    // A concurrent OFF/canary/revision change wins before any response is served.
    const current = await db.withSession('first-primary').prepare(readPolicy).first<PolicyRow>();
    const stable = !!current && current.revision === policy.revision && current.mode === 'enabled'
      && current.source_commit === policy.source_commit && current.worker_version_id === policy.worker_version_id
      && current.canary_nonce === null && current.canary_subject_hmac === null && current.canary_free_subject_hmac === null;
    if (!stable) return false;
    const final = await db.withSession('first-primary').prepare(readRunnerTransition).first<RunnerTransition>();
    return !!final && JSON.stringify(final) === JSON.stringify(row) && Date.now() < row.expires_at_ms;
  } catch { return false; }
}
