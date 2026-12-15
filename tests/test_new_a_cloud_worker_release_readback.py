import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import call, patch

from weak_early_beta.new_a import cloud_worker_release_readback as reader
from weak_early_beta.new_a.files import atomic_write


VERSION = "00000000-0000-4000-8000-000000000019"
DEPLOYMENT = "10000000-0000-4000-8000-000000000019"
SOURCE = "a" * 40
ACTIVE = "b" * 64
TARGET = {
    "service": "tentei-kyokuchi-cloud", "binding": "CLOUD_DB",
    "database_name": "tentei-cloud-settings",
    "database_id": "e0cdb3a7-b682-4db8-96ac-f2afcc9c23cb",
}
APPROVED = {
    "schema": reader.RUNTIME_RELEASE_SCHEMA, "version_id": VERSION, "source_commit": SOURCE,
    "worker": TARGET["service"], "database": TARGET["database_name"], "tag": "cloud-deploy-fixture",
    "ci_run_id": 1234, "build_input_sha256": "c" * 64, "policy_sha256": "d" * 64,
}


def payload(deployment_id=DEPLOYMENT, versions=None, **other):
    return json.dumps({
        "id": deployment_id, "created_on": "2026-01-01T00:00:00Z", "strategy": "percentage",
        "versions": [{"version_id": VERSION, "percentage": 100}] if versions is None else versions,
        **other,
    }).encode()


class DeploymentStatusTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.repo = Path(folder.name).resolve()
        self.gate = self.repo / "weak-early-beta-gate"
        self.cli = self.gate / "node_modules/wrangler/bin/wrangler.js"
        self.cli.parent.mkdir(parents=True)
        self.cli.touch()
        self.config = self.gate / "wrangler.jsonc"
        self.config.write_text("{}", encoding="utf-8")
        self.node = str(self.repo / "fixture-node")
        Path(self.node).touch()
        (self.gate / ".env").write_text("CLOUDFLARE_API_TOKEN=fixture-db\n", encoding="utf-8")
        (self.gate / ".env.local").write_text("CF_API_KEY=fixture-key\n", encoding="utf-8")

    def test_unpublished_status_uses_only_user_login_and_keeps_original_d1_environment(self):
        overrides = {
            "CLOUDFLARE_ACCOUNT_ID": "fixture-account", "CLOUDFLARE_API_TOKEN": "fixture-db",
            "CF_API_TOKEN": "legacy", "CLOUDFLARE_EMAIL": "fixture@example.invalid", "CF_EMAIL": "legacy",
            "CLOUDFLARE_API_KEY": "fixture", "CF_API_KEY": "legacy", "DISCORD_TOKEN": "unrelated",
            "WRANGLER_TOKEN_URL": "https://example.invalid", "NODE_OPTIONS": "--env-file=.env",
            "CLOUDFLARE_API_BASE_URL": "https://example.invalid", "USERPROFILE": str(self.repo),
        }
        working_dirs = []

        def run(command, *, cwd, env, **options):
            working_dirs.append(Path(cwd))
            self.assertNotEqual(Path(cwd), self.gate)
            self.assertEqual(list(Path(cwd).iterdir()), [])
            self.assertEqual(command, [self.node, str(self.cli), "deployments", "status", "--config",
                                       str(self.config), "--env=", "--name", TARGET["service"], "--json"])
            self.assertEqual(env["USERPROFILE"], str(self.repo))
            self.assertEqual(env["CLOUDFLARE_ACCOUNT_ID"], "fixture-account")
            self.assertEqual(env["CLOUDFLARE_API_BASE_URL"], "https://api.cloudflare.com/client/v4")
            self.assertEqual(env["CI"], "true")
            self.assertEqual(options["stdin"], subprocess.DEVNULL)
            for key in overrides.keys() - {"USERPROFILE", "CLOUDFLARE_ACCOUNT_ID", "CLOUDFLARE_API_BASE_URL"}:
                self.assertNotIn(key, env)
            self.assertEqual(os.environ["CLOUDFLARE_API_TOKEN"], "fixture-db")
            return subprocess.CompletedProcess(command, 0, payload(), b"")

        with patch.dict(os.environ, overrides), patch.object(reader.subprocess, "run", side_effect=run):
            self.assertEqual(reader.deployment_status(self.repo, self.node, unpublished_recovery=True), payload())
            self.assertTrue(all(os.environ.get(key) == value for key, value in overrides.items()))
        self.assertEqual(len(working_dirs), 1)
        self.assertFalse(working_dirs[0].exists())

    def test_normal_query_keeps_gate_and_configured_environment(self):
        with patch.dict(os.environ, {"CLOUDFLARE_API_TOKEN": "fixture-db"}), patch.object(
                reader.subprocess, "run", return_value=subprocess.CompletedProcess([], 0, payload(), b"")) as run:
            self.assertEqual(reader.deployment_status(self.repo, self.node), payload())
        self.assertEqual(run.call_args.kwargs["cwd"], self.gate)
        self.assertEqual(run.call_args.kwargs["env"]["CLOUDFLARE_API_TOKEN"], "fixture-db")

    def test_recovery_refusal_does_not_retry_or_reuse_d1_credentials(self):
        failed = subprocess.CompletedProcess([], 1, payload(), b"No access to the specified resource")
        with patch.object(reader.subprocess, "run", return_value=failed) as run:
            with self.assertRaises(PermissionError):
                reader.deployment_status(self.repo, self.node, unpublished_recovery=True)
        run.assert_called_once()
        self.assertFalse(Path(run.call_args.kwargs["cwd"]).exists())

    def test_recovery_requires_the_configured_absolute_node_and_exact_config(self):
        with patch.object(reader.subprocess, "run") as run:
            with self.assertRaisesRegex(ValueError, "Canonical"):
                reader.deployment_status(self.repo, "node", unpublished_recovery=True)
            self.config.unlink()
            with self.assertRaisesRegex(ValueError, "Canonical"):
                reader.deployment_status(self.repo, self.node, unpublished_recovery=True)
        run.assert_not_called()


class CloudWorkerReleaseReadbackTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.repo = Path(folder.name).resolve()
        atomic_write(self.repo / ".cache/weak_early_beta/daily-runner.config.json", {"nodePath": "fixture-node"})
        for name, value in {"target": TARGET, "head": SOURCE}.items():
            patcher = patch.object(reader.acceptance, name, return_value=value)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.addMock("deployment_status", return_value=payload(author_email="synthetic@example.invalid"))
        self.addMock("WranglerD1")
        self.addMock("read_active_metadata", return_value=({"revision": 4}, {}, ACTIVE))
        self.addMock("observe_normal_response", return_value="e" * 64)

    def addMock(self, name, **kwargs):
        patcher = patch.object(reader, name, **kwargs)
        setattr(self, name, patcher.start())
        self.addCleanup(patcher.stop)

    def test_observes_two_deployment_samples_and_nonce_bound_primary_generation(self):
        result = reader.read_active_production_release(self.repo, APPROVED)
        self.assertEqual(result["deployment_id"], DEPLOYMENT)
        self.assertEqual(result["version_id"], VERSION)
        self.assertEqual(result["live_traffic_percent"], 100)
        self.assertEqual(result["active_owner_sha256"], ACTIVE)
        self.assertNotIn("example.invalid", str(result))
        self.assertEqual(self.deployment_status.call_count, 2)
        self.assertEqual(self.read_active_metadata.call_count, 2)
        self.assertTrue(self.WranglerD1.call_args.kwargs["require_primary"])
        self.observe_normal_response.assert_called_once_with(
            source=SOURCE, version_id=VERSION, build_input_sha256="c" * 64,
            policy_sha256="d" * 64, active=ACTIVE,
        )

    def test_refused_or_split_deployment_blocks_before_reading_d1(self):
        self.deployment_status.side_effect = PermissionError("Production deployment read refused")
        with self.assertRaises(PermissionError):
            reader.read_active_production_release(self.repo, APPROVED)
        self.deployment_status.side_effect = None
        self.deployment_status.return_value = payload(versions=[{"version_id": VERSION, "percentage": 99}])
        with self.assertRaisesRegex(ValueError, "single active version"):
            reader.read_active_production_release(self.repo, APPROVED)
        self.WranglerD1.assert_not_called()

    def test_known_version_reuse_under_a_changed_deployment_is_not_confirmation(self):
        self.deployment_status.side_effect = [payload(), payload("20000000-0000-4000-8000-000000000019")]
        with self.assertRaisesRegex(ValueError, "deployment changed"):
            reader.read_active_production_release(self.repo, APPROVED)

    def test_unpublished_requires_both_isolated_samples_with_the_full_primary_challenge(self):
        result = reader.read_active_production_release(self.repo, APPROVED, unpublished_recovery=True)
        self.assertEqual(result["active_owner_sha256"], ACTIVE)
        self.assertEqual(self.deployment_status.call_args_list, [
            call(self.repo, "fixture-node", unpublished_recovery=True),
            call(self.repo, "fixture-node", unpublished_recovery=True),
        ])
        self.assertTrue(self.WranglerD1.call_args.kwargs["require_primary"])
        self.assertEqual(self.read_active_metadata.call_count, 2)
        self.observe_normal_response.assert_called_once_with(
            source=SOURCE, version_id=VERSION, build_input_sha256="c" * 64,
            policy_sha256="d" * 64, active=ACTIVE,
        )

    def test_second_recovery_sample_cannot_be_skipped_on_permission_failure(self):
        self.deployment_status.side_effect = [payload(), PermissionError("refused")]
        with self.assertRaises(PermissionError):
            reader.read_active_production_release(self.repo, APPROVED, unpublished_recovery=True)
        self.assertEqual(self.deployment_status.call_count, 2)
        self.assertEqual(self.read_active_metadata.call_count, 2)

    def test_owner_generation_drift_stops_before_the_second_provider_read(self):
        self.read_active_metadata.side_effect = [
            ({"revision": 4}, {}, ACTIVE), ({"revision": 5}, {}, "f" * 64),
        ]
        with self.assertRaisesRegex(ValueError, "generation changed"):
            reader.read_active_production_release(self.repo, APPROVED)
        self.deployment_status.assert_called_once()
