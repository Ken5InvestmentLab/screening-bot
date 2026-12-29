-- CLOUD_MEMBER_STATE_DB only. This is a new, empty D1 with no projection data.
-- Keep consent off by default. A separate, verified cutover preserves existing rows.
CREATE TABLE new_a_member_settings (
  scope TEXT PRIMARY KEY NOT NULL CHECK (length(scope) = 64),
  revision INTEGER NOT NULL CHECK (revision >= 1),
  trial_json TEXT NOT NULL CHECK (json_valid(trial_json)),
  view_json TEXT NOT NULL CHECK (json_valid(view_json)),
  requested_at TEXT NOT NULL
);

CREATE TABLE new_a_member_results (
  scope TEXT PRIMARY KEY NOT NULL REFERENCES new_a_member_settings(scope),
  settings_revision INTEGER NOT NULL CHECK (settings_revision >= 1),
  dataset_id TEXT NOT NULL,
  dataset_revision INTEGER NOT NULL CHECK (dataset_revision >= 1),
  as_of TEXT NOT NULL,
  source_version TEXT NOT NULL CHECK (length(source_version) = 64),
  metrics_json TEXT NOT NULL CHECK (json_valid(metrics_json))
);

CREATE TABLE new_a_push_gate (
  singleton INTEGER PRIMARY KEY CHECK (singleton = 1),
  phase TEXT NOT NULL CHECK (phase IN ('off', 'owner_test', 'paid')),
  revision INTEGER NOT NULL CHECK (revision >= 0),
  updated_at_ms INTEGER NOT NULL CHECK (updated_at_ms >= 0)
);
INSERT INTO new_a_push_gate(singleton,phase,revision,updated_at_ms) VALUES(1,'off',0,0);

CREATE TABLE new_a_push_devices (
  device_hash TEXT PRIMARY KEY NOT NULL CHECK (length(device_hash) = 64 AND device_hash NOT GLOB '*[^0-9a-f]*'),
  scope TEXT NOT NULL CHECK (length(scope) = 64 AND scope NOT GLOB '*[^0-9a-f]*'),
  sealed TEXT NOT NULL,
  vapid_hash TEXT NOT NULL CHECK (length(vapid_hash) = 64 AND vapid_hash NOT GLOB '*[^0-9a-f]*'),
  revision INTEGER NOT NULL CHECK (revision >= 1),
  enabled INTEGER NOT NULL CHECK (enabled IN (0,1)),
  choices_json TEXT NOT NULL CHECK (json_valid(choices_json) AND json_type(choices_json) = 'object'),
  enrolled_at_ms INTEGER NOT NULL CHECK (enrolled_at_ms > 0),
  updated_at_ms INTEGER NOT NULL CHECK (updated_at_ms >= enrolled_at_ms),
  expires_at_ms INTEGER,
  revoked_at_ms INTEGER,
  test_device INTEGER NOT NULL DEFAULT 0 CHECK (test_device IN (0,1)),
  CHECK ((revoked_at_ms IS NULL AND length(sealed) > 0)
    OR (revoked_at_ms IS NOT NULL AND enabled = 0 AND sealed = ''))
);
CREATE UNIQUE INDEX new_a_push_single_owner ON new_a_push_devices(test_device) WHERE test_device = 1;
CREATE INDEX new_a_push_active ON new_a_push_devices(enabled,device_hash) WHERE revoked_at_ms IS NULL;

-- The transport result and device observations can arrive in either order.
-- Only the digest of the handset proof is retained.
CREATE TABLE new_a_push_test (
  singleton INTEGER PRIMARY KEY CHECK (singleton = 1),
  device_hash TEXT NOT NULL REFERENCES new_a_push_devices(device_hash),
  scope TEXT NOT NULL CHECK (length(scope) = 64 AND scope NOT GLOB '*[^0-9a-f]*'),
  proof_hash TEXT NOT NULL UNIQUE CHECK (length(proof_hash) = 64 AND proof_hash NOT GLOB '*[^0-9a-f]*'),
  status TEXT NOT NULL CHECK (status IN ('reserved','held','accepted','expired','rejected','unknown')),
  reason TEXT NOT NULL CHECK (length(reason) BETWEEN 1 AND 100 AND reason NOT GLOB '*[^0-9a-z_]*'),
  reserved_at_ms INTEGER NOT NULL CHECK (reserved_at_ms > 0),
  accepted_at_ms INTEGER,
  received_at_ms INTEGER,
  displayed_at_ms INTEGER,
  display_failed_at_ms INTEGER,
  clicked_at_ms INTEGER,
  CHECK ((status = 'accepted') = (accepted_at_ms IS NOT NULL)),
  CHECK (accepted_at_ms IS NULL OR accepted_at_ms >= reserved_at_ms),
  CHECK (received_at_ms IS NULL OR received_at_ms >= reserved_at_ms),
  CHECK (displayed_at_ms IS NULL OR displayed_at_ms >= reserved_at_ms),
  CHECK (display_failed_at_ms IS NULL OR display_failed_at_ms >= reserved_at_ms),
  CHECK (clicked_at_ms IS NULL OR clicked_at_ms >= reserved_at_ms)
);

