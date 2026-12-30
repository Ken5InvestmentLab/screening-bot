-- Optional, finite reviewed overlap. The ordinary policy remains authoritative.
-- This row is issued only after exact source/CI/upload/primary/owner review.
CREATE TABLE new_a_member_runner_transition (
  singleton INTEGER PRIMARY KEY CHECK (singleton = 1),
  transition_kind TEXT NOT NULL CHECK (transition_kind IN ('runner_only', 'reviewed_worker')),
  old_policy_revision INTEGER NOT NULL CHECK (typeof(old_policy_revision) = 'integer' AND old_policy_revision > 0),
  old_source_commit TEXT NOT NULL CHECK (length(old_source_commit) = 40 AND old_source_commit NOT GLOB '*[^0-9a-f]*'),
  old_worker_version_id TEXT NOT NULL CHECK (length(old_worker_version_id) = 36),
  new_source_commit TEXT NOT NULL CHECK (length(new_source_commit) = 40 AND new_source_commit NOT GLOB '*[^0-9a-f]*' AND new_source_commit <> old_source_commit),
  new_worker_version_id TEXT NOT NULL CHECK (length(new_worker_version_id) = 36 AND new_worker_version_id <> old_worker_version_id),
  old_build_sha256 TEXT NOT NULL CHECK (length(old_build_sha256) = 64 AND old_build_sha256 NOT GLOB '*[^0-9a-f]*'),
  new_build_sha256 TEXT NOT NULL CHECK (length(new_build_sha256) = 64 AND new_build_sha256 NOT GLOB '*[^0-9a-f]*'),
  owner_database_id TEXT NOT NULL CHECK (owner_database_id = 'e0cdb3a7-b682-4db8-96ac-f2afcc9c23cb'),
  member_database_id TEXT NOT NULL CHECK (member_database_id = 'b2dd18ff-3424-4132-8d38-f10596902d8a'),
  state_database_id TEXT NOT NULL CHECK (state_database_id = '7f3ee8d9-f935-44c9-b27b-1f4166e27767'),
  approved_review_sha256 TEXT NOT NULL CHECK (length(approved_review_sha256) = 64 AND approved_review_sha256 NOT GLOB '*[^0-9a-f]*'),
  approval_message_sha256 TEXT NOT NULL CHECK (length(approval_message_sha256) = 64 AND approval_message_sha256 NOT GLOB '*[^0-9a-f]*'),
  unchanged_auth_sha256 TEXT NOT NULL CHECK (length(unchanged_auth_sha256) = 64 AND unchanged_auth_sha256 NOT GLOB '*[^0-9a-f]*'),
  starts_at_ms INTEGER NOT NULL CHECK (typeof(starts_at_ms) = 'integer' AND starts_at_ms > 0),
  expires_at_ms INTEGER NOT NULL CHECK (typeof(expires_at_ms) = 'integer' AND expires_at_ms > starts_at_ms AND expires_at_ms - starts_at_ms <= 5400000),
  projection_identity TEXT NOT NULL CHECK (json_valid(projection_identity)),
  projection_digest TEXT NOT NULL CHECK (length(projection_digest) = 64 AND projection_digest NOT GLOB '*[^0-9a-f]*'),
  CHECK ((transition_kind = 'runner_only' AND new_build_sha256 = old_build_sha256)
    OR (transition_kind = 'reviewed_worker' AND new_build_sha256 <> old_build_sha256))
);
