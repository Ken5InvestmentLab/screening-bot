-- CLOUD_MEMBER_DB only. No owner pilot, device, consent or daily delivery changes.
-- Persist each accepted button operation before contacting Discord or the provider.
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
