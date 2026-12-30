import fs from 'node:fs';
import { randomUUID } from 'node:crypto';

const timestamp = () => new Date().toISOString();
const message = () => 'notification outcome requires independent reconciliation';
const preserve = (file, record) => {
  const fd = fs.openSync(file, 'wx', 0o600);
  try { fs.writeFileSync(fd, JSON.stringify(record, null, 2) + '\n'); fs.fsyncSync(fd); }
  finally { fs.closeSync(fd); }
};

// This journal coordinates already-authorized transports. It cannot authorize a
// source, publication, recipient or retry. Each transport retains its own checks.
export async function dispatchPreparedNotifications({ file, boundarySha256, channels, verifyCommon, now = timestamp }) {
  if (!/^[a-f0-9]{64}$/.test(boundarySha256) || !channels ||
      Object.keys(channels).sort().join(',') !== 'discord,web_push' || typeof verifyCommon !== 'function') throw Error('Invalid notification dispatch contract');
  const record = { schema: 'NEW_A_PARALLEL_NOTICE_DISPATCH_V1', boundary_sha256: boundarySha256,
    created_at: now(), go_at: null, completed_at: null, start_spread_ms: null, timing_kind: 'prepared_adapter_invocation', status: 'PREPARING', channels: {} };
  // A retained invocation must be reconciled through its authoritative transport
  // histories. Never reuse an ATTEMPTED journal as permission for another send.
  preserve(file, record);
  const save = () => {
    const tmp = file + '.tmp-' + randomUUID();
    try { preserve(tmp, record); fs.renameSync(tmp, file); }
    finally { if (fs.existsSync(tmp)) fs.unlinkSync(tmp); }
  };
  const prepared = {};
  await Promise.allSettled(Object.entries(channels).map(async ([name, transport]) => {
    const state = record.channels[name] = { prepared_at: null, started_at: null, completed_at: null, status: 'PREPARING' };
    try {
      const value = await transport.prepare();
      if (!['pending', 'complete', 'unknown', 'disabled'].includes(value?.status)) throw Error('Unverified notification preparation');
      prepared[name] = value;
      Object.assign(state, { status: value.status, prepared_at: now(), preparation: value.receipt ?? null });
    } catch (error) {
      if (error?.commonBlocked === true) record.common_failure = message(error);
      Object.assign(state, { status: 'failed', prepared_at: now(), error: message(error) });
    }
    save();
  }));
  try { await verifyCommon(); } catch (error) { record.common_failure = message(error); }
  if (record.common_failure) {
    for (const state of Object.values(record.channels)) if (state.status === 'pending') state.status = 'blocked';
    record.status = 'COMMON_BLOCKED'; record.ok = false; record.completed_at = now(); save(); return record;
  }
  record.status = 'ATTEMPTED'; record.go_at = now(); save();
  await Promise.allSettled(Object.entries(channels).map(async ([name, transport]) => {
    const state = record.channels[name];
    if (prepared[name]?.status !== 'pending') return;
    state.status = 'ATTEMPTED'; state.started_at = now(); save();
    try {
      const result = await transport.send(prepared[name]);
      if (!result || !['complete', 'disabled', 'unknown'].includes(result.status)) throw Error('Unverified notification completion');
      Object.assign(state, { status: result.status, result: result.receipt ?? null });
    } catch (error) { Object.assign(state, { status: 'unknown', error: message(error) }); }
    finally { state.completed_at = now(); save(); }
  }));
  const starts = Object.values(record.channels).map(c => c.started_at).filter(Boolean).map(Date.parse);
  record.start_spread_ms = starts.length === 2 ? Math.abs(starts[0] - starts[1]) : null;
  record.completed_at = now();
  record.status = Object.values(record.channels).every(c => ['complete', 'disabled'].includes(c.status)) ? 'COMPLETE' : 'RECONCILE_REQUIRED';
  record.ok = record.status === 'COMPLETE';
  save();
  return record;
}