CREATE TABLE new_a_push_batches (
  token_hash TEXT PRIMARY KEY NOT NULL CHECK (length(token_hash) = 64 AND token_hash NOT GLOB '*[^0-9a-f]*'),
  created_at_ms INTEGER NOT NULL CHECK (created_at_ms > 0),
  expires_at_ms INTEGER NOT NULL CHECK (expires_at_ms > created_at_ms AND expires_at_ms <= created_at_ms + 180000),
  used_at_ms INTEGER,
  worker_version TEXT NOT NULL CHECK (length(worker_version) = 36),
  source_commit TEXT NOT NULL CHECK (length(source_commit) = 40 AND source_commit NOT GLOB '*[^0-9a-f]*'),
  gate_revision INTEGER NOT NULL CHECK (gate_revision > 0),
  plan_json TEXT NOT NULL CHECK (json_valid(plan_json) AND json_type(plan_json) = 'object'),
  devices_json TEXT NOT NULL CHECK (json_valid(devices_json) AND json_type(devices_json) = 'array'
    AND json_array_length(devices_json) BETWEEN 1 AND 3)
);

CREATE TABLE new_a_push_deliveries (
  device_hash TEXT NOT NULL REFERENCES new_a_push_devices(device_hash),
  as_of TEXT NOT NULL CHECK (length(as_of) = 10),
  token_hash TEXT NOT NULL REFERENCES new_a_push_batches(token_hash),
  device_revision INTEGER NOT NULL CHECK (device_revision >= 1),
  selection_revision INTEGER NOT NULL CHECK (selection_revision >= 0),
  status TEXT NOT NULL CHECK (status IN ('reserved','suppressed','accepted','expired','rejected','unknown')),
  updated_at_ms INTEGER NOT NULL CHECK (updated_at_ms > 0),
  PRIMARY KEY(device_hash,as_of)
);
CREATE INDEX new_a_push_uncertain ON new_a_push_deliveries(as_of) WHERE status IN ('reserved','unknown');

CREATE TABLE new_a_push_self_tests (
  device_hash TEXT NOT NULL REFERENCES new_a_push_devices(device_hash),
  seq INTEGER NOT NULL CHECK (typeof(seq) = 'integer' AND seq BETWEEN 1 AND 9007199254740991),
  scope TEXT NOT NULL CHECK (length(scope) = 64 AND scope NOT GLOB '*[^0-9a-f]*'),
  device_revision INTEGER NOT NULL CHECK (device_revision >= 1),
  gate_revision INTEGER NOT NULL CHECK (gate_revision >= 1),
  proof_hash TEXT NOT NULL UNIQUE CHECK (length(proof_hash) = 64 AND proof_hash NOT GLOB '*[^0-9a-f]*'),
  status TEXT NOT NULL CHECK (status IN ('reserved','held','accepted','expired','rejected','unknown')),
  reason TEXT NOT NULL CHECK (length(reason) BETWEEN 1 AND 100 AND reason NOT GLOB '*[^0-9a-z_]*'),
  reserved_at_ms INTEGER NOT NULL CHECK (reserved_at_ms > 0),
  accepted_at_ms INTEGER,
  received_at_ms INTEGER,
  displayed_at_ms INTEGER,
  display_failed_at_ms INTEGER,
  clicked_at_ms INTEGER,
  PRIMARY KEY (device_hash,seq),
  CHECK ((status = 'accepted') = (accepted_at_ms IS NOT NULL)),
  CHECK (accepted_at_ms IS NULL OR accepted_at_ms >= reserved_at_ms),
  CHECK (received_at_ms IS NULL OR received_at_ms >= reserved_at_ms),
  CHECK (displayed_at_ms IS NULL OR displayed_at_ms >= reserved_at_ms),
  CHECK (display_failed_at_ms IS NULL OR display_failed_at_ms >= reserved_at_ms),
  CHECK (clicked_at_ms IS NULL OR clicked_at_ms >= reserved_at_ms),
  CHECK (display_failed_at_ms IS NULL OR (displayed_at_ms IS NULL AND clicked_at_ms IS NULL))
);
