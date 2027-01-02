// The existing task-entry exclusive file, shared with analysis-only recovery.
import fs from 'node:fs';
import path from 'node:path';
import { createHash, randomUUID } from 'node:crypto';

export function acquireTaskEntryArbitration(runtime, owner) {
  const file = path.join(runtime, 'task-entry.lock');
  const record = typeof owner === 'string' ? owner : {
    schema:'CLOUD_TASK_ENTRY_ARBITRATION_V1', owner_kind:owner.kind,
    pid:process.pid, nonce:randomUUID(), started_at:new Date().toISOString(),
  };
  if (typeof owner !== 'string' && !['RETAINED_FUNDAMENTAL_RECOVERY','RETAINED_LATE_NOTIFICATION','RETAINED_LATE_MEMBER_PUSH'].includes(owner.kind)) throw Error('Unknown task arbitration owner');
  const bytes = Buffer.from(typeof record === 'string' ? record : JSON.stringify(record) + '\n');
  const fd = fs.openSync(file, 'wx');
  try { fs.writeFileSync(fd, bytes); fs.fsyncSync(fd); }
  catch (error) { fs.closeSync(fd); throw error; } // Unknown partial lock is retained.
  let released = false;
  return {file, sha256:createHash('sha256').update(bytes).digest('hex'), record,
    assertOwner() {
      if (released || fs.lstatSync(file).isSymbolicLink() || !fs.readFileSync(file).equals(bytes)) {
        throw Error('Task-entry arbitration ownership changed; preserve the current lock');
      }
    },
    release() {
      try { this.assertOwner(); }
      catch (error) { fs.closeSync(fd); released = true; throw error; }
      fs.closeSync(fd); fs.unlinkSync(file); released = true;
    }};
}

export function assertNoFundamentalOwner(runtime) {
  if (['fundamental-recovery.lock', 'fundamental-correction.lock'].some(name => fs.existsSync(path.join(runtime, name)))) {
    throw Error('A Cloud research owner exists; observe its lease without replaying the daily');
  }
  const guard = path.join(runtime, 'task-entry.lock');
  if (fs.existsSync(guard)) {
    const raw = fs.readFileSync(guard, 'utf8');
    if (raw.trim().startsWith('{')) {
      const owner = JSON.parse(raw);
      if (owner.owner_kind === 'RETAINED_FUNDAMENTAL_RECOVERY') throw Error('A retained research owner holds launch arbitration');
      throw Error('Unknown launch arbitration must be reconciled without starting a daily');
    }
  }
}
