import copy
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from weak_early_beta.new_a import member_release_source_review as review
from weak_early_beta.new_a.approval_git import approval_blobs


BEFORE = "a" * 40
AFTER = "b" * 40
OLD_ENTRY = b"""import { passiveObservationSink } from './owner-observation-d1';
  async fetch(request, env) {
    const denied = await ownerOnlyGate(request, env);
    if (denied) return denied;
    return ownerOnlyContents(request);
  }
"""


class MarketCalendarSuccessorTests(unittest.TestCase):
    def test_new_schema_is_exact_and_uses_current_live_database(self):
        self.assertEqual(review._MARKET_CALENDAR_BASELINE, 'cbecb37503410489fe415aee438009a23d347b5a')
        self.assertEqual(review._MARKET_CALENDAR_ADDITIONS, {'weak_early_beta/new_a/market_calendar.py', 'tests/test_new_a_market_calendar.py'})
        self.assertFalse(review._MARKET_CALENDAR_PRODUCT_PATHS & (review.acceptance.AUTH_FILES | {review.CONFIG}))
        paths = review._MARKET_CALENDAR_PRODUCT_PATHS | review._SUCCESSOR_REVIEW_PATHS
        parent = b'parent ' + review._MARKET_CALENDAR_BASELINE.encode() + b'\n\nfixture'
        with (patch.object(review, 'git', return_value=parent),
              patch.object(review, '_successor_paths', return_value=paths),
              patch.object(review, '_product_digest', return_value=review._MARKET_CALENDAR_PRODUCT_SHA256)):
            result = review._member_successor(Path('.'), review._MARKET_CALENDAR_BASELINE, AFTER)
        self.assertEqual(result['schema'], review.MARKET_CALENDAR_REVIEW_SCHEMA)
        self.assertEqual(result['member_database_id'], review.LIVE_VIEW_BINDING['database_id'])

    def test_changed_scope_or_unpinned_product_is_rejected(self):
        with (patch.object(review, '_MARKET_CALENDAR_PRODUCT_SHA256', None),
              self.assertRaisesRegex(ValueError, 'not pinned')):
            review._member_successor(Path('.'), review._MARKET_CALENDAR_BASELINE, AFTER)


class ContinuitySourceReviewTests(unittest.TestCase):
    def test_internal_stage_requires_exact_scope_and_excludes_deferred_ui_and_procedure(self):
        parent=b'parent '+review._CONTINUITY_BASELINE.encode()+b'\n\nfixture'
        expected=review._INTERNAL_CONTINUITY_PRODUCT_PATHS|review._SUCCESSOR_REVIEW_PATHS
        self.assertFalse(any(p.startswith(('weak-early-beta-gate/scripts/new-a-ui-source/',
            'scripts/windows/cloud-premium-references/')) for p in expected))
        self.assertFalse(review._INTERNAL_CONTINUITY_PRODUCT_PATHS & (review.acceptance.AUTH_FILES|{review.CONFIG}))
        with (patch.object(review,'git',return_value=parent),patch.object(review,'_successor_paths',return_value=expected),
              patch.object(review,'_product_digest',return_value=review._INTERNAL_CONTINUITY_PRODUCT_SHA256)):
            result=review._member_successor(Path('.'),review._CONTINUITY_BASELINE,AFTER)
        self.assertEqual(result['schema'],review.INTERNAL_CONTINUITY_REVIEW_SCHEMA)
        self.assertTrue(result['internal_only'] and result['frontend_blobs_unchanged'] and result['shared_research_procedure_unchanged'])
        self.assertEqual(result['independent_detection_repair_component'],'fe8a5843aba2c9414a3c01c3e5d73e0e92656e1c')
        with (patch.object(review,'git',return_value=parent),patch.object(review,'_successor_paths',return_value=expected),
              patch.object(review,'_product_digest',return_value='f'*64),self.assertRaisesRegex(ValueError,'reviewed bytes')):
            review._member_successor(Path('.'),review._CONTINUITY_BASELINE,AFTER)
        for addition in ['index.js','weak-early-beta-gate/scripts/new-a-ui-source/assets/member-settings.js',
            'scripts/windows/cloud-premium-references/FUNDAMENTAL_RESEARCH_PROCEDURE.md']:
            with (self.subTest(addition=addition),patch.object(review,'git',return_value=parent),
                  patch.object(review,'_successor_paths',return_value=expected|{addition}),self.assertRaisesRegex(ValueError,'source scope')):
                review._member_successor(Path('.'),review._CONTINUITY_BASELINE,AFTER)

    def test_continuity_never_accepts_unpinned_or_widened_source_scope(self):
        with patch.object(review,'_CONTINUITY_PRODUCT_SHA256',None),self.assertRaisesRegex(ValueError,'not pinned'):
            review._member_successor(Path('.'),review._CONTINUITY_BASELINE,AFTER)
        parent=b'parent '+review._CONTINUITY_BASELINE.encode()+b'\n\nfixture'
        forbidden=review._CONTINUITY_PRODUCT_PATHS|review._SUCCESSOR_REVIEW_PATHS|{'index.js'}
        with (patch.object(review,'_CONTINUITY_PRODUCT_SHA256','f'*64),patch.object(review,'git',return_value=parent),
            patch.object(review,'_successor_paths',return_value=forbidden),self.assertRaisesRegex(ValueError,'source scope')):
            review._member_successor(Path('.'),review._CONTINUITY_BASELINE,AFTER)
        self.assertFalse(review._CONTINUITY_PRODUCT_PATHS & review.acceptance.AUTH_FILES)

NEW_ENTRY = (b"import {memberRouteCandidate} from './new-a-role-integration';\n" + OLD_ENTRY).replace(
    b"if (denied) return denied;",
    b"if (denied) return (await memberRouteCandidate(request, env, denied, operationalBuild)) ?? denied;",
)


def state_storage_config_pair(audience="tiered"):
    config = {
        "name": review.acceptance.SERVICE,
        "d1_databases": [{"binding": "CLOUD_DB", "database_name": "fixture-owner"}, review.MEMBER_BINDING],
        "vars": {"CLOUD_MEMBER_VIEW_ENABLED": "true", "CLOUD_MEMBER_AUDIENCE": audience},
        "env": {"preview": {"d1_databases": []}},
    }
    before = json.dumps(config, indent=2).encode()
    config["d1_databases"].append({
        "binding": "CLOUD_MEMBER_STATE_DB",
        "database_name": "tentei-cloud-member-state",
        "database_id": "7f3ee8d9-f935-44c9-b27b-1f4166e27767",
        "remote": False,
        "migrations_dir": "member-state-migrations",
    })
    return before, json.dumps(config, indent=2).encode()


class LiveViewSourceReviewTest(unittest.TestCase):
    """Exercise the review with in-memory Git responses, including raw file modes."""
    def setUp(self):
        self.before = state_storage_config_pair()[1]
        configured = json.loads(self.before)
        configured["d1_databases"][1] = review.LIVE_VIEW_BINDING
        self.after = self.expected = json.dumps(configured, indent=2).encode()
        self.paths = review._LIVE_VIEW_PRODUCT_PATHS | review._SUCCESSOR_REVIEW_PATHS
        self.additions = review._LIVE_VIEW_ADDITIONS
        self.parents = [BEFORE]
        self.edits = {}
        self.mode = {}
        self.calls = []
        mocked = patch.object(review, "git", side_effect=self.git)
        mocked.start()
        self.addCleanup(mocked.stop)
        self.product_hash = review._product_digest(".", AFTER, review._LIVE_VIEW_PRODUCT_PATHS)
        self.calls.clear()

    def git(self, repo, op, *args):
        self.calls.append((op, *args))
        if op == "merge-base":
            return BEFORE.encode()
        if op == "--no-replace-objects":
            self.assertEqual(args, ("cat-file", "commit", AFTER))
            return ("tree " + "c" * 40 + "\n" + "".join("parent " + p + "\n" for p in self.parents)
                    + "author fixture\n\nparent " + BEFORE + "\n").encode()
        if (op, *args) == review.path_delta(BEFORE, AFTER):
            result = bytearray()
            for path in sorted(self.paths):
                header = (b":000000 100644 " + b"0" * 40 + b" " + b"b" * 40 + b" A"
                          if path in self.additions else b":100644 100644 " + b"a" * 40 + b" " + b"b" * 40 + b" M")
                result.extend(self.mode.get(path, header) + b"\0" + path.encode() + b"\0")
            return bytes(result)
        if op == "diff" and "--diff-filter=A" in args:
            return "".join(p + "\n" for p in sorted(self.additions)).encode()
        if (op, *args) == review.review_delta(BEFORE, AFTER):
            return b"full reviewed delta"
        self.assertEqual(op, "show")
        commit, path = args[0].split(":", 1)
        if path == review.CONFIG:
            return self.before if commit == BEFORE else self.after
        if commit == AFTER and path in self.edits:
            return self.edits[path]
        return path.encode()

    def inspect(self):
        with (patch.object(review, "_LIVE_VIEW_BASELINE", BEFORE),
              patch.object(review, "_LIVE_VIEW_CONFIG_BEFORE_SHA256", hashlib.sha256(self.before).hexdigest()),
              patch.object(review, "_LIVE_VIEW_CONFIG_AFTER_SHA256", hashlib.sha256(self.expected).hexdigest()),
              patch.object(review, "_LIVE_VIEW_PRODUCT_SHA256", self.product_hash)):
            return review.review_member_release_source(".", BEFORE, AFTER)

    def test_live_view_fixed_pins(self):
        self.assertEqual(review._LIVE_VIEW_BASELINE, "18694c50a4723b94e5a42d8d591c8a3c235bb66c")
        self.assertEqual(review._LIVE_VIEW_CONFIG_BEFORE_SHA256, review._NOTIFICATION_RESUME_CONFIG_SHA256)
        self.assertEqual(review._LIVE_VIEW_CONFIG_AFTER_SHA256, "71e6b268b05c22884e6d33331c3763f80d324696eca78ed656b50e60d2932e49")
        self.assertEqual(review._LIVE_VIEW_PRODUCT_SHA256, "dbc1590227347c852284d767846c315c4937e43d6a52559ae359456ab8bb40c6")
        self.assertEqual(review._LIVE_VIEW_PRODUCT_PATHS, {
            'tests/cloud_release_config.test.cjs',
            'tests/test-wrangler-query-bridge.cjs',
            'tests/test_new_a_member_archive.py',
            'tests/test_new_a_member_retention.py',
            'tests/test_new_a_wrangler_response.py',
            'weak-early-beta-gate/member-live-migrations/0001_history.sql',
            'weak-early-beta-gate/scripts/verify-release-config.mjs',
            'weak-early-beta-gate/wrangler.jsonc',
            'weak_early_beta/new_a/member_archive.py',
            'weak_early_beta/new_a/member_publication.py',
            'weak_early_beta/new_a/member_retention.py',
            'weak_early_beta/new_a/publisher.py',
            'weak_early_beta/new_a/wrangler-query.cjs',
        })
        self.assertEqual(review._LIVE_VIEW_ADDITIONS, {
            'tests/test_new_a_member_archive.py',
            'tests/test_new_a_member_retention.py',
            'weak-early-beta-gate/member-live-migrations/0001_history.sql',
            'weak_early_beta/new_a/member_archive.py',
            'weak_early_beta/new_a/member_retention.py',
        })
        self.assertEqual(len(review.acceptance.AUTH_FILES), 7)
        self.assertEqual(review.MEMBER_BINDING["database_name"], "tentei-cloud-member-view")
        self.assertEqual(review.LIVE_VIEW_BINDING, dict(review.MEMBER_BINDING, database_name="tentei-cloud-member-live",
                                                       database_id="b2dd18ff-3424-4132-8d38-f10596902d8a"))

    def test_live_view_only_new_id_and_tiered_policy(self):
        result = self.inspect()
        self.assertEqual(result, {
            "schema": "NEW_A_MEMBER_LIVE_VIEW_SUCCESSOR_SOURCE_REVIEW_V1",
            "accepted_owner_source": BEFORE, "candidate_source": AFTER,
            "reviewed_diff_sha256": hashlib.sha256(b"full reviewed delta").hexdigest(),
            "member_database_id": review.LIVE_VIEW_BINDING["database_id"], "member_support_configured": True,
            "member_audience": "tiered", "owner_only_gate_preserved": True,
        })
        for path in review.acceptance.AUTH_FILES:
            for commit in (BEFORE, AFTER):
                self.assertIn(("show", commit + ":" + path), self.calls)

    def test_live_view_no_extra_worker_edits_or_binding_reuse(self):
        variants = [
            self.before, self.expected + b" ", self.expected.replace(b"fixture-owner", b"fixture-other"),
            self.expected.replace(b"tentei-cloud-member-live", b"tentei-cloud-member-view"),
            self.expected.replace(review.LIVE_VIEW_BINDING["database_id"].encode(),
                                  review.MEMBER_BINDING["database_id"].encode()),
            self.expected.replace(b"tentei-cloud-member-state", b"other-state"),
            self.expected.replace(b"7f3ee8d9-", b"12345678-"),
            self.expected.replace(b"member-migrations", b"member-live-migrations"),
            self.expected.replace(b'"remote": false', b'"remote": true'),
            self.expected.replace(b'"d1_databases": []', b'"d1_databases": [{}]'),
            self.expected.replace(b"tiered", b"role_only"),
        ]
        for index, candidate in enumerate(variants):
            self.after = candidate
            self.assertNotEqual(candidate, self.expected)
            with (self.subTest(variant=index), self.assertRaisesRegex(ValueError, "approved Worker configuration")):
                self.inspect()
        self.after = self.expected = self.expected.replace(b"tiered", b"role_only")
        self.before = self.before.replace(b"tiered", b"role_only")
        with self.assertRaisesRegex(ValueError, "existing tiered audience"):
            self.inspect()

    def test_live_view_no_unreviewed_predecessor_or_configuration_pin(self):
        with self.assertRaisesRegex(ValueError, "predecessor differs"):
            review._live_view_config(self.before)
        with (patch.object(review, "_LIVE_VIEW_CONFIG_BEFORE_SHA256", hashlib.sha256(self.before).hexdigest()),
              self.assertRaisesRegex(ValueError, "delta differs")):
            review._live_view_config(self.before)
        self.before = self.after
        with self.assertRaisesRegex(ValueError, "two unique member"):
            self.inspect()

    def test_live_view_requires_one_exact_parent(self):
        for parents in ([], ["c" * 40], [BEFORE, "c" * 40], ["c" * 40, BEFORE], [BEFORE, BEFORE]):
            self.parents = parents
            with (self.subTest(parents=parents), self.assertRaisesRegex(ValueError, "exact single Git parent")):
                self.inspect()

    def test_live_view_rejects_all_seven_auth_edits(self):
        for path in sorted(review.acceptance.AUTH_FILES):
            self.edits = {path: b"changed"}
            with (self.subTest(path=path), self.assertRaisesRegex(ValueError, "existing Discord or owner")):
                self.inspect()

    def test_live_view_product_bytes_and_no_other_paths(self):
        expected = self.paths
        for path in sorted(expected):
            self.paths = expected - {path}
            with (self.subTest(missing=path), self.assertRaisesRegex(ValueError, "exact reviewed source scope")):
                self.inspect()
        self.paths = expected | {"extra.py"}
        with self.assertRaisesRegex(ValueError, "exact reviewed source scope"):
            self.inspect()
        self.paths = expected
        for path in sorted(review._LIVE_VIEW_PRODUCT_PATHS - {review.CONFIG}):
            self.edits = {path: b"changed"}
            with (self.subTest(path=path), self.assertRaisesRegex(ValueError, "reviewed bytes")):
                self.inspect()

    def test_live_view_no_unexpected_additions_or_mode_changes(self):
        self.additions = review._LIVE_VIEW_ADDITIONS - {"weak-early-beta-gate/member-live-migrations/0001_history.sql"}
        with self.assertRaisesRegex(ValueError, "exact new regular files"):
            self.inspect()
        self.additions = review._LIVE_VIEW_ADDITIONS | {review.CONFIG}
        with self.assertRaisesRegex(ValueError, "file mode or inventory"):
            self.inspect()
        self.additions = review._LIVE_VIEW_ADDITIONS
        for header in (b":100644 100755 a b M", b":100644 120000 a b M", b":100644 000000 a b D"):
            self.mode = {review.CONFIG: header}
            with (self.subTest(mode=header), self.assertRaisesRegex(ValueError, "file mode or inventory")):
                self.inspect()

    def test_live_view_rejects_unpinned_bytes_and_substituted_scope(self):
        for bad in ("", None, "UNREVIEWED", "f" * 63):
            self.product_hash = bad
            with (self.subTest(pin=bad), self.assertRaisesRegex(ValueError, "product bytes are not pinned")):
                self.inspect()
        self.product_hash = "a" * 64
        with (patch.object(review, "_LIVE_VIEW_ADDITIONS", review._LIVE_VIEW_ADDITIONS | {review.CONFIG}),
              self.assertRaisesRegex(ValueError, "source inventory is not pinned")):
            self.inspect()


class MemberReleaseSourceReviewTest(unittest.TestCase):
    def setUp(self):
        self.old_config = {"d1_databases": [], "vars": {"DISCORD_ALLOWED_ROLE_IDS": "fixed"}, "env": {}}
        self.new_config = copy.deepcopy(self.old_config)
        self.new_config["vars"]["CLOUD_MEMBER_VIEW_ENABLED"] = "false"
        self.new_config["d1_databases"].append(review.MEMBER_BINDING.copy())
        self.source_after = NEW_ENTRY
        self.changed_protected = None
        mock = patch.object(review, "git", side_effect=self.git)
        mock.start()
        self.addCleanup(mock.stop)

    def git(self, _repo, op, *args):
        if op == "merge-base":
            return BEFORE.encode()
        if op == "diff":
            return b"test patch"
        revision, path = args[0].split(":", 1)
        old = revision == BEFORE
        if path == review.CONFIG:
            return json.dumps(self.old_config if old else self.new_config).encode()
        if path == review.ENTRY:
            return OLD_ENTRY if old else self.source_after
        return b"altered protected source" if path == self.changed_protected and not old else path.encode()

    def inspect(self):
        return review.review_member_release_source(".", BEFORE, AFTER)

    def test_only_member_fallback_and_exact_dedicated_binding_pass(self):
        result = self.inspect()
        self.assertTrue(result["owner_only_gate_preserved"])
        self.assertFalse(result["member_support_configured"])
        self.assertEqual(result["candidate_source"], AFTER)
        self.assertEqual(result["schema"], "NEW_A_MEMBER_RELEASE_SOURCE_REVIEW_V1")
        self.assertEqual(result["reviewed_diff_sha256"], hashlib.sha256(b"test patch").hexdigest())

    def test_refuses_any_additional_owner_or_auth_change(self):
        self.source_after = NEW_ENTRY.replace(b"ownerOnlyContents", b"memberContents")
        with self.assertRaisesRegex(ValueError, "more than"):
            self.inspect()
        self.source_after = NEW_ENTRY
        self.changed_protected = "weak-early-beta-gate/src/cloud-owner-only.ts"
        with self.assertRaisesRegex(ValueError, "changed beyond"):
            self.inspect()

    def test_premium_format_rejects_unchanged_role_only_audience(self):
        self.old_config["name"] = review.acceptance.SERVICE
        self.old_config["d1_databases"].append(review.MEMBER_BINDING.copy())
        self.old_config["vars"].update(CLOUD_MEMBER_VIEW_ENABLED="true", CLOUD_MEMBER_AUDIENCE="role_only")
        self.new_config = copy.deepcopy(self.old_config)
        self.source_after = OLD_ENTRY
        with patch.object(review, "_PREMIUM_FORMAT_BASELINE", BEFORE):
            with self.assertRaisesRegex(ValueError, "existing tiered audience"):
                self.inspect()

    def test_disclosure_repair_rejects_unchanged_role_only_audience(self):
        self.old_config["name"] = review.acceptance.SERVICE
        self.old_config["d1_databases"].append(review.MEMBER_BINDING.copy())
        self.old_config["vars"].update(CLOUD_MEMBER_VIEW_ENABLED="true", CLOUD_MEMBER_AUDIENCE="role_only")
        self.new_config = copy.deepcopy(self.old_config)
        self.source_after = OLD_ENTRY
        with patch.object(review, "_DISCLOSURE_REPAIR_BASELINE", BEFORE):
            with self.assertRaisesRegex(ValueError, "existing tiered audience"):
                self.inspect()

    def test_monthly_sizing_pins_reviewed_product_snapshot(self):
        self.assertEqual(review._MONTHLY_SIZING_PRODUCT_PATHS, {
            "tests/cloud_bundle_sync.test.cjs",
            "tests/new_a_dashboard_details.test.cjs",
            "tests/new_a_entry_plan.test.cjs",
            "tests/new_a_member_consistency.test.cjs",
            "tests/new_a_member_worker.test.cjs",
            "tests/new_a_monthly_sizing.test.cjs",
            "tests/new_a_role_presentation_candidate.test.cjs",
            "tests/test_new_a_member_publisher.py",
            "tests/test_new_a_notification_assets.py",
            "weak-early-beta-gate/package.json",
            "weak-early-beta-gate/scripts/new-a-ui-source/assets/finite-controller.js",
            "weak-early-beta-gate/scripts/new-a-ui-source/assets/member-loader.js",
            "weak-early-beta-gate/scripts/new-a-ui-source/assets/member-presentation.js",
            "weak-early-beta-gate/scripts/new-a-ui-source/assets/owner-loader.js",
            "weak-early-beta-gate/scripts/new-a-ui-source/engine/dataset-runtime.cjs",
            "weak-early-beta-gate/scripts/new-a-ui-source/engine/finite-engine.cjs",
            "weak-early-beta-gate/scripts/new-a-ui-source/frame.html",
            "weak-early-beta-gate/scripts/new-a-ui-source/guide-body.html",
            "weak-early-beta-gate/scripts/new-a-ui-source/reference-history.cjs",
            "weak-early-beta-gate/scripts/prepare-new-a-entry-plan.cjs",
            "weak-early-beta-gate/scripts/prepare-new-a-reference-view.cjs",
            "weak-early-beta-gate/src/new-a-member-reference.ts",
            "weak-early-beta-gate/src/new-a-member-services.ts",
            "weak_early_beta/new_a/member_reference_publication.py",
            "weak_early_beta/new_a/notifications.py",
        })
        self.assertEqual(review._MONTHLY_SIZING_PRODUCT_SHA256,
                         "b208e91a5da51eb479c720dac80dadfc03a4dec88cc94e99915ee5626ada5811")

    def test_notification_resume_rejects_additions_and_protected_scope(self):
        path_set = review._NOTIFICATION_RESUME_PRODUCT_PATHS
        protected = review.acceptance.AUTH_FILES | review._SUCCESSOR_REVIEW_PATHS | {
            review.CONFIG, "weak-early-beta-gate/member-state-migrations/0001_member_state.sql",
            "weak-early-beta-gate/member-migrations/0008_new_a_push_self_tests.sql"}
        variants = [("_NOTIFICATION_RESUME_ADDITIONS", frozenset({"extra.py"})),
                    ("_NOTIFICATION_RESUME_ADDITIONS", None)]
        variants.extend(("_NOTIFICATION_RESUME_PRODUCT_PATHS", path_set - {min(path_set)} | {name})
                        for name in sorted(protected))
        for attr, value in variants:
            with (self.subTest(attribute=attr, value=value), patch.object(review, attr, value),
                  patch.object(review, "_successor_paths", side_effect=AssertionError("invalid scope reached Git")),
                  self.assertRaisesRegex(ValueError, "product bytes are not pinned")):
                review._member_successor(Path("."), review._NOTIFICATION_RESUME_BASELINE, AFTER)

    def test_notification_resume_requires_existing_tiered_audience(self):
        self.old_config = json.loads(state_storage_config_pair("role_only")[1])
        self.new_config = copy.deepcopy(self.old_config)
        self.source_after = OLD_ENTRY
        with (patch.object(review, "_NOTIFICATION_RESUME_BASELINE", BEFORE),
              self.assertRaisesRegex(ValueError, "existing tiered audience")):
            self.inspect()

    def test_notification_resume_requires_exact_existing_config(self):
        self.old_config = json.loads(state_storage_config_pair()[1])
        self.new_config = copy.deepcopy(self.old_config)
        self.source_after = OLD_ENTRY
        with (patch.object(review, "_NOTIFICATION_RESUME_BASELINE", BEFORE),
              self.assertRaisesRegex(ValueError, "approved Worker configuration with member state")):
            self.inspect()
        original_sha = hashlib.sha256(json.dumps(self.old_config).encode()).hexdigest()
        variants = []
        for index in range(3):
            changed = copy.deepcopy(self.old_config)
            changed["d1_databases"][index]["database_name"] = "unexpected"
            variants.append(changed)
        preview = copy.deepcopy(self.old_config)
        preview["env"]["preview"]["d1_databases"].append(self.old_config["d1_databases"][2])
        variants.append(preview)
        for index, config in enumerate(variants):
            self.new_config = config
            with (self.subTest(change=index), patch.object(review, "_NOTIFICATION_RESUME_BASELINE", BEFORE),
                  patch.object(review, "_NOTIFICATION_RESUME_CONFIG_SHA256", original_sha),
                  self.assertRaisesRegex(ValueError, "approved Worker configuration")):
                self.inspect()

    def test_notification_resume_requires_all_seven_auth_files_unchanged(self):
        self.old_config = json.loads(state_storage_config_pair()[1])
        self.new_config = copy.deepcopy(self.old_config)
        for path in sorted(review.acceptance.AUTH_FILES):
            self.source_after = NEW_ENTRY if path == review.ENTRY else OLD_ENTRY
            self.changed_protected = path
            with (self.subTest(path=path), patch.object(review, "_NOTIFICATION_RESUME_BASELINE", BEFORE),
                  self.assertRaisesRegex(ValueError, "existing Discord or owner authorization")):
                self.inspect()

    def test_state_storage_rejects_missing_or_unrelated_additions(self):
        for additions in (frozenset(), review._STATE_STORAGE_ADDITIONS | {"unrelated.py"},
                          {review.CONFIG}, {"weak_early_beta/new_a/publisher.py"}):
            with (self.subTest(additions=additions),
                  patch.object(review, "_STATE_STORAGE_ADDITIONS", additions),
                  patch.object(review, "_successor_paths", side_effect=AssertionError("invalid additions reached Git"))):
                with self.assertRaisesRegex(ValueError, "product bytes are not pinned"):
                    review._member_successor(Path("."), review._STATE_STORAGE_BASELINE, AFTER)

    def test_state_storage_rejects_migration_as_modification(self):
        paths = review._STATE_STORAGE_PRODUCT_PATHS | review._SUCCESSOR_REVIEW_PATHS
        with (patch.object(review, "_successor_paths", return_value=paths),
              patch.object(review, "git", return_value=b""),
              self.assertRaisesRegex(ValueError, "only new regular file")):
            review._member_successor(Path("."), review._STATE_STORAGE_BASELINE, AFTER)

    def _state_storage_reject(self, previous, expected, actual, error):
        self.source_after = OLD_ENTRY

        def read(repo, operation, *args):
            if operation == "show" and args[0].endswith(":" + review.CONFIG):
                return previous if args[0].startswith(BEFORE + ":") else actual
            return self.git(repo, operation, *args)

        with (patch.object(review, "git", side_effect=read),
              patch.object(review, "_STATE_STORAGE_BASELINE", BEFORE),
              patch.object(review, "_STATE_STORAGE_CONFIG_BEFORE_SHA256", hashlib.sha256(previous).hexdigest()),
              patch.object(review, "_STATE_STORAGE_CONFIG_AFTER_SHA256", hashlib.sha256(expected).hexdigest()),
              patch.object(review, "_member_successor", side_effect=AssertionError("unexpected source review")),
              self.assertRaisesRegex(ValueError, error)):
            self.inspect()

    def test_state_storage_requires_existing_tiered_audience(self):
        before, after = state_storage_config_pair("role_only")
        self._state_storage_reject(before, after, after, "existing tiered audience")

    def test_state_storage_rejects_other_config_changes(self):
        before, after = state_storage_config_pair()
        with self.assertRaisesRegex(ValueError, "predecessor differs"):
            review._state_storage_config(before)
        with (patch.object(review, "_STATE_STORAGE_CONFIG_BEFORE_SHA256", hashlib.sha256(before).hexdigest()),
              self.assertRaisesRegex(ValueError, "delta differs")):
            review._state_storage_config(before)
        variants = [
            before, after + b" ", after.replace(b"fixture-owner", b"other-owner"),
            after.replace(b"tentei-cloud-member-view", b"other-member-view"),
            after.replace(b"tiered", b"role_only"),
            after.replace(b"CLOUD_MEMBER_STATE_DB", b"CLOUD_MEMBER_DB"),
            after.replace(b"tentei-cloud-member-state", b"other-state-db"),
            after.replace(b"7f3ee8d9-", b"aaaaaaaa-"),
            after.replace(b"member-state-migrations", b"member-migrations"),
            after.replace(b'"remote": false', b'"remote": true'),
            after.replace(b'"d1_databases": []', b'"d1_databases": [{}]'),
        ]
        swapped = json.loads(after)
        swapped["d1_databases"][1:] = swapped["d1_databases"][:0:-1]
        variants.append(json.dumps(swapped, indent=2).encode())
        for index, actual in enumerate(variants):
            with self.subTest(variant=index):
                self.assertNotEqual(actual, after)
                self._state_storage_reject(before, after, actual, "approved Worker configuration")
        for path in sorted(review.acceptance.AUTH_FILES - {review.ENTRY}):
            with self.subTest(auth=path):
                self.changed_protected = path
                self._state_storage_reject(before, after, after, "existing Discord or owner authorization")

    def test_filter_controls_rejects_missing_or_unrelated_additions(self):
        for additions in (frozenset(), review._FILTER_CONTROLS_ADDITIONS | {"unrelated.py"}):
            with (self.subTest(additions=additions),
                  patch.object(review, "_FILTER_CONTROLS_ADDITIONS", additions),
                  patch.object(review, "_FILTER_CONTROLS_PRODUCT_SHA256", "f" * 64),
                  patch.object(review, "_successor_paths", side_effect=AssertionError("invalid additions reached Git"))):
                with self.assertRaisesRegex(ValueError, "product bytes are not pinned"):
                    review._member_successor(Path("."), review._FILTER_CONTROLS_BASELINE, AFTER)

    def test_filter_controls_rejects_unchanged_role_only_audience(self):
        self.old_config["name"] = review.acceptance.SERVICE
        self.old_config["d1_databases"].append(review.MEMBER_BINDING.copy())
        self.old_config["vars"].update(CLOUD_MEMBER_VIEW_ENABLED="true", CLOUD_MEMBER_AUDIENCE="role_only")
        self.new_config = copy.deepcopy(self.old_config)
        self.source_after = OLD_ENTRY
        with patch.object(review, "_FILTER_CONTROLS_BASELINE", BEFORE):
            with self.assertRaisesRegex(ValueError, "existing tiered audience"):
                self.inspect()

    def test_event_display_rejects_missing_or_unrelated_additions(self):
        for additions in (frozenset(), review._EVENT_DISPLAY_ADDITIONS | {"unrelated.py"}):
            with (self.subTest(additions=additions),
                  patch.object(review, "_EVENT_DISPLAY_ADDITIONS", additions),
                  patch.object(review, "_EVENT_DISPLAY_PRODUCT_SHA256", "f" * 64),
                  patch.object(review, "_successor_paths", side_effect=AssertionError("invalid additions reached Git"))):
                with self.assertRaisesRegex(ValueError, "product bytes are not pinned"):
                    review._member_successor(Path("."), review._EVENT_DISPLAY_BASELINE, AFTER)

    def test_event_display_rejects_unchanged_role_only_audience(self):
        self.old_config["name"] = review.acceptance.SERVICE
        self.old_config["d1_databases"].append(review.MEMBER_BINDING.copy())
        self.old_config["vars"].update(CLOUD_MEMBER_VIEW_ENABLED="true", CLOUD_MEMBER_AUDIENCE="role_only")
        self.new_config = copy.deepcopy(self.old_config)
        self.source_after = OLD_ENTRY
        with patch.object(review, "_EVENT_DISPLAY_BASELINE", BEFORE):
            with self.assertRaisesRegex(ValueError, "existing tiered audience"):
                self.inspect()

    def test_event_filter_rejects_missing_or_unrelated_additions(self):
        for additions in (frozenset(), review._EVENT_FILTER_ADDITIONS | {"unrelated.py"}):
            with (self.subTest(additions=additions),
                  patch.object(review, "_EVENT_FILTER_ADDITIONS", additions),
                  patch.object(review, "_EVENT_FILTER_PRODUCT_SHA256", "f" * 64),
                  patch.object(review, "_successor_paths", side_effect=AssertionError("invalid additions reached Git"))):
                with self.assertRaisesRegex(ValueError, "product bytes are not pinned"):
                    review._member_successor(Path("."), review._EVENT_FILTER_BASELINE, AFTER)

    def test_event_filter_rejects_unchanged_role_only_audience(self):
        self.old_config["name"] = review.acceptance.SERVICE
        self.old_config["d1_databases"].append(review.MEMBER_BINDING.copy())
        self.old_config["vars"].update(CLOUD_MEMBER_VIEW_ENABLED="true", CLOUD_MEMBER_AUDIENCE="role_only")
        self.new_config = copy.deepcopy(self.old_config)
        self.source_after = OLD_ENTRY
        with patch.object(review, "_EVENT_FILTER_BASELINE", BEFORE):
            with self.assertRaisesRegex(ValueError, "existing tiered audience"):
                self.inspect()

    def test_monthly_sizing_rejects_missing_or_unrelated_additions(self):
        for additions in (frozenset(), review._MONTHLY_SIZING_ADDITIONS | {"unrelated.py"}):
            with (self.subTest(additions=additions),
                  patch.object(review, "_MONTHLY_SIZING_ADDITIONS", additions),
                  patch.object(review, "_successor_paths", side_effect=AssertionError("invalid additions reached Git"))):
                with self.assertRaisesRegex(ValueError, "product bytes are not pinned"):
                    review._member_successor(Path("."), review._MONTHLY_SIZING_BASELINE, AFTER)

    def test_monthly_sizing_rejects_unchanged_role_only_audience(self):
        self.old_config["name"] = review.acceptance.SERVICE
        self.old_config["d1_databases"].append(review.MEMBER_BINDING.copy())
        self.old_config["vars"].update(CLOUD_MEMBER_VIEW_ENABLED="true", CLOUD_MEMBER_AUDIENCE="role_only")
        self.new_config = copy.deepcopy(self.old_config)
        self.source_after = OLD_ENTRY
        with patch.object(review, "_MONTHLY_SIZING_BASELINE", BEFORE):
            with self.assertRaisesRegex(ValueError, "existing tiered audience"):
                self.inspect()

    def test_research_procedure_rejects_unchanged_role_only_audience(self):
        self.old_config["name"] = review.acceptance.SERVICE
        self.old_config["d1_databases"].append(review.MEMBER_BINDING.copy())
        self.old_config["vars"].update(CLOUD_MEMBER_VIEW_ENABLED="true", CLOUD_MEMBER_AUDIENCE="role_only")
        self.new_config = copy.deepcopy(self.old_config)
        self.source_after = OLD_ENTRY
        with patch.object(review, "_RESEARCH_PROCEDURE_BASELINE", BEFORE):
            with self.assertRaisesRegex(ValueError, "existing tiered audience"):
                self.inspect()

    def test_refuses_role_change_or_another_d1(self):
        self.new_config["vars"]["DISCORD_ALLOWED_ROLE_IDS"] = "different"
        with self.assertRaisesRegex(ValueError, "existing production"):
            self.inspect()
        self.new_config["vars"]["DISCORD_ALLOWED_ROLE_IDS"] = "fixed"
        self.new_config["d1_databases"][0]["database_id"] = "different"
        with self.assertRaisesRegex(ValueError, "D1 binding"):
            self.inspect()


class PresentationSuccessorReviewTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="new-a-member-presentation-")
        self.addCleanup(temp.cleanup)
        self.repo = Path(temp.name)
        self.git("init", "-q")
        self.git("config", "core.autocrlf", "false")
        for path in review.acceptance.AUTH_FILES:
            self.write(path, path.encode())
        self.config = {
            "name": review.acceptance.SERVICE, "d1_databases": [review.MEMBER_BINDING],
            "vars": {"CLOUD_MEMBER_VIEW_ENABLED": "true", "DISCORD_ALLOWED_ROLE_IDS": "fixed"}, "env": {},
        }
        self.write(review.CONFIG, json.dumps(self.config).encode())
        self.write(review.PRESENTATION, b"original presentation " + review._PURCHASE_LABEL + b"\n")
        self.prepare_path = "weak_early_beta/new_a/member_ordinary_acceptance.py"
        self.write(self.prepare_path, b"original approval\n")
        self.baseline = self.commit("Approved member baseline")

    def write(self, name, data):
        path = self.repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    def git(self, *args):
        return subprocess.check_output(
            ["git", "-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
             "-c", "commit.gpgsign=false", *args], cwd=self.repo,
        ).decode().strip()

    def commit(self, title):
        self.git("add", "-A")
        self.git("commit", "-qm", title)
        return self.git("rev-parse", "HEAD")

    def purchase_copy(self):
        self.write(review.PRESENTATION, b"original presentation " + review._NEW_PURCHASE_LABEL + b"\n")

    def test_exact_purchase_text_and_maintainer_changes_use_full_index_scope(self):
        self.purchase_copy()
        self.write(self.prepare_path, b"reviewed recursive improvement\n")
        candidate = self.commit("Presentation and scoped verifier")
        result = review.review_member_release_source(self.repo, self.baseline, candidate)
        self.assertEqual(result["schema"], review.PRESENTATION_REVIEW_SCHEMA)
        self.assertTrue(result["member_support_configured"])
        self.assertEqual(result["member_database_id"], review.MEMBER_BINDING["database_id"])
        self.git("config", "core.abbrev", "19")
        self.assertEqual(review.review_member_release_source(self.repo, self.baseline, candidate), result)
        self.write(self.prepare_path, b"another reviewed improvement\n")
        changed = self.commit("Different verifier bytes")
        self.assertNotEqual(review.review_member_release_source(self.repo, self.baseline, changed)["reviewed_diff_sha256"],
                            result["reviewed_diff_sha256"])

    def test_rejects_other_paths_copy_and_auth_configuration(self):
        for name, data, error in (
            (review.ENTRY, b"other authentication", "authorization"),
            (review.CONFIG, json.dumps({**self.config, "vars": {}}).encode(), "Worker configuration"),
            (review.PRESENTATION, review._NEW_PURCHASE_LABEL + b" changed unrelated UI", "approved purchase label"),
            ("other.txt", b"unexpected file", "mode or inventory"),
        ):
            with self.subTest(path=name):
                self.git("reset", "--hard", self.baseline)
                self.purchase_copy()
                self.write(name, data)
                candidate = self.commit("Rejected candidate")
                with self.assertRaisesRegex(ValueError, error):
                    review.review_member_release_source(self.repo, self.baseline, candidate)


    def test_only_confirmed_completion_cutoffs_and_durable_guide_are_reviewed(self):
        self.purchase_copy()
        deltas = {**review._COMPLETED_TIMING_DELTAS, review._TIMING_GUIDE: (review._TIMING_GUIDE_DELTA,)}
        old = {path: b"\n".join(before for before, _ in edits) for path, edits in deltas.items()}
        inclusive = {path: b"\n".join(after for _, after in edits) for path, edits in deltas.items()}
        for path, contents in old.items():
            self.write(path, contents)
        loader = "weak-early-beta-gate/scripts/new-a-ui-source/assets/member-loader.js"
        self.write(loader, b"original member loader")
        baseline = self.commit("Approved purchase copy and strict completion cutoff")
        for path, contents in inclusive.items():
            self.write(path, contents)
        candidate = self.commit("Permit confirmed same-session completion")
        result = review.review_member_release_source(self.repo, baseline, candidate)
        self.assertEqual(result["schema"], review.COMPLETED_TIMING_REVIEW_SCHEMA)
        self.git("config", "core.abbrev", "17")
        self.assertEqual(review.review_member_release_source(self.repo, baseline, candidate), result)

        self.write(review.PRESENTATION, b"dashboard cards " + review._NEW_PURCHASE_LABEL)
        self.write(loader, b"dashboard level controls")
        layout = self.commit("Review the dashboard and inclusive cutoff together")
        layout_result = review.review_member_release_source(self.repo, baseline, layout)
        self.assertEqual(layout_result["schema"], review.COMPLETED_TIMING_REVIEW_SCHEMA)
        self.assertNotEqual(layout_result["reviewed_diff_sha256"], result["reviewed_diff_sha256"])

        self.write(review.PRESENTATION, b"dashboard cards " + review._PURCHASE_LABEL)
        renamed = self.commit("Undo the approved purchase copy")
        with self.assertRaisesRegex(ValueError, "approved purchase link or label"):
            review.review_member_release_source(self.repo, baseline, renamed)
        self.write(review.PRESENTATION, b"dashboard cards " + review._NEW_PURCHASE_LABEL)

        publisher = "weak_early_beta/new_a/member_publisher.py"
        self.write(publisher, old[publisher])
        partial = self.commit("Missing importer validator")
        with self.assertRaisesRegex(ValueError, "approved source scope"):
            review.review_member_release_source(self.repo, baseline, partial)

        self.write(publisher, inclusive[publisher] + b"\nOther data change")
        extra = self.commit("Changes outside the cutoff")
        with self.assertRaisesRegex(ValueError, "more than the inclusive cutoff"):
            review.review_member_release_source(self.repo, baseline, extra)

    def test_fundamentals_requires_exact_reviewed_files_and_only_the_approved_regular_migration(self):
        migration = review._FUNDAMENTAL_MIGRATION
        paths = review._FUNDAMENTAL_PRODUCT_PATHS | review._SUCCESSOR_REVIEW_PATHS
        for path in paths - {migration}:
            self.write(path, b"old " + path.encode())
        baseline = self.commit("Accepted dashboard")
        content = {path: b"reviewed " + path.encode() for path in paths}
        checked = hashlib.sha256()
        for path in sorted(review._FUNDAMENTAL_PRODUCT_PATHS):
            checked.update(path.encode() + b"\0" + hashlib.sha256(content[path]).digest())
        for path, data in content.items():
            self.write(path, data)
        candidate = self.commit("Exact reviewed fundamentals")
        with (patch.object(review, "_FUNDAMENTAL_BASELINE", baseline),
              patch.object(review, "_FUNDAMENTAL_PRODUCT_SHA256", checked.hexdigest())):
            result = review.review_member_release_source(self.repo, baseline, candidate)
            self.assertEqual(result["schema"], review.FUNDAMENTAL_REVIEW_SCHEMA)
            self.assertTrue(result["owner_only_gate_preserved"])
            self.assertEqual(result["member_database_id"], review.MEMBER_BINDING["database_id"])
            self.assertEqual(result["reviewed_diff_sha256"], hashlib.sha256(review.git(
                self.repo, "diff", "--binary", "--full-index", "--no-renames", "--no-ext-diff", "--no-textconv",
                "--no-color", "--src-prefix=a/", "--dst-prefix=b/", "--unified=3", "--diff-algorithm=myers",
                "--no-indent-heuristic", baseline, candidate, "--")).hexdigest())
            for path, unexpected, error in (
                (migration, b"alternate SQL", "migration bytes"),
                ("weak-early-beta-gate/src/new-a-role-facade.ts", b"different member auth", "reviewed product"),
                ("weak-early-beta-gate/member-migrations/0006_unreviewed.sql", b"another table", "mode or inventory"),
                (self.prepare_path, b"old " + self.prepare_path.encode(), "exact reviewed source scope"),
                (review.CONFIG, b"{}", "Worker configuration"),
                (review.ENTRY, b"different owner auth", "authorization"),
            ):
                with self.subTest(path=path):
                    self.git("reset", "--hard", candidate)
                    self.write(path, unexpected)
                    changed = self.commit("Unreviewed fundamental successor")
                    with self.assertRaisesRegex(ValueError, error):
                        review.review_member_release_source(self.repo, baseline, changed)
            self.git("reset", "--hard", candidate)
            self.git("update-index", "--chmod=+x", migration)
            self.git("commit", "-qm", "Make the added migration executable")
            with self.assertRaisesRegex(ValueError, "mode or inventory"):
                review.review_member_release_source(self.repo, baseline, self.git("rev-parse", "HEAD"))


    def test_role_only_successor_requires_the_exact_access_and_observation_delta(self):
        migration = review._ROLE_ONLY_MIGRATION
        old_config = json.dumps(self.config, indent=2).encode()
        self.write(review.CONFIG, old_config)
        for path in review._ROLE_ONLY_PRODUCT_PATHS - {migration}:
            self.write(path, b"old " + path.encode())
        baseline = self.commit("Accepted fundamental member release")

        config = old_config.replace(review._ROLE_ONLY_CONFIG_LINE,
                                    review._ROLE_ONLY_CONFIG_LINE + review._ROLE_ONLY_AUDIENCE_LINE)
        self.write(review.CONFIG, config)
        self.assertNotEqual(config, old_config)
        digest = hashlib.sha256()
        for path in sorted(review._ROLE_ONLY_PRODUCT_PATHS):
            contents = b"role-only " + path.encode()
            self.write(path, contents)
            digest.update(path.encode() + b"\0" + hashlib.sha256(contents).digest())
        candidate = self.commit("Role-only with dedicated response evidence")

        with (patch.object(review, "_ROLE_ONLY_BASELINE", baseline),
              patch.object(review, "_ROLE_ONLY_PRODUCT_SHA256", digest.hexdigest())):
            result = review.review_member_release_source(self.repo, baseline, candidate)
            self.assertEqual(result["schema"], review.ROLE_ONLY_REVIEW_SCHEMA)
            self.assertEqual(result["member_audience"], "role_only")
            self.assertTrue(result["owner_only_gate_preserved"])
            self.assertEqual(result["member_database_id"], review.MEMBER_BINDING["database_id"])
            for path, unexpected, error in (
                (review.CONFIG, old_config, "Worker configuration"),
                (review.CONFIG, config.replace(b'"fixed"', b'"other"'), "Worker configuration"),
                (review.ENTRY, b"different owner authorization", "authorization"),
                (migration, b"different response contract", "access or observation bytes"),
                ("weak_early_beta/new_a/new_run.py", b"unreviewed file", "mode or inventory"),
                ("weak-early-beta-gate/src/new-a-role-facade.ts", b"tiered fallback", "access or observation bytes"),
            ):
                with self.subTest(path=path, error=error):
                    self.git("reset", "--hard", candidate)
                    self.write(path, unexpected)
                    changed = self.commit("Unreviewed role-only successor")
                    with self.assertRaisesRegex(ValueError, error):
                        review.review_member_release_source(self.repo, baseline, changed)

    def test_journal_successor_pins_reviewed_parent_and_runner_bytes(self):
        self.config['vars']['CLOUD_MEMBER_AUDIENCE'] = 'role_only'
        self.write(review.CONFIG, json.dumps(self.config).encode())
        for path in review._JOURNAL_PRODUCT_PATHS | review._SUCCESSOR_REVIEW_PATHS:
            self.write(path, b'prior ' + path.encode())
        baseline = self.commit('Accepted role-only baseline')
        for path in review._JOURNAL_PRODUCT_PATHS:
            self.write(path, b'reviewed runner ' + path.encode())
        runner = self.commit('Reviewed runner')
        checked = review._product_digest(self.repo, runner, review._JOURNAL_PRODUCT_PATHS)
        for path in review._SUCCESSOR_REVIEW_PATHS:
            self.write(path, b'journal release verifier ' + path.encode())
        candidate = self.commit('Journal successor')

        with (patch.object(review, '_JOURNAL_BASELINE', baseline),
              patch.object(review, '_JOURNAL_REVIEWED_RUNNER', runner),
              patch.object(review, '_JOURNAL_PRODUCT_SHA256', checked)):
            result = review.review_member_release_source(self.repo, baseline, candidate)
            self.assertEqual(result['schema'], review.JOURNAL_REVIEW_SCHEMA)
            self.assertEqual(result['member_audience'], 'role_only')
            self.assertEqual(result['reviewed_runner_commit'], runner)
            self.assertTrue(result['owner_only_gate_preserved'])
            with self.assertRaisesRegex(ValueError, 'runner or release scope'):
                review.review_member_release_source(self.repo, baseline, runner)
            path = sorted(review._JOURNAL_PRODUCT_PATHS)[0]
            self.write(path, b'changed after review')
            self.git('add', '--', path)
            self.git('commit', '--amend', '--no-edit')
            with self.assertRaisesRegex(ValueError, 'reviewed runner bytes'):
                review.review_member_release_source(self.repo, baseline, self.git('rev-parse', 'HEAD'))
            self.write(review.ENTRY, b'unreviewed owner authorization')
            self.git('add', '--', review.ENTRY)
            self.git('commit', '--amend', '--no-edit')
            with self.assertRaisesRegex(ValueError, 'authorization'):
                review.review_member_release_source(self.repo, baseline, self.git('rev-parse', 'HEAD'))

    def test_fundamental_popup_successor_pins_only_reviewed_frontend_and_test_bytes(self):
        self.config["vars"]["CLOUD_MEMBER_AUDIENCE"] = "role_only"
        original_config = json.dumps(self.config).encode()
        self.write(review.CONFIG, original_config)
        unrelated = "weak_early_beta/new_a/pipeline.py"
        self.write(unrelated, b"frozen daily pipeline")
        paths = review._FUNDAMENTAL_POPUP_REVIEWED_PATHS | review._SUCCESSOR_REVIEW_PATHS
        for path in paths:
            self.write(path, b"predecessor " + path.encode())
        baseline = self.commit("Accepted journal successor")
        for path in paths:
            self.write(path, b"reviewed popup successor " + path.encode())
        candidate = self.commit("Exact popup successor")
        checked = review._product_digest(self.repo, candidate, review._FUNDAMENTAL_POPUP_REVIEWED_PATHS)
        cases = (
            (review.PRESENTATION, b"changed popup after review", "reviewed frontend or test bytes"),
            ("tests/new_a_analytics_presets.test.cjs", b"changed checks", "reviewed frontend or test bytes"),
            (unrelated, b"unexpected change", "reviewed frontend or test scope"),
            (review.CONFIG, original_config.replace(b'"role_only"', b'"tiered"'), "Worker configuration"),
            (review.ENTRY, b"unexpected owner authorization", "authorization"),
        )
        with (patch.object(review, "_FUNDAMENTAL_POPUP_BASELINE", baseline),
              patch.object(review, "_FUNDAMENTAL_POPUP_REVIEWED_SHA256", checked)):
            result = review.review_member_release_source(self.repo, baseline, candidate)
            self.assertEqual(result["schema"], review.FUNDAMENTAL_POPUP_REVIEW_SCHEMA)
            self.assertEqual(result["member_audience"], "role_only")
            self.assertTrue(result["owner_only_gate_preserved"])
            for path, replacement, reason in cases:
                with self.subTest(path=path):
                    self.git("reset", "--hard", candidate)
                    self.write(path, replacement)
                    changed = self.commit("Unreviewed successor")
                    with self.assertRaisesRegex(ValueError, reason):
                        review.review_member_release_source(self.repo, baseline, changed)

    def test_fundamental_impact_successor_pins_colors_and_preserves_access(self):
        self.config["vars"]["CLOUD_MEMBER_AUDIENCE"] = "role_only"
        original_config = json.dumps(self.config).encode()
        self.write(review.CONFIG, original_config)
        role_runtime = "weak-early-beta-gate/src/new-a-member-release.ts"
        self.write(role_runtime, b"exact version-bound role authorization")
        reviewed = review._FUNDAMENTAL_IMPACT_REVIEWED_PATHS
        paths = reviewed | review._SUCCESSOR_REVIEW_PATHS
        for path in paths:
            self.write(path, b"predecessor " + path.encode())
        baseline = self.commit("Accepted fundamental popup")
        for path in paths:
            self.write(path, b"reviewed fundamental impact presentation " + path.encode())
        candidate = self.commit("Exact fundamental impact successor")
        checked = review._product_digest(self.repo, candidate, reviewed)
        cases = (
            (review.PRESENTATION, b"changed color classifier", "reviewed frontend or test bytes"),
            ("tests/new_a_dashboard_details.test.cjs", b"changed checks", "reviewed frontend or test bytes"),
            (role_runtime, b"changed version-bound role authorization", "reviewed frontend or test scope"),
            (review.CONFIG, original_config.replace(b'"role_only"', b'"tiered"'), "Worker configuration"),
            (review.ENTRY, b"changed owner authorization", "authorization"),
        )
        with (patch.object(review, "_FUNDAMENTAL_IMPACT_BASELINE", baseline),
              patch.object(review, "_FUNDAMENTAL_IMPACT_REVIEWED_SHA256", checked)):
            result = review.review_member_release_source(self.repo, baseline, candidate)
            self.assertEqual(result["schema"], review.FUNDAMENTAL_IMPACT_REVIEW_SCHEMA)
            self.assertEqual(result["member_audience"], "role_only")
            self.assertTrue(result["owner_only_gate_preserved"])
            for path, replacement, reason in cases:
                with self.subTest(path=path):
                    self.git("reset", "--hard", candidate)
                    self.write(path, replacement)
                    changed = self.commit("Unreviewed fundamental impact successor")
                    with self.assertRaisesRegex(ValueError, reason):
                        review.review_member_release_source(self.repo, baseline, changed)

    def test_cloud_ui_successor_pins_new_assets_and_keeps_role_only(self):
        self.config["vars"]["CLOUD_MEMBER_AUDIENCE"] = "role_only"
        self.write(review.CONFIG, json.dumps(self.config).encode())
        reviewed = review._CLOUD_UI_PRODUCT_PATHS
        additions = review._CLOUD_UI_ADDITIONS
        paths = reviewed | review._SUCCESSOR_REVIEW_PATHS
        self.assertTrue(additions and additions < reviewed)
        for path in paths - additions:
            self.write(path, b"predecessor " + path.encode())
        baseline = self.commit("Accepted Cloud UI predecessor")
        for path in paths:
            self.write(path, b"reviewed Cloud UI " + path.encode())
        candidate = self.commit("Reviewed Cloud UI and local regression checks")
        checked = review._product_digest(self.repo, candidate, reviewed)
        with (patch.object(review, "_CLOUD_UI_BASELINE", baseline),
              patch.object(review, "_CLOUD_UI_PRODUCT_SHA256", checked)):
            result = review.review_member_release_source(self.repo, baseline, candidate)
            self.assertEqual(result["schema"], review.CLOUD_UI_REVIEW_SCHEMA)
            self.assertEqual(result["member_audience"], "role_only")
            self.assertTrue(result["owner_only_gate_preserved"])
            for path, error in ((min(additions), "reviewed frontend or test bytes"),
                                ("unreviewed-asset.js", "mode or inventory"),
                                (review.ENTRY, "authorization")):
                with self.subTest(path=path):
                    self.git("reset", "--hard", candidate)
                    self.write(path, b"unreviewed change")
                    changed = self.commit("Unreviewed successor")
                    with self.assertRaisesRegex(ValueError, error):
                        review.review_member_release_source(self.repo, baseline, changed)


    def test_cloud_ui_polish_pins_only_the_reviewed_authenticated_owner_entry(self):
        self.config["vars"]["CLOUD_MEMBER_AUDIENCE"] = "role_only"
        self.write(review.CONFIG, json.dumps(self.config).encode())
        reviewed = review._CLOUD_UI_POLISH_PRODUCT_PATHS
        paths = reviewed | review._SUCCESSOR_REVIEW_PATHS
        self.assertEqual(paths & review.acceptance.AUTH_FILES, {review.ENTRY})
        for path in paths:
            self.write(path, b"predecessor " + path.encode())
        baseline = self.commit("Approved role-only Cloud UI")
        for path in paths:
            self.write(path, b"reviewed Cloud UI polish " + path.encode())
        candidate = self.commit("Reviewed Cloud UI polish")
        product = review._product_digest(self.repo, candidate, reviewed)
        entry = hashlib.sha256((self.repo / review.ENTRY).read_bytes()).hexdigest()
        with (patch.object(review, "_CLOUD_UI_POLISH_BASELINE", baseline),
              patch.object(review, "_CLOUD_UI_POLISH_ENTRY_SHA256", entry),
              patch.object(review, "_CLOUD_UI_POLISH_PRODUCT_SHA256", product)):
            result = review.review_member_release_source(self.repo, baseline, candidate)
            self.assertEqual(result["schema"], review.CLOUD_UI_POLISH_REVIEW_SCHEMA)
            self.assertEqual(result["member_audience"], "role_only")
            self.assertTrue(result["owner_only_gate_preserved"])
            for path, error in ((review.ENTRY, "authorization"),
                                ("report-gate/src/index.ts", "authorization"),
                                ("weak-early-beta-gate/src/new-a-role-integration.ts", "reviewed product or test bytes"),
                                ("unreviewed-asset.js", "mode or inventory"),
                                (review.CONFIG, "approved Worker configuration")):
                with self.subTest(path=path):
                    self.git("reset", "--hard", candidate)
                    self.write(path, b"unreviewed change")
                    changed = self.commit("Unreviewed Cloud UI polish")
                    with self.assertRaisesRegex(ValueError, error):
                        review.review_member_release_source(self.repo, baseline, changed)
            self.git("reset", "--hard", candidate)
            self.write(review.CONFIG, json.dumps(self.config).replace("role_only", "tiered").encode())
            changed = self.commit("Changed members' role-only audience")
            with self.assertRaisesRegex(ValueError, "approved Worker configuration"):
                review.review_member_release_source(self.repo, baseline, changed)

    def test_entry_notice_fixed_trial_fee_and_audit_repair_are_distinct_exact_successors(self):
        self.config["vars"]["CLOUD_MEMBER_AUDIENCE"] = "role_only"
        self.write(review.CONFIG, json.dumps(self.config).encode())
        notice_paths = review._ENTRY_NOTICE_PRODUCT_PATHS | review._CLOUD_OWNER_REFERENCE_REVIEW_PATHS
        combined_paths = review._FIXED_TRIAL_FEE_PRODUCT_PATHS | review._CLOUD_OWNER_REFERENCE_REVIEW_PATHS
        repair_paths = review._FIXED_TRIAL_FEE_AUDIT_REPAIR_PATHS | review._CLOUD_OWNER_REFERENCE_REVIEW_PATHS
        for path in sorted(repair_paths):
            self.write(path, b"predecessor " + path.encode())
        baseline = self.commit("Accepted shared Cloud defaults")

        for path in sorted(notice_paths):
            self.write(path, b"entry notice " + path.encode())
        notice = self.commit("Reviewed entry notice")
        notice_digest = review._product_digest(self.repo, notice, review._ENTRY_NOTICE_PRODUCT_PATHS)

        for path in sorted(combined_paths):
            self.write(path, b"combined release " + path.encode())
        combined = self.commit("Reviewed combined fixed trial fee")
        combined_digest = review._product_digest(self.repo, combined, review._FIXED_TRIAL_FEE_PRODUCT_PATHS)

        for path in sorted(repair_paths - combined_paths):
            self.write(path, b"acceptance audit repair " + path.encode())
        repair = self.commit("Reviewed acceptance audit repair")
        repair_digest = review._product_digest(self.repo, repair, review._FIXED_TRIAL_FEE_AUDIT_REPAIR_PATHS)

        with (patch.object(review, "_ENTRY_NOTICE_BASELINE", baseline),
              patch.object(review, "_ENTRY_NOTICE_PRODUCT_SHA256", notice_digest),
              patch.object(review, "_FIXED_TRIAL_FEE_PRODUCT_SHA256", combined_digest),
              patch.object(review, "_FIXED_TRIAL_FEE_AUDIT_REPAIR_SHA256", repair_digest)):
            self.assertEqual(review.review_member_release_source(self.repo, baseline, notice)["schema"],
                             review.ENTRY_NOTICE_REVIEW_SCHEMA)
            result = review.review_member_release_source(self.repo, baseline, combined)
            self.assertEqual(result["schema"], review.FIXED_TRIAL_FEE_REVIEW_SCHEMA)
            self.assertEqual(result["member_audience"], "role_only")
            self.assertTrue(result["owner_only_gate_preserved"])

            repaired = review.review_member_release_source(self.repo, baseline, repair)
            self.assertEqual(repaired["schema"], review.FIXED_TRIAL_FEE_REVIEW_SCHEMA)
            self.assertEqual(repaired["member_audience"], "role_only")
            self.assertTrue(repaired["owner_only_gate_preserved"])

            self.write("weak_early_beta/new_a/continuing_acceptance.py", b"unreviewed acceptance audit")
            changed = self.commit("Unreviewed acceptance audit")
            with self.assertRaisesRegex(ValueError, "acceptance audit repair differs from the reviewed bytes"):
                review.review_member_release_source(self.repo, baseline, changed)

            self.git("reset", "--hard", combined)
            self.write("weak_early_beta/new_a/release_maintenance.py", b"unreviewed rollback handling")
            changed = self.commit("Unreviewed rollback behavior")
            with self.assertRaisesRegex(ValueError, "Fixed Cloud trial fee successor differs from the reviewed bytes"):
                review.review_member_release_source(self.repo, baseline, changed)

    def test_free_completed_history_and_analytics_requires_the_exact_tiered_release(self):
        config = json.dumps(self.config, indent=2).encode()
        config = config.replace(b'    "CLOUD_MEMBER_VIEW_ENABLED": "true",\n',
                                review._ROLE_ONLY_CONFIG_LINE + review._ROLE_ONLY_AUDIENCE_LINE)
        self.assertIn(review._ROLE_ONLY_AUDIENCE_LINE, config)
        self.write(review.CONFIG, config)
        paths = review._FREE_COMPLETED_ANALYTICS_PRODUCT_PATHS | review._SUCCESSOR_REVIEW_PATHS
        for path in sorted(paths - {review._FREE_COMPLETED_ANALYTICS_CALENDAR}):
            self.write(path, b"prior " + path.encode())
        baseline = self.commit("Prior role-only Cloud")
        for path in sorted(paths):
            self.write(path, b"reviewed " + path.encode())
        tiered = config.replace(review._ROLE_ONLY_AUDIENCE_LINE, review._TIERED_AUDIENCE_LINE)
        self.write(review.CONFIG, tiered)
        candidate = self.commit("Exact tiered Cloud")
        product_sha = review._product_digest(self.repo, candidate, review._FREE_COMPLETED_ANALYTICS_PRODUCT_PATHS)
        with (patch.object(review, "_FREE_COMPLETED_ANALYTICS_BASELINE", baseline),
              patch.object(review, "_FREE_COMPLETED_ANALYTICS_PRODUCT_SHA256", product_sha)):
            result = review.review_member_release_source(self.repo, baseline, candidate)
            self.assertEqual(result["schema"], review.FREE_COMPLETED_ANALYTICS_REVIEW_SCHEMA)
            self.assertEqual(result["member_audience"], "tiered")
            self.assertTrue(result["owner_only_gate_preserved"])

            self.write(review.CONFIG, tiered.replace(b'"fixed"', b'"unreviewed-role"'))
            wrong_role = self.commit("Changed Discord role")
            with self.assertRaisesRegex(ValueError, "approved Worker configuration"):
                review.review_member_release_source(self.repo, baseline, wrong_role)

            self.write(review.CONFIG, tiered)
            path = "weak-early-beta-gate/src/new-a-role-facade.ts"
            self.write(path, b"unreviewed Free access change")
            wrong_gate = self.commit("Changed reviewed Free access")
            with self.assertRaisesRegex(ValueError, "differ from the reviewed bytes"):
                review.review_member_release_source(self.repo, baseline, wrong_gate)

    def test_runner_timeout_fix_requires_exact_bytes_with_the_existing_worker_config(self):
        config = json.dumps(self.config, indent=2).encode().replace(
            b'    "CLOUD_MEMBER_VIEW_ENABLED": "true",\n', review._ROLE_ONLY_CONFIG_LINE + review._TIERED_AUDIENCE_LINE)
        self.write(review.CONFIG, config)
        paths = review._APPROVAL_TIMEOUT_PRODUCT_PATHS | review._SUCCESSOR_REVIEW_PATHS
        for path in sorted(paths - review._APPROVAL_TIMEOUT_ADDITIONS):
            self.write(path, b"prior " + path.encode())
        baseline = self.commit("Approved tiered worker")
        for path in sorted(paths):
            self.write(path, b"reviewed " + path.encode())
        candidate = self.commit("Fix local approval timeout")
        product_sha = review._product_digest(self.repo, candidate, review._APPROVAL_TIMEOUT_PRODUCT_PATHS)
        with (patch.object(review, "_APPROVAL_TIMEOUT_BASELINE", baseline),
              patch.object(review, "_APPROVAL_TIMEOUT_PRODUCT_SHA256", product_sha)):
            result = review.review_member_release_source(self.repo, baseline, candidate)
            self.assertEqual(result["schema"], review.APPROVAL_TIMEOUT_REVIEW_SCHEMA)
            self.assertEqual(result["member_audience"], "tiered")
            self.write("scripts/windows/preflight-reconciliation.mjs", b"unreviewed recovery")
            with self.assertRaisesRegex(ValueError, "approval-timeout successor differs from the reviewed bytes"):
                review.review_member_release_source(self.repo, baseline, self.commit("Change recovery"))

    def test_completed_premium_legacy_copy_requires_exact_bytes_and_existing_roles(self):
        config = json.dumps(self.config, indent=2).encode().replace(
            b'    "CLOUD_MEMBER_VIEW_ENABLED": "true",\n', review._ROLE_ONLY_CONFIG_LINE + review._TIERED_AUDIENCE_LINE)
        self.write(review.CONFIG, config)
        paths = review._PREMIUM_LEGACY_PRODUCT_PATHS | review._SUCCESSOR_REVIEW_PATHS
        for path in sorted(paths - review._PREMIUM_LEGACY_ADDITIONS):
            self.write(path, b"prior " + path.encode())
        baseline = self.commit("Approved tiered worker")
        for path in sorted(paths):
            self.write(path, b"reviewed " + path.encode())
        candidate = self.commit("Fix local approval timeout")
        product_sha = review._product_digest(self.repo, candidate, review._PREMIUM_LEGACY_PRODUCT_PATHS)
        with (patch.object(review, "_PREMIUM_LEGACY_BASELINE", baseline),
              patch.object(review, "_PREMIUM_LEGACY_PRODUCT_SHA256", product_sha)):
            result = review.review_member_release_source(self.repo, baseline, candidate)
            self.assertEqual(result["schema"], review.PREMIUM_LEGACY_REVIEW_SCHEMA)
            self.assertEqual(result["member_audience"], "tiered")
            self.write("scripts/windows/cloud-premium-references/PREMIUM_LEGACY_WORKER.mjs", b"unreviewed recovery")
            with self.assertRaisesRegex(ValueError, "Premium legacy successor differs from the reviewed bytes"):
                review.review_member_release_source(self.repo, baseline, self.commit("Change recovery"))

    def test_fundamental_retention_and_card_successor_pin_exact_product_and_keep_roles(self):
        config = json.dumps(self.config, indent=2).encode().replace(
            b'    "CLOUD_MEMBER_VIEW_ENABLED": "true",\n', review._ROLE_ONLY_CONFIG_LINE + review._TIERED_AUDIENCE_LINE)
        self.write(review.CONFIG, config)
        paths = review._FUNDAMENTAL_RETENTION_PRODUCT_PATHS | review._SUCCESSOR_REVIEW_PATHS
        for path in sorted(paths):
            self.write(path, b"prior " + path.encode())
        baseline = self.commit("Approved legacy workflow")
        for path in sorted(paths):
            self.write(path, b"reviewed " + path.encode())
        candidate = self.commit("Retain verified analysis and display cards")
        product_sha = review._product_digest(self.repo, candidate, review._FUNDAMENTAL_RETENTION_PRODUCT_PATHS)
        with (patch.object(review, "_FUNDAMENTAL_RETENTION_BASELINE", baseline),
              patch.object(review, "_FUNDAMENTAL_RETENTION_PRODUCT_SHA256", product_sha)):
            result = review.review_member_release_source(self.repo, baseline, candidate)
            self.assertEqual(result["schema"], review.FUNDAMENTAL_RETENTION_REVIEW_SCHEMA)
            self.assertEqual(result["member_audience"], "tiered")
            self.write("weak_early_beta/new_a/fundamentals.py", b"unreviewed research")
            with self.assertRaisesRegex(ValueError, "retention successor differs from the reviewed bytes"):
                review.review_member_release_source(self.repo, baseline, self.commit("Change research"))

    def test_premium_runtime_recovery_pins_the_exact_procedure_without_widening_member_access(self):
        config=json.dumps(self.config,indent=2).encode().replace(
            b'    "CLOUD_MEMBER_VIEW_ENABLED": "true",\n',review._ROLE_ONLY_CONFIG_LINE+review._TIERED_AUDIENCE_LINE)
        self.write(review.CONFIG,config)
        paths=review._PREMIUM_RUNTIME_PRODUCT_PATHS|review._SUCCESSOR_REVIEW_PATHS
        for path in sorted(paths-review._PREMIUM_RUNTIME_ADDITIONS):
            self.write(path,b'prior '+path.encode())
        baseline=self.commit('Approved retention and cards')
        for path in sorted(paths):
            self.write(path,b'reviewed '+path.encode())
        candidate=self.commit('Restore normal Premium runtime and exact completed-claim recovery')
        product_sha=review._product_digest(self.repo,candidate,review._PREMIUM_RUNTIME_PRODUCT_PATHS)
        with (patch.object(review,'_PREMIUM_RUNTIME_BASELINE',baseline),
              patch.object(review,'_PREMIUM_RUNTIME_PRODUCT_SHA256',product_sha)):
            result=review.review_member_release_source(self.repo,baseline,candidate)
            self.assertEqual(result['schema'],review.PREMIUM_RUNTIME_REVIEW_SCHEMA)
            self.assertEqual(result['member_audience'],'tiered')
            self.write('scripts/windows/new-a-completed-fundamental-recovery.mjs',b'unreviewed detection replay')
            with self.assertRaisesRegex(ValueError,'runtime successor differs from the reviewed bytes'):
                review.review_member_release_source(self.repo,baseline,self.commit('Change recovery boundary'))

    def test_source_baseline_rejects_unreviewed_scope_or_bytes_and_retains_auth(self):
        config = json.dumps(self.config, indent=2).encode().replace(
            b'    "CLOUD_MEMBER_VIEW_ENABLED": "true",\n', review._ROLE_ONLY_CONFIG_LINE + review._TIERED_AUDIENCE_LINE)
        self.write(review.CONFIG, config)
        paths = review._SOURCE_BASELINE_PRODUCT_PATHS | review._SUCCESSOR_REVIEW_PATHS
        for path in sorted(paths - review._SOURCE_BASELINE_ADDITIONS):
            self.write(path, b"prior " + path.encode())
        baseline = self.commit("Approved card display")
        for path in sorted(paths):
            self.write(path, b"reviewed " + path.encode())
        candidate = self.commit("Reconcile upload and link confirmed openings")
        product_sha = review._product_digest(self.repo, candidate, review._SOURCE_BASELINE_PRODUCT_PATHS)
        with (patch.object(review, "_SOURCE_BASELINE_BASELINE", baseline),
              patch.object(review, "_SOURCE_BASELINE_PRODUCT_SHA256", product_sha)):
            result = review.review_member_release_source(self.repo, baseline, candidate)
            self.assertEqual(result["schema"], review.SOURCE_BASELINE_REVIEW_SCHEMA)
            self.assertEqual(result["member_audience"], "tiered")
            self.write(review.ENTRY, b"unreviewed authentication")
            with self.assertRaisesRegex(ValueError, "existing Discord or owner authorization"):
                review.review_member_release_source(self.repo, baseline, self.commit("Change authentication"))
            self.write(review.ENTRY, review.git(self.repo, "show", f"{candidate}:{review.ENTRY}"))
            self.write("weak-early-beta-gate/scripts/new-a-ui-source/assets/member-loader.js", b"unreviewed retry")
            with self.assertRaisesRegex(ValueError, "source baseline successor differs from the reviewed bytes"):
                review.review_member_release_source(self.repo, baseline, self.commit("Broaden retry"))

    def test_fundamental_batch_rejects_unreviewed_scope_or_bytes_and_retains_auth(self):
        config = json.dumps(self.config, indent=2).encode().replace(
            b'    "CLOUD_MEMBER_VIEW_ENABLED": "true",\n', review._ROLE_ONLY_CONFIG_LINE + review._TIERED_AUDIENCE_LINE)
        self.write(review.CONFIG, config)
        paths = review._FUNDAMENTAL_BATCH_PRODUCT_PATHS | review._SUCCESSOR_REVIEW_PATHS
        for name in sorted(paths):
            self.write(name, b"prior " + name.encode())
        baseline = self.commit("Approved member generation")
        for name in sorted(paths):
            self.write(name, b"reviewed " + name.encode())
        candidate = self.commit("Reviewed shared fundamental pipeline")
        product_sha = review._product_digest(self.repo, candidate, review._FUNDAMENTAL_BATCH_PRODUCT_PATHS)
        with (patch.object(review, "_FUNDAMENTAL_BATCH_BASELINE", baseline),
              patch.object(review, "_FUNDAMENTAL_BATCH_PRODUCT_SHA256", product_sha)):
            result = review.review_member_release_source(self.repo, baseline, candidate)
            self.assertEqual(result["schema"], review.FUNDAMENTAL_BATCH_REVIEW_SCHEMA)
            self.assertEqual(result["member_audience"], "tiered")
            self.assertTrue(result["owner_only_gate_preserved"])
            self.write(review.ENTRY, b"unreviewed authentication")
            with self.assertRaisesRegex(ValueError, "existing Discord or owner authorization"):
                review.review_member_release_source(self.repo, baseline, self.commit("Changed authentication"))
            self.write(review.ENTRY, review.git(self.repo, "show", f"{candidate}:{review.ENTRY}"))
            name = "scripts/windows/new-a-fundamental-stage.mjs"
            self.write(name, b"unreviewed report bypass")
            with self.assertRaisesRegex(ValueError, "fundamental batch successor differs from the reviewed bytes"):
                review.review_member_release_source(self.repo, baseline, self.commit("Unreviewed validator change"))
            self.write(name, review.git(self.repo, "show", f"{candidate}:{name}"))
            self.write(review.PRESENTATION, b"unreviewed UI")
            with self.assertRaisesRegex(ValueError, "fundamental batch successor differs from the exact reviewed source scope"):
                review.review_member_release_source(self.repo, baseline, self.commit("Unrelated UI change"))

    def test_free_history_parity_rejects_unreviewed_scope_or_bytes_and_retains_auth(self):
        config = json.dumps(self.config, indent=2).encode().replace(
            b'    "CLOUD_MEMBER_VIEW_ENABLED": "true",\n', review._ROLE_ONLY_CONFIG_LINE + review._TIERED_AUDIENCE_LINE)
        self.write(review.CONFIG, config)
        paths = review._FREE_HISTORY_PARITY_PRODUCT_PATHS | review._SUCCESSOR_REVIEW_PATHS
        self.write("weak-early-beta-gate/scripts/new-a-ui-source/guide-body.html", b"unchanged help")
        for name in sorted(paths - {"weak-early-beta-gate/src/new-a-completed-history.ts"}):
            self.write(name, b"prior " + name.encode())
        baseline = self.commit("Approved member generation")
        for name in sorted(paths):
            self.write(name, b"reviewed " + name.encode())
        candidate = self.commit("Reviewed shared fundamental pipeline")
        product_sha = review._product_digest(self.repo, candidate, review._FREE_HISTORY_PARITY_PRODUCT_PATHS)
        with (patch.object(review, "_FREE_HISTORY_PARITY_BASELINE", baseline),
              patch.object(review, "_FREE_HISTORY_PARITY_PRODUCT_SHA256", product_sha)):
            result = review.review_member_release_source(self.repo, baseline, candidate)
            self.assertEqual(result["schema"], review.FREE_HISTORY_PARITY_REVIEW_SCHEMA)
            self.assertEqual(result["member_audience"], "tiered")
            self.assertTrue(result["owner_only_gate_preserved"])
            self.write(review.ENTRY, b"unreviewed authentication")
            with self.assertRaisesRegex(ValueError, "existing Discord or owner authorization"):
                review.review_member_release_source(self.repo, baseline, self.commit("Changed authentication"))
            self.write(review.ENTRY, review.git(self.repo, "show", f"{candidate}:{review.ENTRY}"))
            name = "weak-early-beta-gate/src/new-a-member-services.ts"
            self.write(name, b"unreviewed report bypass")
            with self.assertRaisesRegex(ValueError, "Free history parity successor differs from the reviewed bytes"):
                review.review_member_release_source(self.repo, baseline, self.commit("Unreviewed validator change"))
            self.write(name, review.git(self.repo, "show", f"{candidate}:{name}"))
            self.write("weak-early-beta-gate/scripts/new-a-ui-source/guide-body.html", b"unreviewed UI")
            with self.assertRaisesRegex(ValueError, "Free history parity successor differs from the exact reviewed source scope"):
                review.review_member_release_source(self.repo, baseline, self.commit("Unrelated UI change"))


    def test_candidate_card_rejects_unreviewed_scope_or_bytes_and_retains_auth(self):
        config = json.dumps(self.config, indent=2).encode().replace(
            b'    "CLOUD_MEMBER_VIEW_ENABLED": "true",\n', review._ROLE_ONLY_CONFIG_LINE + review._TIERED_AUDIENCE_LINE)
        self.write(review.CONFIG, config)
        paths = review._CANDIDATE_CARD_PRODUCT_PATHS | review._SUCCESSOR_REVIEW_PATHS
        self.write("weak-early-beta-gate/scripts/new-a-ui-source/guide-body.html", b"unchanged help")
        for name in sorted(paths):
            self.write(name, b"prior " + name.encode())
        baseline = self.commit("Approved member generation")
        for name in sorted(paths):
            self.write(name, b"reviewed " + name.encode())
        candidate = self.commit("Reviewed candidate and notification display")
        product_sha = review._product_digest(self.repo, candidate, review._CANDIDATE_CARD_PRODUCT_PATHS)
        with (patch.object(review, "_CANDIDATE_CARD_BASELINE", baseline),
              patch.object(review, "_CANDIDATE_CARD_PRODUCT_SHA256", product_sha)):
            result = review.review_member_release_source(self.repo, baseline, candidate)
            self.assertEqual(result["schema"], review.CANDIDATE_CARD_REVIEW_SCHEMA)
            self.assertEqual(result["member_audience"], "tiered")
            self.assertTrue(result["owner_only_gate_preserved"])
            self.write(review.ENTRY, b"unreviewed authentication")
            with self.assertRaisesRegex(ValueError, "existing Discord or owner authorization"):
                review.review_member_release_source(self.repo, baseline, self.commit("Changed authentication"))
            self.write(review.ENTRY, review.git(self.repo, "show", f"{candidate}:{review.ENTRY}"))
            name = "weak_early_beta/new_a/notifications.py"
            self.write(name, b"unreviewed sender")
            with self.assertRaisesRegex(ValueError, "Candidate card successor differs from the reviewed bytes"):
                review.review_member_release_source(self.repo, baseline, self.commit("Unreviewed sender"))
            self.write(name, review.git(self.repo, "show", f"{candidate}:{name}"))
            self.write("weak-early-beta-gate/scripts/new-a-ui-source/guide-body.html", b"unreviewed UI")
            with self.assertRaisesRegex(ValueError, "Candidate card successor differs from the exact reviewed source scope"):
                review.review_member_release_source(self.repo, baseline, self.commit("Unrelated UI change"))

    def test_append_fundamental_recovery_rejects_unreviewed_scope_bytes_and_auth(self):
        config = json.dumps(self.config, indent=2).encode().replace(
            b'    "CLOUD_MEMBER_VIEW_ENABLED": "true",\n', review._ROLE_ONLY_CONFIG_LINE + review._TIERED_AUDIENCE_LINE)
        self.write(review.CONFIG, config)
        paths = review._APPEND_FUNDAMENTAL_RECOVERY_PRODUCT_PATHS | review._SUCCESSOR_REVIEW_PATHS
        self.write("weak-early-beta-gate/scripts/new-a-ui-source/guide-body.html", b"unchanged help")
        for name in sorted(paths - review._APPEND_FUNDAMENTAL_RECOVERY_ADDITIONS):
            self.write(name, b"prior " + name.encode())
        baseline = self.commit("Approved member generation")
        for name in sorted(paths):
            self.write(name, b"reviewed " + name.encode())
        candidate = self.commit("Reviewed append-only analysis recovery")
        product_sha = review._product_digest(self.repo, candidate, review._APPEND_FUNDAMENTAL_RECOVERY_PRODUCT_PATHS)
        with (patch.object(review, "_APPEND_FUNDAMENTAL_RECOVERY_BASELINE", baseline),
              patch.object(review, "_APPEND_FUNDAMENTAL_RECOVERY_PRODUCT_SHA256", product_sha)):
            result = review.review_member_release_source(self.repo, baseline, candidate)
            self.assertEqual(result["schema"], review.APPEND_FUNDAMENTAL_RECOVERY_REVIEW_SCHEMA)
            self.assertEqual(result["member_audience"], "tiered")
            self.assertTrue(result["owner_only_gate_preserved"])
            self.write(review.ENTRY, b"unreviewed authentication")
            with self.assertRaisesRegex(ValueError, "existing Discord or owner authorization"):
                review.review_member_release_source(self.repo, baseline, self.commit("Changed authentication"))
            self.write(review.ENTRY, review.git(self.repo, "show", f"{candidate}:{review.ENTRY}"))
            name = "weak_early_beta/new_a/fundamental_append_recovery.py"
            self.write(name, b"unreviewed completion bypass")
            with self.assertRaisesRegex(ValueError, "Append fundamental recovery successor differs from the reviewed bytes"):
                review.review_member_release_source(self.repo, baseline, self.commit("Changed recovery guard"))
            self.write(name, review.git(self.repo, "show", f"{candidate}:{name}"))
            self.write("weak-early-beta-gate/scripts/new-a-ui-source/guide-body.html", b"unreviewed UI")
            with self.assertRaisesRegex(ValueError, "Append fundamental recovery successor differs from the exact reviewed source scope"):
                review.review_member_release_source(self.repo, baseline, self.commit("Unrelated UI change"))

    def test_portfolio_assets_rejects_unpinned_product_scope_bytes_and_auth(self):
        config = json.dumps(self.config, indent=2).encode().replace(
            b'    "CLOUD_MEMBER_VIEW_ENABLED": "true",\n', review._ROLE_ONLY_CONFIG_LINE + review._TIERED_AUDIENCE_LINE)
        self.write(review.CONFIG, config)
        paths = review._PORTFOLIO_ASSETS_PRODUCT_PATHS | review._SUCCESSOR_REVIEW_PATHS
        self.write("weak-early-beta-gate/scripts/new-a-ui-source/guide-body.html", b"unchanged help")
        for name in sorted(paths - review._PORTFOLIO_ASSETS_ADDITIONS):
            self.write(name, b"prior " + name.encode())
        baseline = self.commit("Approved capital cutoff source")
        for name in sorted(paths):
            self.write(name, b"reviewed " + name.encode())
        candidate = self.commit("Reviewed assets presentation")
        product_sha = review._product_digest(self.repo, candidate, review._PORTFOLIO_ASSETS_PRODUCT_PATHS)
        with patch.object(review, "_PORTFOLIO_ASSETS_BASELINE", baseline):
            with patch.object(review, "_PORTFOLIO_ASSETS_PRODUCT_SHA256", None):
                with self.assertRaisesRegex(ValueError, "product bytes are not pinned"):
                    review.review_member_release_source(self.repo, baseline, candidate)
            with patch.object(review, "_PORTFOLIO_ASSETS_PRODUCT_SHA256", product_sha):
                result = review.review_member_release_source(self.repo, baseline, candidate)
                self.assertEqual(result["schema"], review.PORTFOLIO_ASSETS_REVIEW_SCHEMA)
                self.assertEqual(result["member_audience"], "tiered")
                self.assertTrue(result["owner_only_gate_preserved"])
                for name in ("weak_early_beta/new_a/notifications.py",
                             "weak-early-beta-gate/scripts/new-a-ui-source/assets/finite-controller.js"):
                    self.write(name, b"unreviewed altered amount")
                    with self.assertRaisesRegex(ValueError, "Portfolio assets successor differs from the reviewed bytes"):
                        review.review_member_release_source(self.repo, baseline, self.commit("Changed assets bytes"))
                    self.write(name, review.git(self.repo, "show", f"{candidate}:{name}"))
                self.write(review.ENTRY, b"unreviewed authorization")
                with self.assertRaisesRegex(ValueError, "existing Discord or owner authorization"):
                    review.review_member_release_source(self.repo, baseline, self.commit("Changed authorization"))
                self.write(review.ENTRY, review.git(self.repo, "show", f"{candidate}:{review.ENTRY}"))
                self.write(review.CONFIG, config.replace(b'"tiered"', b'"role_only"'))
                with self.assertRaisesRegex(ValueError, "approved Worker configuration"):
                    review.review_member_release_source(self.repo, baseline, self.commit("Changed audience"))
                self.write(review.CONFIG, config)
                self.write("weak-early-beta-gate/scripts/new-a-ui-source/guide-body.html", b"unreviewed help")
                with self.assertRaisesRegex(ValueError, "Portfolio assets successor differs from the exact reviewed source scope"):
                    review.review_member_release_source(self.repo, baseline, self.commit("Unrelated help"))

    def test_history_display_rejects_unpinned_product_scope_bytes_and_auth(self):
        config = json.dumps(self.config, indent=2).encode().replace(
            b'    "CLOUD_MEMBER_VIEW_ENABLED": "true",\n', review._ROLE_ONLY_CONFIG_LINE + review._TIERED_AUDIENCE_LINE)
        self.write(review.CONFIG, config)
        paths = review._HISTORY_DISPLAY_PRODUCT_PATHS | review._SUCCESSOR_REVIEW_PATHS
        self.write("weak-early-beta-gate/scripts/new-a-ui-source/guide-body.html", b"unchanged help")
        for name in sorted(paths):
            self.write(name, b"prior " + name.encode())
        baseline = self.commit("Approved fundamental coverage source")
        for name in sorted(paths):
            self.write(name, b"reviewed " + name.encode())
        candidate = self.commit("Reviewed history and stock display")
        product_sha = review._product_digest(self.repo, candidate, review._HISTORY_DISPLAY_PRODUCT_PATHS)
        with patch.object(review, "_HISTORY_DISPLAY_BASELINE", baseline):
            with patch.object(review, "_HISTORY_DISPLAY_PRODUCT_SHA256", None):
                with self.assertRaisesRegex(ValueError, "product bytes are not pinned"):
                    review.review_member_release_source(self.repo, baseline, candidate)
            with patch.object(review, "_HISTORY_DISPLAY_PRODUCT_SHA256", product_sha):
                result = review.review_member_release_source(self.repo, baseline, candidate)
                self.assertEqual(result["schema"], review.HISTORY_DISPLAY_REVIEW_SCHEMA)
                self.assertEqual(result["member_audience"], "tiered")
                self.assertTrue(result["owner_only_gate_preserved"])
                for name in ("weak-early-beta-gate/scripts/new-a-ui-source/assets/member-presentation.js",
                             "weak-early-beta-gate/src/new-a-member-reference.ts"):
                    self.write(name, b"unreviewed altered amount")
                    with self.assertRaisesRegex(ValueError, "History display successor differs from the reviewed bytes"):
                        review.review_member_release_source(self.repo, baseline, self.commit("Changed assets bytes"))
                    self.write(name, review.git(self.repo, "show", f"{candidate}:{name}"))
                self.write(review.ENTRY, b"unreviewed authorization")
                with self.assertRaisesRegex(ValueError, "existing Discord or owner authorization"):
                    review.review_member_release_source(self.repo, baseline, self.commit("Changed authorization"))
                self.write(review.ENTRY, review.git(self.repo, "show", f"{candidate}:{review.ENTRY}"))
                self.write(review.CONFIG, config.replace(b'"tiered"', b'"role_only"'))
                with self.assertRaisesRegex(ValueError, "approved Worker configuration"):
                    review.review_member_release_source(self.repo, baseline, self.commit("Changed audience"))
                self.write(review.CONFIG, config)
                self.write("weak-early-beta-gate/scripts/new-a-ui-source/guide-body.html", b"unreviewed help")
                with self.assertRaisesRegex(ValueError, "History display successor differs from the exact reviewed source scope"):
                    review.review_member_release_source(self.repo, baseline, self.commit("Unrelated help"))

    def test_label_contrast_rejects_unpinned_product_scope_bytes_and_auth(self):
        config = json.dumps(self.config, indent=2).encode().replace(
            b'    "CLOUD_MEMBER_VIEW_ENABLED": "true",\n', review._ROLE_ONLY_CONFIG_LINE + review._TIERED_AUDIENCE_LINE)
        self.write(review.CONFIG, config)
        paths = review._LABEL_CONTRAST_PRODUCT_PATHS | review._SUCCESSOR_REVIEW_PATHS
        self.write("weak-early-beta-gate/scripts/new-a-ui-source/assets/owner-loader.js", b"unchanged owner renderer")
        self.write("weak_early_beta/new_a/member_reference_publication.py", b"unchanged reference publisher")
        self.write("weak-early-beta-gate/scripts/new-a-ui-source/assets/member-loader.js", b"unchanged member loader")
        for name in sorted(paths):
            self.write(name, b"prior " + name.encode())
        baseline = self.commit("Approved compact watch source")
        for name in sorted(paths):
            self.write(name, b"reviewed " + name.encode())
        candidate = self.commit("Reviewed label contrast")
        product_sha = review._product_digest(self.repo, candidate, review._LABEL_CONTRAST_PRODUCT_PATHS)
        with patch.object(review, "_LABEL_CONTRAST_BASELINE", baseline):
            with patch.object(review, "_LABEL_CONTRAST_PRODUCT_SHA256", None):
                with self.assertRaisesRegex(ValueError, "product bytes are not pinned"):
                    review.review_member_release_source(self.repo, baseline, candidate)
            with patch.object(review, "_LABEL_CONTRAST_PRODUCT_SHA256", product_sha):
                with patch.object(review, "_LABEL_CONTRAST_PRODUCT_PATHS", frozenset()):
                    with self.assertRaisesRegex(ValueError, "product bytes are not pinned"):
                        review.review_member_release_source(self.repo, baseline, candidate)
                result = review.review_member_release_source(self.repo, baseline, candidate)
                self.assertEqual(result["schema"], review.LABEL_CONTRAST_REVIEW_SCHEMA)
                self.assertEqual(result["member_audience"], "tiered")
                self.assertTrue(result["owner_only_gate_preserved"])
                for name in ("weak-early-beta-gate/scripts/new-a-ui-source/frame.html",):
                    self.write(name, b"unreviewed altered amount")
                    with self.assertRaisesRegex(ValueError, "Label contrast successor differs from the reviewed bytes"):
                        review.review_member_release_source(self.repo, baseline, self.commit("Changed assets bytes"))
                    self.write(name, review.git(self.repo, "show", f"{candidate}:{name}"))
                self.write(review.ENTRY, b"unreviewed authorization")
                with self.assertRaisesRegex(ValueError, "existing Discord or owner authorization"):
                    review.review_member_release_source(self.repo, baseline, self.commit("Changed authorization"))
                self.write(review.ENTRY, review.git(self.repo, "show", f"{candidate}:{review.ENTRY}"))
                self.write(review.CONFIG, config.replace(b'"tiered"', b'"role_only"'))
                with self.assertRaisesRegex(ValueError, "approved Worker configuration"):
                    review.review_member_release_source(self.repo, baseline, self.commit("Changed audience"))
                self.write(review.CONFIG, config)
                for name in ("weak-early-beta-gate/scripts/new-a-ui-source/assets/owner-loader.js",
                             "weak_early_beta/new_a/member_reference_publication.py",
                             "weak-early-beta-gate/scripts/new-a-ui-source/assets/member-loader.js"):
                    self.write(name, b"unreviewed non-static scope")
                    with self.assertRaisesRegex(ValueError, "Label contrast successor differs from the exact reviewed source scope"):
                        review.review_member_release_source(self.repo, baseline, self.commit("Unrelated reference or guide"))
                    self.write(name, review.git(self.repo, "show", f"{candidate}:{name}"))

    def test_compact_watch_cards_rejects_unpinned_product_scope_bytes_and_auth(self):
        config = json.dumps(self.config, indent=2).encode().replace(
            b'    "CLOUD_MEMBER_VIEW_ENABLED": "true",\n', review._ROLE_ONLY_CONFIG_LINE + review._TIERED_AUDIENCE_LINE)
        self.write(review.CONFIG, config)
        paths = review._COMPACT_WATCH_CARDS_PRODUCT_PATHS | review._SUCCESSOR_REVIEW_PATHS
        self.write("weak-early-beta-gate/scripts/new-a-ui-source/assets/owner-loader.js", b"unchanged owner renderer")
        self.write("weak_early_beta/new_a/member_reference_publication.py", b"unchanged reference publisher")
        self.write("weak-early-beta-gate/scripts/new-a-ui-source/assets/member-loader.js", b"unchanged member loader")
        for name in sorted(paths):
            self.write(name, b"prior " + name.encode())
        baseline = self.commit("Approved static stock layout source")
        for name in sorted(paths):
            self.write(name, b"reviewed " + name.encode())
        candidate = self.commit("Reviewed compact watch cards")
        product_sha = review._product_digest(self.repo, candidate, review._COMPACT_WATCH_CARDS_PRODUCT_PATHS)
        with patch.object(review, "_COMPACT_WATCH_CARDS_BASELINE", baseline):
            with patch.object(review, "_COMPACT_WATCH_CARDS_PRODUCT_SHA256", None):
                with self.assertRaisesRegex(ValueError, "product bytes are not pinned"):
                    review.review_member_release_source(self.repo, baseline, candidate)
            with patch.object(review, "_COMPACT_WATCH_CARDS_PRODUCT_SHA256", product_sha):
                with patch.object(review, "_COMPACT_WATCH_CARDS_PRODUCT_PATHS", frozenset()):
                    with self.assertRaisesRegex(ValueError, "product bytes are not pinned"):
                        review.review_member_release_source(self.repo, baseline, candidate)
                result = review.review_member_release_source(self.repo, baseline, candidate)
                self.assertEqual(result["schema"], review.COMPACT_WATCH_CARDS_REVIEW_SCHEMA)
                self.assertEqual(result["member_audience"], "tiered")
                self.assertTrue(result["owner_only_gate_preserved"])
                for name in ("weak-early-beta-gate/scripts/new-a-ui-source/frame.html",
                             "weak-early-beta-gate/scripts/new-a-ui-source/assets/member-loader.js",
                             "weak-early-beta-gate/scripts/new-a-ui-source/guide-body.html",
                             "tests/cloud_bundle_sync.test.cjs"):
                    self.write(name, b"unreviewed altered amount")
                    with self.assertRaisesRegex(ValueError, "Compact watch cards successor differs from the reviewed bytes"):
                        review.review_member_release_source(self.repo, baseline, self.commit("Changed assets bytes"))
                    self.write(name, review.git(self.repo, "show", f"{candidate}:{name}"))
                self.write(review.ENTRY, b"unreviewed authorization")
                with self.assertRaisesRegex(ValueError, "existing Discord or owner authorization"):
                    review.review_member_release_source(self.repo, baseline, self.commit("Changed authorization"))
                self.write(review.ENTRY, review.git(self.repo, "show", f"{candidate}:{review.ENTRY}"))
                self.write(review.CONFIG, config.replace(b'"tiered"', b'"role_only"'))
                with self.assertRaisesRegex(ValueError, "approved Worker configuration"):
                    review.review_member_release_source(self.repo, baseline, self.commit("Changed audience"))
                self.write(review.CONFIG, config)
                for name in ("weak-early-beta-gate/scripts/new-a-ui-source/assets/owner-loader.js",
                             "weak_early_beta/new_a/member_reference_publication.py"):
                    self.write(name, b"unreviewed non-static scope")
                    with self.assertRaisesRegex(ValueError, "Compact watch cards successor differs from the exact reviewed source scope"):
                        review.review_member_release_source(self.repo, baseline, self.commit("Unrelated reference or guide"))
                    self.write(name, review.git(self.repo, "show", f"{candidate}:{name}"))

    def test_static_stock_layout_rejects_unpinned_product_scope_bytes_and_auth(self):
        config = json.dumps(self.config, indent=2).encode().replace(
            b'    "CLOUD_MEMBER_VIEW_ENABLED": "true",\n', review._ROLE_ONLY_CONFIG_LINE + review._TIERED_AUDIENCE_LINE)
        self.write(review.CONFIG, config)
        paths = review._STATIC_STOCK_LAYOUT_PRODUCT_PATHS | review._SUCCESSOR_REVIEW_PATHS
        self.write("weak-early-beta-gate/scripts/new-a-ui-source/guide-body.html", b"unchanged help")
        self.write("weak_early_beta/new_a/member_reference_publication.py", b"unchanged reference publisher")
        for name in sorted(paths):
            self.write(name, b"prior " + name.encode())
        baseline = self.commit("Approved history display source")
        for name in sorted(paths):
            self.write(name, b"reviewed " + name.encode())
        candidate = self.commit("Reviewed static stock layout")
        product_sha = review._product_digest(self.repo, candidate, review._STATIC_STOCK_LAYOUT_PRODUCT_PATHS)
        with patch.object(review, "_STATIC_STOCK_LAYOUT_BASELINE", baseline):
            with patch.object(review, "_STATIC_STOCK_LAYOUT_PRODUCT_SHA256", None):
                with self.assertRaisesRegex(ValueError, "product bytes are not pinned"):
                    review.review_member_release_source(self.repo, baseline, candidate)
            with patch.object(review, "_STATIC_STOCK_LAYOUT_PRODUCT_SHA256", product_sha):
                with patch.object(review, "_STATIC_STOCK_LAYOUT_PRODUCT_PATHS", frozenset()):
                    with self.assertRaisesRegex(ValueError, "product bytes are not pinned"):
                        review.review_member_release_source(self.repo, baseline, candidate)
                result = review.review_member_release_source(self.repo, baseline, candidate)
                self.assertEqual(result["schema"], review.STATIC_STOCK_LAYOUT_REVIEW_SCHEMA)
                self.assertEqual(result["member_audience"], "tiered")
                self.assertTrue(result["owner_only_gate_preserved"])
                for name in ("weak-early-beta-gate/scripts/new-a-ui-source/frame.html",
                             "weak-early-beta-gate/scripts/new-a-ui-source/assets/member-loader.js"):
                    self.write(name, b"unreviewed altered amount")
                    with self.assertRaisesRegex(ValueError, "Static stock layout successor differs from the reviewed bytes"):
                        review.review_member_release_source(self.repo, baseline, self.commit("Changed assets bytes"))
                    self.write(name, review.git(self.repo, "show", f"{candidate}:{name}"))
                self.write(review.ENTRY, b"unreviewed authorization")
                with self.assertRaisesRegex(ValueError, "existing Discord or owner authorization"):
                    review.review_member_release_source(self.repo, baseline, self.commit("Changed authorization"))
                self.write(review.ENTRY, review.git(self.repo, "show", f"{candidate}:{review.ENTRY}"))
                self.write(review.CONFIG, config.replace(b'"tiered"', b'"role_only"'))
                with self.assertRaisesRegex(ValueError, "approved Worker configuration"):
                    review.review_member_release_source(self.repo, baseline, self.commit("Changed audience"))
                self.write(review.CONFIG, config)
                for name in ("weak-early-beta-gate/scripts/new-a-ui-source/guide-body.html",
                             "weak_early_beta/new_a/member_reference_publication.py"):
                    self.write(name, b"unreviewed non-static scope")
                    with self.assertRaisesRegex(ValueError, "Static stock layout successor differs from the exact reviewed source scope"):
                        review.review_member_release_source(self.repo, baseline, self.commit("Unrelated reference or guide"))
                    self.write(name, review.git(self.repo, "show", f"{candidate}:{name}"))

    def test_fundamental_coverage_compatibility_rejects_unpinned_product_scope_bytes_and_auth(self):
        config = json.dumps(self.config, indent=2).encode().replace(
            b'    "CLOUD_MEMBER_VIEW_ENABLED": "true",\n', review._ROLE_ONLY_CONFIG_LINE + review._TIERED_AUDIENCE_LINE)
        self.write(review.CONFIG, config)
        product_paths = review._FUNDAMENTAL_COVERAGE_COMPATIBILITY_PRODUCT_PATHS
        self.addCleanup(patch.stopall)
        patch.object(review, "_FUNDAMENTAL_COVERAGE_COMPATIBILITY_PRODUCT_PATHS", product_paths).start()
        paths = product_paths | review._SUCCESSOR_REVIEW_PATHS
        self.write("weak-early-beta-gate/scripts/new-a-ui-source/guide-body.html", b"unchanged help")
        for name in sorted(paths):
            self.write(name, b"prior " + name.encode())
        baseline = self.commit("Approved portfolio assets source")
        for name in sorted(paths):
            self.write(name, b"reviewed " + name.encode())
        candidate = self.commit("Reviewed fundamental recovery")
        product_sha = review._product_digest(self.repo, candidate, review._FUNDAMENTAL_COVERAGE_COMPATIBILITY_PRODUCT_PATHS)
        with patch.object(review, "_FUNDAMENTAL_COVERAGE_COMPATIBILITY_BASELINE", baseline):
            with patch.object(review, "_FUNDAMENTAL_COVERAGE_COMPATIBILITY_PRODUCT_SHA256", None):
                with self.assertRaisesRegex(ValueError, "product bytes are not pinned"):
                    review.review_member_release_source(self.repo, baseline, candidate)
            with patch.object(review, "_FUNDAMENTAL_COVERAGE_COMPATIBILITY_PRODUCT_SHA256", product_sha):
                result = review.review_member_release_source(self.repo, baseline, candidate)
                self.assertEqual(result["schema"], review.FUNDAMENTAL_COVERAGE_COMPATIBILITY_REVIEW_SCHEMA)
                self.assertEqual(result["member_audience"], "tiered")
                self.assertTrue(result["owner_only_gate_preserved"])
                for name in ("weak_early_beta/new_a/fundamental_backlog.py",
                             "tests/test_new_a_fundamental_backlog.py"):
                    self.write(name, b"unreviewed altered amount")
                    with self.assertRaisesRegex(ValueError, "Fundamental coverage compatibility successor differs from the reviewed bytes"):
                        review.review_member_release_source(self.repo, baseline, self.commit("Changed assets bytes"))
                    self.write(name, review.git(self.repo, "show", f"{candidate}:{name}"))
                self.write(review.ENTRY, b"unreviewed authorization")
                with self.assertRaisesRegex(ValueError, "existing Discord or owner authorization"):
                    review.review_member_release_source(self.repo, baseline, self.commit("Changed authorization"))
                self.write(review.ENTRY, review.git(self.repo, "show", f"{candidate}:{review.ENTRY}"))
                self.write(review.CONFIG, config.replace(b'"tiered"', b'"role_only"'))
                with self.assertRaisesRegex(ValueError, "approved Worker configuration"):
                    review.review_member_release_source(self.repo, baseline, self.commit("Changed audience"))
                self.write(review.CONFIG, config)
                self.write("weak-early-beta-gate/scripts/new-a-ui-source/guide-body.html", b"unreviewed help")
                with self.assertRaisesRegex(ValueError, "Fundamental coverage compatibility successor differs from the exact reviewed source scope"):
                    review.review_member_release_source(self.repo, baseline, self.commit("Unrelated help"))

    def test_fundamental_reliability_rejects_unpinned_product_scope_bytes_and_auth(self):
        config = json.dumps(self.config, indent=2).encode().replace(
            b'    "CLOUD_MEMBER_VIEW_ENABLED": "true",\n', review._ROLE_ONLY_CONFIG_LINE + review._TIERED_AUDIENCE_LINE)
        self.write(review.CONFIG, config)
        product_paths = frozenset({"weak_early_beta/new_a/fundamental_backlog.py", "scripts/windows/new-a-fundamental-stage.mjs"})
        additions = frozenset({"weak_early_beta/new_a/fundamental_backlog.py"})
        self.addCleanup(patch.stopall)
        patch.object(review, "_FUNDAMENTAL_RELIABILITY_PRODUCT_PATHS", product_paths).start()
        patch.object(review, "_FUNDAMENTAL_RELIABILITY_ADDITIONS", additions).start()
        paths = product_paths | review._SUCCESSOR_REVIEW_PATHS
        self.write("weak-early-beta-gate/scripts/new-a-ui-source/guide-body.html", b"unchanged help")
        for name in sorted(paths - review._FUNDAMENTAL_RELIABILITY_ADDITIONS):
            self.write(name, b"prior " + name.encode())
        baseline = self.commit("Approved portfolio assets source")
        for name in sorted(paths):
            self.write(name, b"reviewed " + name.encode())
        candidate = self.commit("Reviewed fundamental recovery")
        product_sha = review._product_digest(self.repo, candidate, review._FUNDAMENTAL_RELIABILITY_PRODUCT_PATHS)
        with patch.object(review, "_FUNDAMENTAL_RELIABILITY_BASELINE", baseline):
            with patch.object(review, "_FUNDAMENTAL_RELIABILITY_PRODUCT_SHA256", None):
                with self.assertRaisesRegex(ValueError, "product bytes are not pinned"):
                    review.review_member_release_source(self.repo, baseline, candidate)
            with patch.object(review, "_FUNDAMENTAL_RELIABILITY_PRODUCT_SHA256", product_sha):
                result = review.review_member_release_source(self.repo, baseline, candidate)
                self.assertEqual(result["schema"], review.FUNDAMENTAL_RELIABILITY_REVIEW_SCHEMA)
                self.assertEqual(result["member_audience"], "tiered")
                self.assertTrue(result["owner_only_gate_preserved"])
                for name in ("weak_early_beta/new_a/fundamental_backlog.py",
                             "scripts/windows/new-a-fundamental-stage.mjs"):
                    self.write(name, b"unreviewed altered amount")
                    with self.assertRaisesRegex(ValueError, "Fundamental reliability successor differs from the reviewed bytes"):
                        review.review_member_release_source(self.repo, baseline, self.commit("Changed assets bytes"))
                    self.write(name, review.git(self.repo, "show", f"{candidate}:{name}"))
                self.write(review.ENTRY, b"unreviewed authorization")
                with self.assertRaisesRegex(ValueError, "existing Discord or owner authorization"):
                    review.review_member_release_source(self.repo, baseline, self.commit("Changed authorization"))
                self.write(review.ENTRY, review.git(self.repo, "show", f"{candidate}:{review.ENTRY}"))
                self.write(review.CONFIG, config.replace(b'"tiered"', b'"role_only"'))
                with self.assertRaisesRegex(ValueError, "approved Worker configuration"):
                    review.review_member_release_source(self.repo, baseline, self.commit("Changed audience"))
                self.write(review.CONFIG, config)
                self.write("weak-early-beta-gate/scripts/new-a-ui-source/guide-body.html", b"unreviewed help")
                with self.assertRaisesRegex(ValueError, "Fundamental reliability successor differs from the exact reviewed source scope"):
                    review.review_member_release_source(self.repo, baseline, self.commit("Unrelated help"))

    def test_capital_cutoff_rejects_unpinned_product_unreviewed_scope_bytes_and_auth(self):
        config = json.dumps(self.config, indent=2).encode().replace(
            b'    "CLOUD_MEMBER_VIEW_ENABLED": "true",\n', review._ROLE_ONLY_CONFIG_LINE + review._TIERED_AUDIENCE_LINE)
        self.write(review.CONFIG, config)
        paths = review._CAPITAL_CUTOFF_PRODUCT_PATHS | review._SUCCESSOR_REVIEW_PATHS
        self.write("weak-early-beta-gate/scripts/new-a-ui-source/guide-body.html", b"unchanged help")
        for name in sorted(paths - review._CAPITAL_CUTOFF_ADDITIONS):
            self.write(name, b"prior " + name.encode())
        baseline = self.commit("Approved append-analysis source")
        for name in sorted(paths):
            self.write(name, b"reviewed " + name.encode())
        candidate = self.commit("Reviewed exact claim cutoff")
        product_sha = review._product_digest(self.repo, candidate, review._CAPITAL_CUTOFF_PRODUCT_PATHS)
        with patch.object(review, "_CAPITAL_CUTOFF_BASELINE", baseline):
            with patch.object(review, "_CAPITAL_CUTOFF_PRODUCT_SHA256", None):
                with self.assertRaisesRegex(ValueError, "product bytes are not pinned"):
                    review.review_member_release_source(self.repo, baseline, candidate)
            with patch.object(review, "_CAPITAL_CUTOFF_PRODUCT_SHA256", product_sha):
                result = review.review_member_release_source(self.repo, baseline, candidate)
                self.assertEqual(result["schema"], review.CAPITAL_CUTOFF_REVIEW_SCHEMA)
                self.assertEqual(result["member_audience"], "tiered")
                self.assertTrue(result["owner_only_gate_preserved"])
                self.write(review.ENTRY, b"unreviewed authorization")
                with self.assertRaisesRegex(ValueError, "existing Discord or owner authorization"):
                    review.review_member_release_source(self.repo, baseline, self.commit("Changed auth"))
                self.write(review.ENTRY, review.git(self.repo, "show", f"{candidate}:{review.ENTRY}"))
                name = "scripts/windows/cloud-premium-references/PREMIUM_CLOUD_WORKER.mjs"
                self.write(name, b"unreviewed cutoff bypass")
                with self.assertRaisesRegex(ValueError, "Capital cutoff successor differs from the reviewed bytes"):
                    review.review_member_release_source(self.repo, baseline, self.commit("Changed worker bytes"))
                self.write(name, review.git(self.repo, "show", f"{candidate}:{name}"))
                helper = "scripts/windows/cloud-premium-references/browser-source-readback.mjs"
                self.write(helper, b"unreviewed browser transport bypass")
                with self.assertRaisesRegex(ValueError, "Capital cutoff successor differs from the reviewed bytes"):
                    review.review_member_release_source(self.repo, baseline, self.commit("Changed browser proof verification"))
                self.write(helper, review.git(self.repo, "show", f"{candidate}:{helper}"))
                self.write(review.CONFIG, config.replace(b'"tiered"', b'"role_only"'))
                with self.assertRaisesRegex(ValueError, "approved Worker configuration"):
                    review.review_member_release_source(self.repo, baseline, self.commit("Changed audience"))
                self.write(review.CONFIG, config)
                self.write("weak-early-beta-gate/scripts/new-a-ui-source/guide-body.html", b"unreviewed UI")
                with self.assertRaisesRegex(ValueError, "Capital cutoff successor differs from the exact reviewed source scope"):
                    review.review_member_release_source(self.repo, baseline, self.commit("Unrelated UI"))

    def test_append_source_rejects_unreviewed_scope_or_bytes_and_retains_auth(self):
        config = json.dumps(self.config, indent=2).encode().replace(
            b'    "CLOUD_MEMBER_VIEW_ENABLED": "true",\n', review._ROLE_ONLY_CONFIG_LINE + review._TIERED_AUDIENCE_LINE)
        self.write(review.CONFIG, config)
        paths = review._APPEND_SOURCE_PRODUCT_PATHS | review._SUCCESSOR_REVIEW_PATHS
        self.write("weak-early-beta-gate/scripts/new-a-ui-source/guide-body.html", b"unchanged help")
        for name in sorted(paths - review._APPEND_SOURCE_ADDITIONS):
            self.write(name, b"prior " + name.encode())
        baseline = self.commit("Approved member generation")
        for name in sorted(paths):
            self.write(name, b"reviewed " + name.encode())
        candidate = self.commit("Reviewed shared fundamental pipeline")
        product_sha = review._product_digest(self.repo, candidate, review._APPEND_SOURCE_PRODUCT_PATHS)
        with (patch.object(review, "_APPEND_SOURCE_BASELINE", baseline),
              patch.object(review, "_APPEND_SOURCE_PRODUCT_SHA256", product_sha)):
            result = review.review_member_release_source(self.repo, baseline, candidate)
            self.assertEqual(result["schema"], review.APPEND_SOURCE_REVIEW_SCHEMA)
            self.assertEqual(result["member_audience"], "tiered")
            self.assertTrue(result["owner_only_gate_preserved"])
            self.write(review.ENTRY, b"unreviewed authentication")
            with self.assertRaisesRegex(ValueError, "existing Discord or owner authorization"):
                review.review_member_release_source(self.repo, baseline, self.commit("Changed authentication"))
            self.write(review.ENTRY, review.git(self.repo, "show", f"{candidate}:{review.ENTRY}"))
            name = "weak_early_beta/new_a/append_source.py"
            self.write(name, b"unreviewed report bypass")
            with self.assertRaisesRegex(ValueError, "Append source successor differs from the reviewed bytes"):
                review.review_member_release_source(self.repo, baseline, self.commit("Unreviewed validator change"))
            self.write(name, review.git(self.repo, "show", f"{candidate}:{name}"))
            self.write("weak-early-beta-gate/scripts/new-a-ui-source/guide-body.html", b"unreviewed UI")
            with self.assertRaisesRegex(ValueError, "Append source successor differs from the exact reviewed source scope"):
                review.review_member_release_source(self.repo, baseline, self.commit("Unrelated UI change"))


    def test_fundamental_continuation_rejects_unreviewed_scope_or_bytes_and_retains_auth(self):
        config = json.dumps(self.config, indent=2).encode().replace(
            b'    "CLOUD_MEMBER_VIEW_ENABLED": "true",\n', review._ROLE_ONLY_CONFIG_LINE + review._TIERED_AUDIENCE_LINE)
        self.write(review.CONFIG, config)
        paths = review._FUNDAMENTAL_CONTINUATION_PRODUCT_PATHS | review._SUCCESSOR_REVIEW_PATHS
        for name in sorted(paths):
            self.write(name, b"prior " + name.encode())
        baseline = self.commit("Approved member generation")
        for name in sorted(paths):
            self.write(name, b"reviewed " + name.encode())
        candidate = self.commit("Reviewed shared fundamental pipeline")
        product_sha = review._product_digest(self.repo, candidate, review._FUNDAMENTAL_CONTINUATION_PRODUCT_PATHS)
        with (patch.object(review, "_FUNDAMENTAL_CONTINUATION_BASELINE", baseline),
              patch.object(review, "_FUNDAMENTAL_CONTINUATION_PRODUCT_SHA256", product_sha)):
            result = review.review_member_release_source(self.repo, baseline, candidate)
            self.assertEqual(result["schema"], review.FUNDAMENTAL_CONTINUATION_REVIEW_SCHEMA)
            self.assertEqual(result["member_audience"], "tiered")
            self.assertTrue(result["owner_only_gate_preserved"])
            self.write(review.ENTRY, b"unreviewed authentication")
            with self.assertRaisesRegex(ValueError, "existing Discord or owner authorization"):
                review.review_member_release_source(self.repo, baseline, self.commit("Changed authentication"))
            self.write(review.ENTRY, review.git(self.repo, "show", f"{candidate}:{review.ENTRY}"))
            name = "scripts/windows/new-a-fundamental-stage.mjs"
            self.write(name, b"unreviewed report bypass")
            with self.assertRaisesRegex(ValueError, "fundamental-continuation successor differs from the reviewed bytes"):
                review.review_member_release_source(self.repo, baseline, self.commit("Unreviewed validator change"))
            self.write(name, review.git(self.repo, "show", f"{candidate}:{name}"))
            self.write(review.PRESENTATION, b"unreviewed UI")
            with self.assertRaisesRegex(ValueError, "fundamental-continuation successor differs from the exact reviewed source scope"):
                review.review_member_release_source(self.repo, baseline, self.commit("Unrelated UI change"))

    def test_help_label_rejects_unreviewed_scope_or_bytes_and_retains_auth(self):
        config = json.dumps(self.config, indent=2).encode().replace(
            b'    "CLOUD_MEMBER_VIEW_ENABLED": "true",\n', review._ROLE_ONLY_CONFIG_LINE + review._TIERED_AUDIENCE_LINE)
        self.write(review.CONFIG, config)
        paths = review._HELP_LABEL_PRODUCT_PATHS | review._SUCCESSOR_REVIEW_PATHS
        for name in sorted(paths):
            self.write(name, b"prior " + name.encode())
        baseline = self.commit("Approved member generation")
        for name in sorted(paths):
            self.write(name, b"reviewed " + name.encode())
        candidate = self.commit("Reviewed shared fundamental pipeline")
        product_sha = review._product_digest(self.repo, candidate, review._HELP_LABEL_PRODUCT_PATHS)
        with (patch.object(review, "_HELP_LABEL_BASELINE", baseline),
              patch.object(review, "_HELP_LABEL_PRODUCT_SHA256", product_sha)):
            result = review.review_member_release_source(self.repo, baseline, candidate)
            self.assertEqual(result["schema"], review.HELP_LABEL_REVIEW_SCHEMA)
            self.assertEqual(result["member_audience"], "tiered")
            self.assertTrue(result["owner_only_gate_preserved"])
            self.write(review.ENTRY, b"unreviewed authentication")
            with self.assertRaisesRegex(ValueError, "existing Discord or owner authorization"):
                review.review_member_release_source(self.repo, baseline, self.commit("Changed authentication"))
            self.write(review.ENTRY, review.git(self.repo, "show", f"{candidate}:{review.ENTRY}"))
            name = "weak-early-beta-gate/scripts/new-a-ui-source/guide-body.html"
            self.write(name, b"unreviewed report bypass")
            with self.assertRaisesRegex(ValueError, "help-label successor differs from the reviewed bytes"):
                review.review_member_release_source(self.repo, baseline, self.commit("Unreviewed validator change"))
            self.write(name, review.git(self.repo, "show", f"{candidate}:{name}"))
            self.write(review.PRESENTATION, b"unreviewed UI")
            with self.assertRaisesRegex(ValueError, "help-label successor differs from the exact reviewed source scope"):
                review.review_member_release_source(self.repo, baseline, self.commit("Unrelated UI change"))

    def test_publication_first_rejects_unreviewed_scope_or_bytes_and_retains_auth(self):
        config = json.dumps(self.config, indent=2).encode().replace(
            b'    "CLOUD_MEMBER_VIEW_ENABLED": "true",\n', review._ROLE_ONLY_CONFIG_LINE + review._TIERED_AUDIENCE_LINE)
        self.write(review.CONFIG, config)
        paths = review._PUBLICATION_FIRST_PRODUCT_PATHS | review._SUCCESSOR_REVIEW_PATHS
        for name in sorted(paths):
            self.write(name, b"prior " + name.encode())
        baseline = self.commit("Approved member generation")
        for name in sorted(paths):
            self.write(name, b"reviewed " + name.encode())
        candidate = self.commit("Reviewed shared fundamental pipeline")
        product_sha = review._product_digest(self.repo, candidate, review._PUBLICATION_FIRST_PRODUCT_PATHS)
        with (patch.object(review, "_PUBLICATION_FIRST_BASELINE", baseline),
              patch.object(review, "_PUBLICATION_FIRST_PRODUCT_SHA256", product_sha)):
            result = review.review_member_release_source(self.repo, baseline, candidate)
            self.assertEqual(result["schema"], review.PUBLICATION_FIRST_REVIEW_SCHEMA)
            self.assertEqual(result["member_audience"], "tiered")
            self.assertTrue(result["owner_only_gate_preserved"])
            self.write(review.ENTRY, b"unreviewed authentication")
            with self.assertRaisesRegex(ValueError, "existing Discord or owner authorization"):
                review.review_member_release_source(self.repo, baseline, self.commit("Changed authentication"))
            self.write(review.ENTRY, review.git(self.repo, "show", f"{candidate}:{review.ENTRY}"))
            name = "scripts/windows/weak-early-beta-daily-runner.mjs"
            self.write(name, b"unreviewed report bypass")
            with self.assertRaisesRegex(ValueError, "publication-first successor differs from the reviewed bytes"):
                review.review_member_release_source(self.repo, baseline, self.commit("Unreviewed validator change"))
            self.write(name, review.git(self.repo, "show", f"{candidate}:{name}"))
            self.write(review.PRESENTATION, b"unreviewed UI")
            with self.assertRaisesRegex(ValueError, "publication-first successor differs from the exact reviewed source scope"):
                review.review_member_release_source(self.repo, baseline, self.commit("Unrelated UI change"))

    def test_fundamental_batch_with_entry_outcomes_is_exact_and_keeps_auth(self):
        config = json.dumps(self.config, indent=2).encode().replace(
            b'    "CLOUD_MEMBER_VIEW_ENABLED": "true",\n', review._ROLE_ONLY_CONFIG_LINE + review._TIERED_AUDIENCE_LINE)
        self.write(review.CONFIG, config)
        paths = review._FUNDAMENTAL_BATCH_ENTRY_PRODUCT_PATHS | review._SUCCESSOR_REVIEW_PATHS
        for name in sorted(paths):
            self.write(name, b"prior " + name.encode())
        baseline = self.commit("Approved member generation")
        for name in sorted(paths):
            self.write(name, b"reviewed " + name.encode())
        candidate = self.commit("Reviewed shared fundamental pipeline")
        product_sha = review._product_digest(self.repo, candidate, review._FUNDAMENTAL_BATCH_ENTRY_PRODUCT_PATHS)
        with (patch.object(review, "_FUNDAMENTAL_BATCH_BASELINE", baseline),
              patch.object(review, "_FUNDAMENTAL_BATCH_ENTRY_PRODUCT_SHA256", product_sha)):
            result = review.review_member_release_source(self.repo, baseline, candidate)
            self.assertEqual(result["schema"], review.FUNDAMENTAL_BATCH_REVIEW_SCHEMA)
            self.assertEqual(result["member_audience"], "tiered")
            self.assertTrue(result["owner_only_gate_preserved"])
            self.write(review.ENTRY, b"unreviewed authentication")
            with self.assertRaisesRegex(ValueError, "existing Discord or owner authorization"):
                review.review_member_release_source(self.repo, baseline, self.commit("Changed authentication"))
            self.write(review.ENTRY, review.git(self.repo, "show", f"{candidate}:{review.ENTRY}"))
            name = "scripts/windows/new-a-fundamental-stage.mjs"
            self.write(name, b"unreviewed report bypass")
            with self.assertRaisesRegex(ValueError, "fundamental batch successor differs from the reviewed bytes"):
                review.review_member_release_source(self.repo, baseline, self.commit("Unreviewed validator change"))
            self.write(name, review.git(self.repo, "show", f"{candidate}:{name}"))
            self.write(review.PRESENTATION, b"unreviewed UI")
            with self.assertRaisesRegex(ValueError, "fundamental batch successor differs from the reviewed bytes"):
                review.review_member_release_source(self.repo, baseline, self.commit("Unrelated UI change"))

    def test_published_generation_rejects_unreviewed_scope_or_bytes_and_retains_auth(self):
        config = json.dumps(self.config, indent=2).encode().replace(
            b'    "CLOUD_MEMBER_VIEW_ENABLED": "true",\n', review._ROLE_ONLY_CONFIG_LINE + review._TIERED_AUDIENCE_LINE)
        self.write(review.CONFIG, config)
        paths = review._MEMBER_READY_PRODUCT_PATHS | review._SUCCESSOR_REVIEW_PATHS
        for path in sorted(paths):
            self.write(path, b"prior " + path.encode())
        baseline = self.commit("Approved shared member page")
        for path in sorted(paths):
            self.write(path, b"reviewed " + path.encode())
        candidate = self.commit("Retain the last published generation")
        product_sha = review._product_digest(self.repo, candidate, review._MEMBER_READY_PRODUCT_PATHS)
        with (patch.object(review, "_MEMBER_READY_BASELINE", baseline),
              patch.object(review, "_MEMBER_READY_PRODUCT_SHA256", product_sha)):
            result = review.review_member_release_source(self.repo, baseline, candidate)
            self.assertEqual(result["schema"], review.MEMBER_READY_REVIEW_SCHEMA)
            self.assertEqual(result["member_audience"], "tiered")
            self.assertTrue(result["owner_only_gate_preserved"])
            self.write(review.ENTRY, b"unreviewed authentication")
            with self.assertRaisesRegex(ValueError, "existing Discord or owner authorization"):
                review.review_member_release_source(self.repo, baseline, self.commit("Change authentication"))
            self.write(review.ENTRY, review.git(self.repo, "show", f"{candidate}:{review.ENTRY}"))
            self.write("weak-early-beta-gate/src/new-a-member-current.ts", b"unreviewed current source")
            with self.assertRaisesRegex(ValueError, "published generation successor differs from the reviewed bytes"):
                review.review_member_release_source(self.repo, baseline, self.commit("Accept an unverified source"))

    def test_hold_heading_rejects_unreviewed_scope_or_bytes_and_retains_auth(self):
        config = json.dumps(self.config, indent=2).encode().replace(
            b'    "CLOUD_MEMBER_VIEW_ENABLED": "true",\n', review._ROLE_ONLY_CONFIG_LINE + review._TIERED_AUDIENCE_LINE)
        self.write(review.CONFIG, config)
        paths = review._HOLD_HEADING_PRODUCT_PATHS | review._SUCCESSOR_REVIEW_PATHS
        for path in sorted(paths):
            self.write(path, b"prior " + path.encode())
        baseline = self.commit("Approved card display")
        for path in sorted(paths):
            self.write(path, b"reviewed " + path.encode())
        candidate = self.commit("Reconcile upload and link confirmed openings")
        product_sha = review._product_digest(self.repo, candidate, review._HOLD_HEADING_PRODUCT_PATHS)
        with (patch.object(review, "_HOLD_HEADING_BASELINE", baseline),
              patch.object(review, "_HOLD_HEADING_PRODUCT_SHA256", product_sha)):
            result = review.review_member_release_source(self.repo, baseline, candidate)
            self.assertEqual(result["schema"], review.HOLD_HEADING_REVIEW_SCHEMA)
            self.assertEqual(result["member_audience"], "tiered")
            self.write(review.ENTRY, b"unreviewed authentication")
            with self.assertRaisesRegex(ValueError, "existing Discord or owner authorization"):
                review.review_member_release_source(self.repo, baseline, self.commit("Change authentication"))
            self.write(review.ENTRY, review.git(self.repo, "show", f"{candidate}:{review.ENTRY}"))
            self.write("weak-early-beta-gate/scripts/new-a-ui-source/assets/member-loader.js", b"unreviewed retry")
            with self.assertRaisesRegex(ValueError, "hold heading successor differs from the reviewed bytes"):
                review.review_member_release_source(self.repo, baseline, self.commit("Broaden retry"))

    def test_settled_history_rejects_unreviewed_scope_or_bytes_and_retains_auth(self):
        config = json.dumps(self.config, indent=2).encode().replace(
            b'    "CLOUD_MEMBER_VIEW_ENABLED": "true",\n', review._ROLE_ONLY_CONFIG_LINE + review._TIERED_AUDIENCE_LINE)
        self.write(review.CONFIG, config)
        paths = review._SETTLED_HISTORY_PRODUCT_PATHS | review._SUCCESSOR_REVIEW_PATHS
        for path in sorted(paths):
            self.write(path, b"prior " + path.encode())
        baseline = self.commit("Approved card display")
        for path in sorted(paths):
            self.write(path, b"reviewed " + path.encode())
        candidate = self.commit("Reconcile upload and link confirmed openings")
        product_sha = review._product_digest(self.repo, candidate, review._SETTLED_HISTORY_PRODUCT_PATHS)
        with (patch.object(review, "_SETTLED_HISTORY_BASELINE", baseline),
              patch.object(review, "_SETTLED_HISTORY_PRODUCT_SHA256", product_sha)):
            result = review.review_member_release_source(self.repo, baseline, candidate)
            self.assertEqual(result["schema"], review.SETTLED_HISTORY_REVIEW_SCHEMA)
            self.assertEqual(result["member_audience"], "tiered")
            self.write(review.ENTRY, b"unreviewed authentication")
            with self.assertRaisesRegex(ValueError, "existing Discord or owner authorization"):
                review.review_member_release_source(self.repo, baseline, self.commit("Change authentication"))
            self.write(review.ENTRY, review.git(self.repo, "show", f"{candidate}:{review.ENTRY}"))
            self.write("weak-early-beta-gate/scripts/new-a-ui-source/assets/member-loader.js", b"unreviewed retry")
            with self.assertRaisesRegex(ValueError, "settled history successor differs from the reviewed bytes"):
                review.review_member_release_source(self.repo, baseline, self.commit("Broaden retry"))

    def test_card_editorial_rejects_unreviewed_scope_or_bytes_and_retains_auth(self):
        config = json.dumps(self.config, indent=2).encode().replace(
            b'    "CLOUD_MEMBER_VIEW_ENABLED": "true",\n', review._ROLE_ONLY_CONFIG_LINE + review._TIERED_AUDIENCE_LINE)
        self.write(review.CONFIG, config)
        paths = review._CARD_EDITORIAL_PRODUCT_PATHS | review._SUCCESSOR_REVIEW_PATHS
        for path in sorted(paths - review._CARD_EDITORIAL_ADDITIONS):
            self.write(path, b"prior " + path.encode())
        baseline = self.commit("Approved card display")
        for path in sorted(paths):
            self.write(path, b"reviewed " + path.encode())
        candidate = self.commit("Reconcile upload and link confirmed openings")
        product_sha = review._product_digest(self.repo, candidate, review._CARD_EDITORIAL_PRODUCT_PATHS)
        with (patch.object(review, "_CARD_EDITORIAL_BASELINE", baseline),
              patch.object(review, "_CARD_EDITORIAL_PRODUCT_SHA256", product_sha)):
            result = review.review_member_release_source(self.repo, baseline, candidate)
            self.assertEqual(result["schema"], review.CARD_EDITORIAL_REVIEW_SCHEMA)
            self.assertEqual(result["member_audience"], "tiered")
            self.write(review.ENTRY, b"unreviewed authentication")
            with self.assertRaisesRegex(ValueError, "existing Discord or owner authorization"):
                review.review_member_release_source(self.repo, baseline, self.commit("Change authentication"))
            self.write(review.ENTRY, review.git(self.repo, "show", f"{candidate}:{review.ENTRY}"))
            self.write("weak_early_beta/new_a/fundamental_corrections.py", b"unreviewed retry")
            with self.assertRaisesRegex(ValueError, "card editorial successor differs from the reviewed bytes"):
                review.review_member_release_source(self.repo, baseline, self.commit("Broaden retry"))

    def test_publication_recovery_rejects_unreviewed_scope_or_bytes_and_retains_auth(self):
        config = json.dumps(self.config, indent=2).encode().replace(
            b'    "CLOUD_MEMBER_VIEW_ENABLED": "true",\n', review._ROLE_ONLY_CONFIG_LINE + review._TIERED_AUDIENCE_LINE)
        self.write(review.CONFIG, config)
        paths = review._PUBLICATION_RECOVERY_PRODUCT_PATHS | review._SUCCESSOR_REVIEW_PATHS
        for path in sorted(paths):
            self.write(path, b"prior " + path.encode())
        baseline = self.commit("Approved card display")
        for path in sorted(paths):
            self.write(path, b"reviewed " + path.encode())
        candidate = self.commit("Reconcile upload and link confirmed openings")
        product_sha = review._product_digest(self.repo, candidate, review._PUBLICATION_RECOVERY_PRODUCT_PATHS)
        with (patch.object(review, "_PUBLICATION_RECOVERY_BASELINE", baseline),
              patch.object(review, "_PUBLICATION_RECOVERY_PRODUCT_SHA256", product_sha)):
            result = review.review_member_release_source(self.repo, baseline, candidate)
            self.assertEqual(result["schema"], review.PUBLICATION_RECOVERY_REVIEW_SCHEMA)
            self.assertEqual(result["member_audience"], "tiered")
            self.write(review.ENTRY, b"unreviewed authentication")
            with self.assertRaisesRegex(ValueError, "existing Discord or owner authorization"):
                review.review_member_release_source(self.repo, baseline, self.commit("Change authentication"))
            self.write(review.ENTRY, review.git(self.repo, "show", f"{candidate}:{review.ENTRY}"))
            self.write("weak_early_beta/new_a/member_publisher.py", b"unreviewed retry")
            with self.assertRaisesRegex(ValueError, "publication recovery successor differs from the reviewed bytes"):
                review.review_member_release_source(self.repo, baseline, self.commit("Broaden retry"))

    def test_card_display_rejects_unreviewed_scope_or_bytes_and_retains_auth(self):
        config = json.dumps(self.config, indent=2).encode().replace(
            b'    "CLOUD_MEMBER_VIEW_ENABLED": "true",\n', review._ROLE_ONLY_CONFIG_LINE + review._TIERED_AUDIENCE_LINE)
        self.write(review.CONFIG, config)
        paths = review._CARD_DISPLAY_PRODUCT_PATHS | review._SUCCESSOR_REVIEW_PATHS
        for path in sorted(paths):
            self.write(path, b"prior " + path.encode())
        baseline = self.commit("Approved Premium runtime")
        for path in sorted(paths):
            self.write(path, b"reviewed " + path.encode())
        candidate = self.commit("Open cards and distinguish candidate labels")
        product_sha = review._product_digest(self.repo, candidate, review._CARD_DISPLAY_PRODUCT_PATHS)
        with (patch.object(review, "_CARD_DISPLAY_BASELINE", baseline),
              patch.object(review, "_CARD_DISPLAY_PRODUCT_SHA256", product_sha)):
            result = review.review_member_release_source(self.repo, baseline, candidate)
            self.assertEqual(result["schema"], review.CARD_DISPLAY_REVIEW_SCHEMA)
            self.assertEqual(result["member_audience"], "tiered")
            self.write(review.ENTRY, b"unreviewed authentication")
            with self.assertRaisesRegex(ValueError, "existing Discord or owner authorization"):
                review.review_member_release_source(self.repo, baseline, self.commit("Change authentication"))
            self.write(review.ENTRY, review.git(self.repo, "show", f"{candidate}:{review.ENTRY}"))
            self.write(review.PRESENTATION, b"unreviewed display")
            with self.assertRaisesRegex(ValueError, "card display successor differs from the reviewed bytes"):
                review.review_member_release_source(self.repo, baseline, self.commit("Change presentation"))

    def test_settled_prices_require_exact_bytes_and_preserve_the_existing_tiered_boundary(self):
        config = json.dumps(self.config, indent=2).encode().replace(
            b'    "CLOUD_MEMBER_VIEW_ENABLED": "true",\n', review._ROLE_ONLY_CONFIG_LINE + review._TIERED_AUDIENCE_LINE)
        self.assertIn(review._TIERED_AUDIENCE_LINE, config)
        self.write(review.CONFIG, config)
        paths = review._SETTLED_PRICE_PRODUCT_PATHS | review._SUCCESSOR_REVIEW_PATHS
        for path in sorted(paths - review._SETTLED_PRICE_ADDITIONS):
            self.write(path, b"prior " + path.encode())
        baseline = self.commit("Approved tiered Cloud")
        for path in sorted(paths):
            self.write(path, b"reviewed " + path.encode())
        candidate = self.commit("Exact scheduled settlement")
        product_sha = review._product_digest(self.repo, candidate, review._SETTLED_PRICE_PRODUCT_PATHS)
        with (patch.object(review, "_SETTLED_PRICE_BASELINE", baseline),
              patch.object(review, "_SETTLED_PRICE_PRODUCT_SHA256", product_sha)):
            result = review.review_member_release_source(self.repo, baseline, candidate)
            self.assertEqual(result["schema"], review.SETTLED_PRICE_REVIEW_SCHEMA)
            self.assertEqual(result["member_audience"], "tiered")
            self.assertTrue(result["owner_only_gate_preserved"])

            self.write(review.CONFIG, config.replace(review._TIERED_AUDIENCE_LINE, review._ROLE_ONLY_AUDIENCE_LINE))
            with self.assertRaisesRegex(ValueError, "approved Worker configuration"):
                review.review_member_release_source(self.repo, baseline, self.commit("Changed audience"))
            self.write(review.CONFIG, config)

            original_auth = review.git(self.repo, "show", f"{candidate}:{review.ENTRY}")
            self.write(review.ENTRY, b"unreviewed authentication")
            with self.assertRaisesRegex(ValueError, "existing Discord or owner authorization"):
                review.review_member_release_source(self.repo, baseline, self.commit("Changed authentication"))
            self.write(review.ENTRY, original_auth)

            path = "weak_early_beta/new_a/settlement_recovery.py"
            self.write(path, b"unreviewed settlement behavior")
            with self.assertRaisesRegex(ValueError, "settled-price successor differs from the reviewed bytes"):
                review.review_member_release_source(self.repo, baseline, self.commit("Changed settlement"))
            self.write(path, review.git(self.repo, "show", f"{candidate}:{path}"))

            self.write(review.PRESENTATION, b"unreviewed presentation")
            with self.assertRaisesRegex(ValueError, "settled-price successor differs from the exact reviewed source scope"):
                review.review_member_release_source(self.repo, baseline, self.commit("Changed another asset"))


    def test_verified_fundamental_originals_rejects_unpinned_scope_bytes_auth_and_config(self):
        additions = frozenset({
            "tests/test_new_a_fundamental_mixed_origin.py",
            "tests/test_new_a_notification_fundamentals.py",
            "weak_early_beta/new_a/fundamental_mixed_origin.py",
            "weak_early_beta/new_a/notification_fundamentals.py",
        })
        self.assertEqual(review._VERIFIED_FUNDAMENTAL_ORIGINALS_ADDITIONS, additions)
        self.assertLessEqual(additions, review._VERIFIED_FUNDAMENTAL_ORIGINALS_PRODUCT_PATHS)
        product_paths = additions | frozenset({
            "scripts/windows/AGENTS.md",
            "scripts/windows/new-a-fundamental-stage.mjs",
            "scripts/windows/test-new-a-fundamental-stage.mjs",
        })
        self.assertEqual(review.VERIFIED_FUNDAMENTAL_ORIGINALS_REVIEW_SCHEMA,
                         "NEW_A_MEMBER_VERIFIED_FUNDAMENTAL_ORIGINALS_SUCCESSOR_SOURCE_REVIEW_V1")
        self.assertEqual(review._VERIFIED_FUNDAMENTAL_ORIGINALS_BASELINE,
                         "5440e30304509bc7d7ad78a9f00fdbc01b7a47f4")
        self.assertEqual(review._VERIFIED_FUNDAMENTAL_ORIGINALS_PRODUCT_PATHS, frozenset({
            "scripts/windows/AGENTS.md",
            "scripts/windows/cloud-premium-references/AGENTS.md",
            "scripts/windows/cloud-premium-references/AUTOMATION_PROMPT.md",
            "scripts/windows/cloud-premium-references/COPY_MANIFEST.json",
            "scripts/windows/cloud-premium-references/PREMIUM_CLOUD_WORKER.mjs",
            "scripts/windows/cloud-premium-references/SOURCE_COMPANION_REVIEW.md",
            "scripts/windows/cloud-premium-references/issuer-date-evidence.mjs",
            "scripts/windows/new-a-fundamental-stage.mjs",
            "scripts/windows/new-a-task-route.cjs",
            "scripts/windows/test-new-a-fundamental-stage.mjs",
            "scripts/windows/test-new-a-runner.mjs",
            "scripts/windows/weak-early-beta-daily-runner.mjs",
            "tests/cloud_bundle_sync.test.cjs",
            "tests/test_new_a_connection.py",
            "tests/test_new_a_delayed_recovery.py",
            "tests/test_new_a_fundamental_mixed_origin.py",
            "tests/test_new_a_notification_fundamentals.py",
            "weak_early_beta/new_a/AGENTS.md",
            "weak_early_beta/new_a/fundamental_backlog.py",
            "weak_early_beta/new_a/fundamental_mixed_origin.py",
            "weak_early_beta/new_a/notification_fundamentals.py",
            "weak_early_beta/new_a/notifications.py",
        }))
        self.assertEqual(review._VERIFIED_FUNDAMENTAL_ORIGINALS_PRODUCT_SHA256, '0ac397911e2d18b2964631134a86c9d2e5452fd276ab9a208b845c151bf207b1')
        self.assertEqual(review._SUCCESSOR_REVIEW_PATHS, frozenset({
            "weak_early_beta/new_a/member_release_source_review.py",
            "weak_early_beta/new_a/member_ordinary_acceptance.py",
            "tests/test_new_a_member_release_source_review.py",
            "tests/test_new_a_member_ordinary_acceptance.py",
        }))
        config = json.dumps(self.config, indent=2).encode().replace(
            b'    "CLOUD_MEMBER_VIEW_ENABLED": "true",\n',
            review._ROLE_ONLY_CONFIG_LINE + review._TIERED_AUDIENCE_LINE)
        self.write(review.CONFIG, config)
        paths = product_paths | review._SUCCESSOR_REVIEW_PATHS
        extra_path = "weak-early-beta-gate/scripts/new-a-ui-source/guide-body.html"
        self.write(extra_path, b"unchanged guide")
        for name in sorted(paths):
            if name not in additions:
                self.write(name, b"prior " + name.encode())
        baseline = self.commit("Synthetic approved verified-original baseline")
        for name in sorted(product_paths):
            self.write(name, b"reviewed " + name.encode())
        product_only = self.commit("Synthetic product-only candidate")
        product_sha = review._product_digest(self.repo, product_only, product_paths)
        with (patch.object(review, "_VERIFIED_FUNDAMENTAL_ORIGINALS_BASELINE", baseline),
              patch.object(review, "_VERIFIED_FUNDAMENTAL_ORIGINALS_PRODUCT_PATHS", product_paths),
              patch.object(review, "_VERIFIED_FUNDAMENTAL_ORIGINALS_PRODUCT_SHA256", product_sha)):
            with self.assertRaisesRegex(ValueError, "exact reviewed source scope"):
                review.review_member_release_source(self.repo, baseline, product_only)
            for name in sorted(review._SUCCESSOR_REVIEW_PATHS):
                self.write(name, b"reviewed " + name.encode())
            candidate = self.commit("Synthetic exact product and four review paths")
            with patch.object(review, "_VERIFIED_FUNDAMENTAL_ORIGINALS_PRODUCT_SHA256", None):
                with self.assertRaisesRegex(ValueError, "product bytes are not pinned"):
                    review.review_member_release_source(self.repo, baseline, candidate)
            with patch.object(review, "_VERIFIED_FUNDAMENTAL_ORIGINALS_PRODUCT_PATHS", frozenset()):
                with self.assertRaisesRegex(ValueError, "product bytes are not pinned"):
                    review.review_member_release_source(self.repo, baseline, candidate)
            result = review.review_member_release_source(self.repo, baseline, candidate)
            self.assertEqual(result["schema"], review.VERIFIED_FUNDAMENTAL_ORIGINALS_REVIEW_SCHEMA)
            self.assertEqual(result["member_audience"], "tiered")
            self.assertTrue(result["owner_only_gate_preserved"])
            self.assertEqual(result["member_database_id"], review.MEMBER_BINDING["database_id"])
            for name in sorted(product_paths):
                with self.subTest(altered_product=name):
                    self.write(name, b"unreviewed verified-original alteration")
                    altered = self.commit("Synthetic altered product bytes")
                    with self.assertRaisesRegex(ValueError, "reviewed bytes"):
                        review.review_member_release_source(self.repo, baseline, altered)
                    self.write(name, review.git(self.repo, "show", f"{candidate}:{name}"))
            self.write(review.ENTRY, b"unreviewed owner authorization")
            with self.assertRaisesRegex(ValueError, "existing Discord or owner authorization"):
                review.review_member_release_source(self.repo, baseline, self.commit("Synthetic changed auth"))
            self.write(review.ENTRY, review.git(self.repo, "show", f"{candidate}:{review.ENTRY}"))
            self.write(review.CONFIG, config.replace(b'"tiered"', b'"role_only"'))
            with self.assertRaisesRegex(ValueError, "approved Worker configuration"):
                review.review_member_release_source(self.repo, baseline, self.commit("Synthetic changed config"))
            self.write(review.CONFIG, config)
            self.write(extra_path, b"unreviewed extra product scope")
            with self.assertRaisesRegex(ValueError, "exact reviewed source scope"):
                review.review_member_release_source(self.repo, baseline, self.commit("Synthetic extra path"))


    def test_holding_cards_requires_exact_predecessor_scope_bytes_and_authorization(self):
        product = "weak-early-beta-gate/scripts/new-a-ui-source/assets/synthetic-holding-card.js"
        product_paths = frozenset({product, "scripts/windows/test-weak-early-beta-daily-runner.mjs"})
        self.assertEqual(review.HOLDING_CARDS_REVIEW_SCHEMA,
                         "NEW_A_MEMBER_HOLDING_CARDS_SUCCESSOR_SOURCE_REVIEW_V1")
        self.assertEqual(review._HOLDING_CARDS_BASELINE,
                         "c582189d74a5b916ee297c4a8af458ec4d1c5963")
        self.assertEqual(review._HOLDING_CARDS_PRODUCT_PATHS, frozenset({
            "scripts/windows/test-weak-early-beta-daily-runner.mjs",
            "weak-early-beta-gate/scripts/new-a-ui-source/frame.html",
        }))
        self.assertEqual(review._HOLDING_CARDS_PRODUCT_SHA256,
                         "96ec1232d2cab48a5e13c29fbb58c0dd882cf0b11f508f546f9d0eac8240c0f7")
        with (patch.object(review, "_HOLDING_CARDS_PRODUCT_PATHS", None),
              patch.object(review, "_HOLDING_CARDS_PRODUCT_SHA256", None),
              patch.object(review, "_successor_paths", side_effect=AssertionError("unpinned scope reached Git"))):
            with self.assertRaisesRegex(ValueError, "product bytes are not pinned"):
                review._member_successor(self.repo, review._HOLDING_CARDS_BASELINE, "f" * 40)
        self.assertEqual(review._SUCCESSOR_REVIEW_PATHS, frozenset({
            "weak_early_beta/new_a/member_release_source_review.py",
            "weak_early_beta/new_a/member_ordinary_acceptance.py",
            "tests/test_new_a_member_release_source_review.py",
            "tests/test_new_a_member_ordinary_acceptance.py",
        }))
        config = json.dumps(self.config, indent=2).encode().replace(
            b'    "CLOUD_MEMBER_VIEW_ENABLED": "true",\n',
            review._ROLE_ONLY_CONFIG_LINE + review._TIERED_AUDIENCE_LINE)
        self.write(review.CONFIG, config)
        runtime = "scripts/windows/weak-early-beta-daily-runner.mjs"
        self.write(runtime, b"unchanged runtime")
        for name in sorted(product_paths | review._SUCCESSOR_REVIEW_PATHS):
            self.write(name, b"prior " + name.encode())
        baseline = self.commit("Synthetic holding-card accepted predecessor")
        for name in sorted(product_paths):
            self.write(name, b"reviewed synthetic holding-card product " + name.encode())
        product_only = self.commit("Synthetic holding-card product without review metadata")
        product_sha = review._product_digest(self.repo, product_only, product_paths)
        with (patch.object(review, "_HOLDING_CARDS_BASELINE", baseline),
              patch.object(review, "_HOLDING_CARDS_PRODUCT_PATHS", product_paths),
              patch.object(review, "_HOLDING_CARDS_PRODUCT_SHA256", product_sha)):
            with self.assertRaisesRegex(ValueError, "exact reviewed source scope"):
                review.review_member_release_source(self.repo, baseline, product_only)
            for name in sorted(review._SUCCESSOR_REVIEW_PATHS):
                self.write(name, b"reviewed " + name.encode())
            candidate = self.commit("Synthetic exact frontend/test and four existing metadata files")
            for attribute, unpinned in (("_HOLDING_CARDS_PRODUCT_SHA256", None),
                                        ("_HOLDING_CARDS_PRODUCT_PATHS", frozenset())):
                with self.subTest(unpinned=attribute), patch.object(review, attribute, unpinned):
                    with self.assertRaisesRegex(ValueError, "product bytes are not pinned"):
                        review.review_member_release_source(self.repo, baseline, candidate)
            result = review.review_member_release_source(self.repo, baseline, candidate)
            self.assertEqual(result["schema"], review.HOLDING_CARDS_REVIEW_SCHEMA)
            self.assertEqual(result["accepted_owner_source"], baseline)
            self.assertEqual(result["member_audience"], "tiered")
            self.assertTrue(result["owner_only_gate_preserved"])
            self.assertEqual(result["member_database_id"], review.MEMBER_BINDING["database_id"])
            with self.assertRaises(ValueError):
                review.review_member_release_source(self.repo, self.baseline, candidate)
            for name, data, error in (
                (product, b"unreviewed frontend alteration", "reviewed bytes"),
                ("scripts/windows/test-weak-early-beta-daily-runner.mjs", b"unreviewed test alteration", "reviewed bytes"),
                (runtime, b"unreviewed runtime alteration", "exact reviewed source scope"),
                (self.prepare_path, b"prior " + self.prepare_path.encode(), "exact reviewed source scope"),
                (review.ENTRY, b"unreviewed owner authorization", "existing Discord or owner authorization"),
                (review.CONFIG, config.replace(b'"tiered"', b'"role_only"'), "approved Worker configuration"),
            ):
                with self.subTest(altered_path=name):
                    self.git("reset", "--hard", candidate)
                    self.write(name, data)
                    with self.assertRaisesRegex(ValueError, error):
                        review.review_member_release_source(self.repo, baseline,
                                                           self.commit("Synthetic rejected modification"))
            self.git("reset", "--hard", candidate)
            self.write("unreviewed-new-file.txt", b"unapproved addition")
            with self.assertRaisesRegex(ValueError, "mode or inventory"):
                review.review_member_release_source(self.repo, baseline, self.commit("Synthetic rejected new file"))
            self.git("reset", "--hard", candidate)
            self.git("rm", "-q", product)
            with self.assertRaisesRegex(ValueError, "mode or inventory"):
                review.review_member_release_source(self.repo, baseline, self.commit("Synthetic rejected deletion"))
            self.git("reset", "--hard", candidate)
            self.git("update-index", "--chmod=+x", product)
            self.git("commit", "-qm", "Synthetic rejected mode change")
            with self.assertRaisesRegex(ValueError, "mode or inventory"):
                review.review_member_release_source(self.repo, baseline, self.git("rev-parse", "HEAD"))


    def test_issuer_date_and_cache_names_requires_exact_predecessor_product_scope_and_bytes(self):
        self.assertEqual(review.ISSUER_DATE_AND_CACHE_NAMES_REVIEW_SCHEMA,
                         "NEW_A_MEMBER_ISSUER_DATE_AND_CACHE_NAMES_SUCCESSOR_SOURCE_REVIEW_V1")
        self.assertEqual(review._ISSUER_DATE_AND_CACHE_NAMES_BASELINE,
                         "0c059d12cfe61bd33706d8a0d5d96196311b0f88")
        self.assertEqual(review._ISSUER_DATE_AND_CACHE_NAMES_PRODUCT_SHA256,
                         "96a5f8d50925f6e927c06006c46b394a526cafcf80ab602119581b9e58ce19d2")
        expected = frozenset({
            "scripts/windows/cloud-premium-references/COPY_MANIFEST.json",
            "scripts/windows/cloud-premium-references/SOURCE_COMPANION_REVIEW.md",
            "scripts/windows/cloud-premium-references/issuer-date-evidence.mjs",
            "scripts/windows/new-a-fundamental-stage.mjs",
            "scripts/windows/test-issuer-date-evidence.mjs",
            "scripts/windows/test-new-a-fundamental-stage.mjs",
            "scripts/windows/test-new-a-runner.mjs",
            "scripts/windows/weak-early-beta-daily-runner.mjs",
            'tests/test_new_a_fixed_source_recovery.py',
            'tests/test_new_a_fundamental_publication_origin.py',
            'weak_early_beta/new_a/fundamental_backlog.py',
            'weak_early_beta/new_a/fundamental_publication_origin.py',
        })
        self.assertEqual(review._ISSUER_DATE_AND_CACHE_NAMES_PRODUCT_PATHS, expected)
        self.assertEqual(review._ISSUER_DATE_AND_CACHE_NAMES_ADDITIONS,
                         frozenset({"scripts/windows/test-issuer-date-evidence.mjs",
                                    "weak_early_beta/new_a/fundamental_publication_origin.py",
                                    "tests/test_new_a_fundamental_publication_origin.py"}))
        with (patch.object(review, "_ISSUER_DATE_AND_CACHE_NAMES_PRODUCT_SHA256", None),
              patch.object(review, "_successor_paths", side_effect=AssertionError("unpinned scope reached Git"))):
            with self.assertRaisesRegex(ValueError, "product bytes are not pinned"):
                review._member_successor(self.repo, review._ISSUER_DATE_AND_CACHE_NAMES_BASELINE, "f" * 40)
        config = json.dumps(self.config, indent=2).encode().replace(
            b'    "CLOUD_MEMBER_VIEW_ENABLED": "true",\n',
            review._ROLE_ONLY_CONFIG_LINE + review._TIERED_AUDIENCE_LINE)
        self.write(review.CONFIG, config)
        runtime = "scripts/windows/new-a-fundamental-backlog-recovery.mjs"
        self.write(runtime, b"unchanged runtime")
        for name in sorted((expected - review._ISSUER_DATE_AND_CACHE_NAMES_ADDITIONS) | review._SUCCESSOR_REVIEW_PATHS):
            self.write(name, b"prior " + name.encode())
        baseline = self.commit("Synthetic individual issuer-date accepted predecessor")
        for name in sorted(expected):
            self.write(name, b"reviewed synthetic issuer-date product " + name.encode())
        product_only = self.commit("Synthetic issuer-date product with a new isolated test")
        product_sha = review._product_digest(self.repo, product_only, expected)
        with (patch.object(review, "_ISSUER_DATE_AND_CACHE_NAMES_BASELINE", baseline),
              patch.object(review, "_ISSUER_DATE_AND_CACHE_NAMES_PRODUCT_SHA256", product_sha)):
            with self.assertRaisesRegex(ValueError, "exact reviewed source scope"):
                review.review_member_release_source(self.repo, baseline, product_only)
            for name in sorted(review._SUCCESSOR_REVIEW_PATHS):
                self.write(name, b"reviewed " + name.encode())
            candidate = self.commit("Synthetic exact issuer-date product and four review metadata files")
            result = review.review_member_release_source(self.repo, baseline, candidate)
            self.assertEqual(result["schema"], review.ISSUER_DATE_AND_CACHE_NAMES_REVIEW_SCHEMA)
            self.assertEqual(result["accepted_owner_source"], baseline)
            self.assertEqual(result["member_audience"], "tiered")
            self.assertTrue(result["owner_only_gate_preserved"])
            with self.assertRaises(ValueError):
                review.review_member_release_source(self.repo, self.baseline, candidate)
            for name, data, error in (
                ("scripts/windows/cloud-premium-references/issuer-date-evidence.mjs", b"unreviewed rule", "reviewed bytes"),
                ("scripts/windows/test-issuer-date-evidence.mjs", b"unreviewed test", "reviewed bytes"),
                ("weak_early_beta/new_a/fundamental_publication_origin.py", b"changed origin gate", "reviewed bytes"),
                ("weak_early_beta/new_a/fundamental_backlog.py", b"changed backlog", "reviewed bytes"),
                ("tests/test_new_a_fundamental_publication_origin.py", b"changed synthetic test", "reviewed bytes"),
                (runtime, b"changed runtime", "exact reviewed source scope"),
                (self.prepare_path, b"prior " + self.prepare_path.encode(), "exact reviewed source scope"),
                (review.ENTRY, b"changed owner authorization", "existing Discord or owner authorization"),
                (review.CONFIG, config.replace(b'"tiered"', b'"role_only"'), "approved Worker configuration"),
            ):
                with self.subTest(altered_path=name):
                    self.git("reset", "--hard", candidate)
                    self.write(name, data)
                    with self.assertRaisesRegex(ValueError, error):
                        review.review_member_release_source(self.repo, baseline, self.commit("Synthetic rejected alteration"))
            self.git("reset", "--hard", candidate)
            self.write("unreviewed-addition.txt", b"not the allowed test addition")
            with self.assertRaisesRegex(ValueError, "mode or inventory"):
                review.review_member_release_source(self.repo, baseline, self.commit("Synthetic rejected addition"))
            self.git("reset", "--hard", candidate)
            self.git("rm", "-q", "scripts/windows/cloud-premium-references/issuer-date-evidence.mjs")
            with self.assertRaisesRegex(ValueError, "mode or inventory"):
                review.review_member_release_source(self.repo, baseline, self.commit("Synthetic rejected deletion"))

    def test_loading_performance_requires_exact_predecessor_scope_bytes_and_authorization(self):
        product = "weak-early-beta-gate/scripts/new-a-ui-source/assets/synthetic-loading-performance.js"
        product_paths = frozenset({product, "scripts/windows/test-weak-early-beta-daily-runner.mjs"})
        self.assertEqual(review.LOADING_PERFORMANCE_REVIEW_SCHEMA,
                         "NEW_A_MEMBER_LOADING_PERFORMANCE_SUCCESSOR_SOURCE_REVIEW_V1")
        self.assertEqual(review._LOADING_PERFORMANCE_BASELINE,
                         "4b6ce15f654e53b907a7ab340ed9025bf69e731d")
        self.assertEqual(review._LOADING_PERFORMANCE_PRODUCT_PATHS, frozenset({
            'tests/cloud_bundle_sync.test.cjs',
            'tests/new_a_member_consistency.test.cjs',
            'tests/new_a_member_current.test.cjs',
            'weak-early-beta-gate/AGENTS.md',
            'weak-early-beta-gate/scripts/build-new-a-member-frame.mjs',
            'weak-early-beta-gate/scripts/new-a-ui-source/assets/member-loader.js',
            'weak-early-beta-gate/scripts/new-a-ui-source/frame.html',
            'weak-early-beta-gate/src/new-a-member-current.ts',
        }))
        self.assertEqual(review._LOADING_PERFORMANCE_PRODUCT_SHA256, '2c15c48a5362bdd07286192c3011fa2fbeb50d4f31cdb2c5642182860d52dd5b')
        with (patch.object(review, "_LOADING_PERFORMANCE_PRODUCT_PATHS", None),
              patch.object(review, "_LOADING_PERFORMANCE_PRODUCT_SHA256", None),
              patch.object(review, "_successor_paths", side_effect=AssertionError("unpinned scope reached Git"))):
            with self.assertRaisesRegex(ValueError, "product bytes are not pinned"):
                review._member_successor(self.repo, review._LOADING_PERFORMANCE_BASELINE, "f" * 40)
        self.assertEqual(review._SUCCESSOR_REVIEW_PATHS, frozenset({
            "weak_early_beta/new_a/member_release_source_review.py",
            "weak_early_beta/new_a/member_ordinary_acceptance.py",
            "tests/test_new_a_member_release_source_review.py",
            "tests/test_new_a_member_ordinary_acceptance.py",
        }))
        config = json.dumps(self.config, indent=2).encode().replace(
            b'    "CLOUD_MEMBER_VIEW_ENABLED": "true",\n',
            review._ROLE_ONLY_CONFIG_LINE + review._TIERED_AUDIENCE_LINE)
        self.write(review.CONFIG, config)
        runtime = "scripts/windows/weak-early-beta-daily-runner.mjs"
        self.write(runtime, b"unchanged runtime")
        for name in sorted(product_paths | review._SUCCESSOR_REVIEW_PATHS):
            self.write(name, b"prior " + name.encode())
        baseline = self.commit("Synthetic loading-performance accepted predecessor")
        for name in sorted(product_paths):
            self.write(name, b"reviewed synthetic loading-performance product " + name.encode())
        product_only = self.commit("Synthetic loading-performance product without review metadata")
        product_sha = review._product_digest(self.repo, product_only, product_paths)
        with (patch.object(review, "_LOADING_PERFORMANCE_BASELINE", baseline),
              patch.object(review, "_LOADING_PERFORMANCE_PRODUCT_PATHS", product_paths),
              patch.object(review, "_LOADING_PERFORMANCE_PRODUCT_SHA256", product_sha)):
            with self.assertRaisesRegex(ValueError, "exact reviewed source scope"):
                review.review_member_release_source(self.repo, baseline, product_only)
            for name in sorted(review._SUCCESSOR_REVIEW_PATHS):
                self.write(name, b"reviewed " + name.encode())
            candidate = self.commit("Synthetic exact frontend/test and four existing metadata files")
            for attribute, unpinned in (("_LOADING_PERFORMANCE_PRODUCT_SHA256", None),
                                        ("_LOADING_PERFORMANCE_PRODUCT_PATHS", frozenset())):
                with self.subTest(unpinned=attribute), patch.object(review, attribute, unpinned):
                    with self.assertRaisesRegex(ValueError, "product bytes are not pinned"):
                        review.review_member_release_source(self.repo, baseline, candidate)
            result = review.review_member_release_source(self.repo, baseline, candidate)
            self.assertEqual(result["schema"], review.LOADING_PERFORMANCE_REVIEW_SCHEMA)
            self.assertEqual(result["accepted_owner_source"], baseline)
            self.assertEqual(result["member_audience"], "tiered")
            self.assertTrue(result["owner_only_gate_preserved"])
            self.assertEqual(result["member_database_id"], review.MEMBER_BINDING["database_id"])
            with self.assertRaises(ValueError):
                review.review_member_release_source(self.repo, self.baseline, candidate)
            for name, data, error in (
                (product, b"unreviewed frontend alteration", "reviewed bytes"),
                ("scripts/windows/test-weak-early-beta-daily-runner.mjs", b"unreviewed test alteration", "reviewed bytes"),
                (runtime, b"unreviewed runtime alteration", "exact reviewed source scope"),
                (self.prepare_path, b"prior " + self.prepare_path.encode(), "exact reviewed source scope"),
                (review.ENTRY, b"unreviewed owner authorization", "existing Discord or owner authorization"),
                (review.CONFIG, config.replace(b'"tiered"', b'"role_only"'), "approved Worker configuration"),
            ):
                with self.subTest(altered_path=name):
                    self.git("reset", "--hard", candidate)
                    self.write(name, data)
                    with self.assertRaisesRegex(ValueError, error):
                        review.review_member_release_source(self.repo, baseline,
                                                           self.commit("Synthetic rejected modification"))
            self.git("reset", "--hard", candidate)
            self.write("unreviewed-new-file.txt", b"unapproved addition")
            with self.assertRaisesRegex(ValueError, "mode or inventory"):
                review.review_member_release_source(self.repo, baseline, self.commit("Synthetic rejected new file"))
            self.git("reset", "--hard", candidate)
            self.git("rm", "-q", product)
            with self.assertRaisesRegex(ValueError, "mode or inventory"):
                review.review_member_release_source(self.repo, baseline, self.commit("Synthetic rejected deletion"))
            self.git("reset", "--hard", candidate)
            self.git("update-index", "--chmod=+x", product)
            self.git("commit", "-qm", "Synthetic rejected mode change")
            with self.assertRaisesRegex(ValueError, "mode or inventory"):
                review.review_member_release_source(self.repo, baseline, self.git("rev-parse", "HEAD"))

    def test_analysis_before_publication_requires_exact_predecessor_product_scope_and_bytes(self):
        self.assertEqual(review.ANALYSIS_BEFORE_PUBLICATION_REVIEW_SCHEMA,
                         "NEW_A_MEMBER_ANALYSIS_BEFORE_PUBLICATION_SUCCESSOR_SOURCE_REVIEW_V1")
        self.assertEqual(review._ANALYSIS_BEFORE_PUBLICATION_BASELINE,
                         "15c128093039cc0bc0370a62dcb016164d649b45")
        self.assertEqual(review._ANALYSIS_BEFORE_PUBLICATION_PRODUCT_SHA256,
                         "1ed62f42c91502f671049d2637b99ce6cb617c613e2fac5af6d3cd1306e8199a")
        expected = frozenset(['.github/workflows/weak-early-beta-reliability.yml', 'scripts/windows/AGENTS.md', 'scripts/windows/new-a-fundamental-backlog-recovery.mjs', 'scripts/windows/new-a-task-route.cjs', 'scripts/windows/new-a-unpublished-fundamental-recovery.mjs', 'scripts/windows/test-new-a-runner.mjs', 'scripts/windows/test-new-a-unpublished-fundamental-recovery.mjs', 'scripts/windows/weak-early-beta-daily-runner.mjs', 'scripts/windows/weak-early-beta-task-entry.mjs', 'tests/new_a_member_consistency.test.cjs', 'tests/new_a_role_presentation_candidate.test.cjs', 'tests/test_new_a_connection.py', 'tests/test_new_a_delayed_recovery.py', 'tests/test_new_a_fundamental_publication_origin.py', 'tests/test_new_a_fundamental_unpublished_origin.py', 'tests/test_new_a_fundamentals.py', 'tests/test_new_a_notification_assets.py', 'tests/test_new_a_unpublished_delivery.py', 'tests/test_new_a_wrangler_response.py', 'weak-early-beta-gate/scripts/new-a-ui-source/assets/member-loader.js', 'weak-early-beta-gate/scripts/new-a-ui-source/assets/member-presentation.js', 'weak-early-beta-gate/scripts/new-a-ui-source/frame.html', 'weak_early_beta/new_a/AGENTS.md', 'weak_early_beta/new_a/cli.py', 'weak_early_beta/new_a/fundamental_backlog.py', 'weak_early_beta/new_a/fundamental_unpublished_delivery.py', 'weak_early_beta/new_a/fundamental_unpublished_origin.py', 'weak_early_beta/new_a/fundamentals.py', 'weak_early_beta/new_a/notifications.py', 'weak_early_beta/new_a/publisher.py'])
        self.assertEqual(review._ANALYSIS_BEFORE_PUBLICATION_PRODUCT_PATHS, expected)
        self.assertEqual(review._ANALYSIS_BEFORE_PUBLICATION_ADDITIONS, frozenset(['scripts/windows/new-a-unpublished-fundamental-recovery.mjs', 'scripts/windows/test-new-a-unpublished-fundamental-recovery.mjs', 'tests/test_new_a_fundamental_unpublished_origin.py', 'tests/test_new_a_unpublished_delivery.py', 'weak_early_beta/new_a/fundamental_unpublished_delivery.py', 'weak_early_beta/new_a/fundamental_unpublished_origin.py']))
        with (patch.object(review, "_ANALYSIS_BEFORE_PUBLICATION_PRODUCT_SHA256", None),
              patch.object(review, "_successor_paths", side_effect=AssertionError("unpinned scope reached Git"))):
            with self.assertRaisesRegex(ValueError, "product bytes are not pinned"):
                review._member_successor(self.repo, review._ANALYSIS_BEFORE_PUBLICATION_BASELINE, "f" * 40)
        config = json.dumps(self.config, indent=2).encode().replace(
            b'    "CLOUD_MEMBER_VIEW_ENABLED": "true",\n',
            review._ROLE_ONLY_CONFIG_LINE + review._TIERED_AUDIENCE_LINE)
        self.write(review.CONFIG, config)
        runtime = "scripts/windows/weak-early-beta-exit-reminder-runner.mjs"
        self.write(runtime, b"unchanged runtime")
        for name in sorted((expected - review._ANALYSIS_BEFORE_PUBLICATION_ADDITIONS) | review._SUCCESSOR_REVIEW_PATHS):
            self.write(name, b"prior " + name.encode())
        baseline = self.commit("Synthetic individual issuer-date accepted predecessor")
        for name in sorted(expected):
            self.write(name, b"reviewed synthetic issuer-date product " + name.encode())
        product_only = self.commit("Synthetic issuer-date product with a new isolated test")
        product_sha = review._product_digest(self.repo, product_only, expected)
        with (patch.object(review, "_ANALYSIS_BEFORE_PUBLICATION_BASELINE", baseline),
              patch.object(review, "_ANALYSIS_BEFORE_PUBLICATION_PRODUCT_SHA256", product_sha)):
            with self.assertRaisesRegex(ValueError, "exact reviewed source scope"):
                review.review_member_release_source(self.repo, baseline, product_only)
            for name in sorted(review._SUCCESSOR_REVIEW_PATHS):
                self.write(name, b"reviewed " + name.encode())
            candidate = self.commit("Synthetic exact issuer-date product and four review metadata files")
            result = review.review_member_release_source(self.repo, baseline, candidate)
            self.assertEqual(result["schema"], review.ANALYSIS_BEFORE_PUBLICATION_REVIEW_SCHEMA)
            self.assertEqual(result["accepted_owner_source"], baseline)
            self.assertEqual(result["member_audience"], "tiered")
            self.assertTrue(result["owner_only_gate_preserved"])
            with self.assertRaises(ValueError):
                review.review_member_release_source(self.repo, self.baseline, candidate)
            for name, data, error in (
                ("weak_early_beta/new_a/notifications.py", b"unreviewed notification order", "reviewed bytes"),
                ('tests/test_new_a_delayed_recovery.py', b"unreviewed compound UI or CI test bytes", "reviewed bytes"),
                ('tests/test_new_a_fundamental_publication_origin.py', b"unreviewed compound UI or CI test bytes", "reviewed bytes"),
                ('weak-early-beta-gate/scripts/new-a-ui-source/assets/member-loader.js', b"unreviewed compound UI or CI test bytes", "reviewed bytes"),
                ('weak-early-beta-gate/scripts/new-a-ui-source/assets/member-presentation.js', b"unreviewed compound UI or CI test bytes", "reviewed bytes"),
                ('weak-early-beta-gate/scripts/new-a-ui-source/frame.html', b"unreviewed compound UI or CI test bytes", "reviewed bytes"),
                ("weak_early_beta/new_a/fundamental_unpublished_origin.py", b"unreviewed rule", "reviewed bytes"),
                ("tests/test_new_a_fundamental_unpublished_origin.py", b"unreviewed test", "reviewed bytes"),
                ("weak_early_beta/new_a/fundamental_unpublished_delivery.py", b"changed origin gate", "reviewed bytes"),
                ("weak_early_beta/new_a/fundamental_backlog.py", b"changed backlog", "reviewed bytes"),
                ("tests/test_new_a_unpublished_delivery.py", b"changed synthetic test", "reviewed bytes"),
                (runtime, b"changed runtime", "exact reviewed source scope"),
                (self.prepare_path, b"prior " + self.prepare_path.encode(), "exact reviewed source scope"),
                (review.ENTRY, b"changed owner authorization", "existing Discord or owner authorization"),
                (review.CONFIG, config.replace(b'"tiered"', b'"role_only"'), "approved Worker configuration"),
            ):
                with self.subTest(altered_path=name):
                    self.git("reset", "--hard", candidate)
                    self.write(name, data)
                    with self.assertRaisesRegex(ValueError, error):
                        review.review_member_release_source(self.repo, baseline, self.commit("Synthetic rejected alteration"))
            self.git("reset", "--hard", candidate)
            self.write("unreviewed-addition.txt", b"not the allowed test addition")
            with self.assertRaisesRegex(ValueError, "mode or inventory"):
                review.review_member_release_source(self.repo, baseline, self.commit("Synthetic rejected addition"))
            self.git("reset", "--hard", candidate)
            self.git("rm", "-q", "weak_early_beta/new_a/fundamental_backlog.py")
            with self.assertRaisesRegex(ValueError, "mode or inventory"):
                review.review_member_release_source(self.repo, baseline, self.commit("Synthetic rejected deletion"))

    def test_font_size_requires_exact_predecessor_scope_bytes_and_authorization(self):
        product = "weak-early-beta-gate/scripts/new-a-ui-source/assets/synthetic-font-size.js"
        product_paths = frozenset({product, "scripts/windows/test-weak-early-beta-daily-runner.mjs"})
        self.assertEqual(review.FONT_SIZE_REVIEW_SCHEMA,
                         "NEW_A_MEMBER_FONT_SIZE_SUCCESSOR_SOURCE_REVIEW_V1")
        self.assertEqual(review._FONT_SIZE_BASELINE,
                         "cb767655cea615feece74e041859fa0465c6fc6b")
        self.assertEqual(review._FONT_SIZE_PRODUCT_PATHS, frozenset({
            'tests/new_a_member_consistency.test.cjs',
            'tests/new_a_member_worker.test.cjs',
            'tests/new_a_role_settings_candidate.test.cjs',
            'weak-early-beta-gate/scripts/new-a-ui-source/assets/finite-controller.js',
            'weak-early-beta-gate/scripts/new-a-ui-source/assets/member-loader.js',
            'weak-early-beta-gate/scripts/new-a-ui-source/assets/member-settings.js',
            'weak-early-beta-gate/scripts/new-a-ui-source/frame.html',
            'weak-early-beta-gate/src/new-a-preferences.ts',
        }))
        self.assertEqual(review._FONT_SIZE_PRODUCT_SHA256, '0cfb36e0a2e00375bd3c1ad4b11f1d6d2bce3a270587e29941d33ba6abdae5ac')
        with (patch.object(review, "_FONT_SIZE_PRODUCT_PATHS", None),
              patch.object(review, "_FONT_SIZE_PRODUCT_SHA256", None),
              patch.object(review, "_successor_paths", side_effect=AssertionError("unpinned scope reached Git"))):
            with self.assertRaisesRegex(ValueError, "product bytes are not pinned"):
                review._member_successor(self.repo, review._FONT_SIZE_BASELINE, "f" * 40)
        self.assertEqual(review._SUCCESSOR_REVIEW_PATHS, frozenset({
            "weak_early_beta/new_a/member_release_source_review.py",
            "weak_early_beta/new_a/member_ordinary_acceptance.py",
            "tests/test_new_a_member_release_source_review.py",
            "tests/test_new_a_member_ordinary_acceptance.py",
        }))
        config = json.dumps(self.config, indent=2).encode().replace(
            b'    "CLOUD_MEMBER_VIEW_ENABLED": "true",\n',
            review._ROLE_ONLY_CONFIG_LINE + review._TIERED_AUDIENCE_LINE)
        self.write(review.CONFIG, config)
        runtime = "scripts/windows/weak-early-beta-daily-runner.mjs"
        self.write(runtime, b"unchanged runtime")
        for name in sorted(product_paths | review._SUCCESSOR_REVIEW_PATHS):
            self.write(name, b"prior " + name.encode())
        baseline = self.commit("Synthetic font-size accepted predecessor")
        for name in sorted(product_paths):
            self.write(name, b"reviewed synthetic font-size product " + name.encode())
        product_only = self.commit("Synthetic font-size product without review metadata")
        product_sha = review._product_digest(self.repo, product_only, product_paths)
        with (patch.object(review, "_FONT_SIZE_BASELINE", baseline),
              patch.object(review, "_FONT_SIZE_PRODUCT_PATHS", product_paths),
              patch.object(review, "_FONT_SIZE_PRODUCT_SHA256", product_sha)):
            with self.assertRaisesRegex(ValueError, "exact reviewed source scope"):
                review.review_member_release_source(self.repo, baseline, product_only)
            for name in sorted(review._SUCCESSOR_REVIEW_PATHS):
                self.write(name, b"reviewed " + name.encode())
            candidate = self.commit("Synthetic exact frontend/test and four existing metadata files")
            for attribute, unpinned in (("_FONT_SIZE_PRODUCT_SHA256", None),
                                        ("_FONT_SIZE_PRODUCT_PATHS", frozenset())):
                with self.subTest(unpinned=attribute), patch.object(review, attribute, unpinned):
                    with self.assertRaisesRegex(ValueError, "product bytes are not pinned"):
                        review.review_member_release_source(self.repo, baseline, candidate)
            result = review.review_member_release_source(self.repo, baseline, candidate)
            self.assertEqual(result["schema"], review.FONT_SIZE_REVIEW_SCHEMA)
            self.assertEqual(result["accepted_owner_source"], baseline)
            self.assertEqual(result["member_audience"], "tiered")
            self.assertTrue(result["owner_only_gate_preserved"])
            self.assertEqual(result["member_database_id"], review.MEMBER_BINDING["database_id"])
            with self.assertRaises(ValueError):
                review.review_member_release_source(self.repo, self.baseline, candidate)
            for name, data, error in (
                (product, b"unreviewed frontend alteration", "reviewed bytes"),
                ("scripts/windows/test-weak-early-beta-daily-runner.mjs", b"unreviewed test alteration", "reviewed bytes"),
                (runtime, b"unreviewed runtime alteration", "exact reviewed source scope"),
                (self.prepare_path, b"prior " + self.prepare_path.encode(), "exact reviewed source scope"),
                (review.ENTRY, b"unreviewed owner authorization", "existing Discord or owner authorization"),
                (review.CONFIG, config.replace(b'"tiered"', b'"role_only"'), "approved Worker configuration"),
            ):
                with self.subTest(altered_path=name):
                    self.git("reset", "--hard", candidate)
                    self.write(name, data)
                    with self.assertRaisesRegex(ValueError, error):
                        review.review_member_release_source(self.repo, baseline,
                                                           self.commit("Synthetic rejected modification"))
            self.git("reset", "--hard", candidate)
            self.write("unreviewed-new-file.txt", b"unapproved addition")
            with self.assertRaisesRegex(ValueError, "mode or inventory"):
                review.review_member_release_source(self.repo, baseline, self.commit("Synthetic rejected new file"))
            self.git("reset", "--hard", candidate)
            self.git("rm", "-q", product)
            with self.assertRaisesRegex(ValueError, "mode or inventory"):
                review.review_member_release_source(self.repo, baseline, self.commit("Synthetic rejected deletion"))
            self.git("reset", "--hard", candidate)
            self.git("update-index", "--chmod=+x", product)
            self.git("commit", "-qm", "Synthetic rejected mode change")
            with self.assertRaisesRegex(ValueError, "mode or inventory"):
                review.review_member_release_source(self.repo, baseline, self.git("rev-parse", "HEAD"))

    def test_help_intro_requires_exact_predecessor_scope_bytes_and_authorization(self):
        product = "weak-early-beta-gate/scripts/new-a-ui-source/assets/synthetic-help-intro.js"
        product_paths = frozenset({product, "scripts/windows/test-weak-early-beta-daily-runner.mjs"})
        self.assertEqual(review.HELP_INTRO_REVIEW_SCHEMA,
                         "NEW_A_MEMBER_HELP_INTRO_SUCCESSOR_SOURCE_REVIEW_V1")
        self.assertEqual(review._HELP_INTRO_BASELINE, '5d533b36517f320640afe0b6f4eb7b58051396aa')
        self.assertEqual(review._HELP_INTRO_PRODUCT_PATHS, frozenset({
            'tests/cloud_bundle_sync.test.cjs',
            'weak-early-beta-gate/scripts/new-a-ui-source/guide-body.html',
        }))
        self.assertEqual(review._HELP_INTRO_PRODUCT_SHA256, '56369c54623948f2e9ad1ac53ad4227b68068b72ea6945d3fa39f1a338a3a702')
        with (patch.object(review, "_HELP_INTRO_PRODUCT_PATHS", None),
              patch.object(review, "_HELP_INTRO_PRODUCT_SHA256", None),
              patch.object(review, "_successor_paths", side_effect=AssertionError("unpinned scope reached Git"))):
            with self.assertRaisesRegex(ValueError, "product bytes are not pinned"):
                review._member_successor(self.repo, review._HELP_INTRO_BASELINE, "f" * 40)
        self.assertEqual(review._SUCCESSOR_REVIEW_PATHS, frozenset({
            "weak_early_beta/new_a/member_release_source_review.py",
            "weak_early_beta/new_a/member_ordinary_acceptance.py",
            "tests/test_new_a_member_release_source_review.py",
            "tests/test_new_a_member_ordinary_acceptance.py",
        }))
        config = json.dumps(self.config, indent=2).encode().replace(
            b'    "CLOUD_MEMBER_VIEW_ENABLED": "true",\n',
            review._ROLE_ONLY_CONFIG_LINE + review._TIERED_AUDIENCE_LINE)
        self.write(review.CONFIG, config)
        runtime = "scripts/windows/weak-early-beta-daily-runner.mjs"
        self.write(runtime, b"unchanged runtime")
        for name in sorted(product_paths | review._SUCCESSOR_REVIEW_PATHS):
            self.write(name, b"prior " + name.encode())
        baseline = self.commit("Synthetic help-intro accepted predecessor")
        for name in sorted(product_paths):
            self.write(name, b"reviewed synthetic help-intro product " + name.encode())
        product_only = self.commit("Synthetic help-intro product without review metadata")
        product_sha = review._product_digest(self.repo, product_only, product_paths)
        with (patch.object(review, "_HELP_INTRO_BASELINE", baseline),
              patch.object(review, "_HELP_INTRO_PRODUCT_PATHS", product_paths),
              patch.object(review, "_HELP_INTRO_PRODUCT_SHA256", product_sha)):
            with self.assertRaisesRegex(ValueError, "exact reviewed source scope"):
                review.review_member_release_source(self.repo, baseline, product_only)
            for name in sorted(review._SUCCESSOR_REVIEW_PATHS):
                self.write(name, b"reviewed " + name.encode())
            candidate = self.commit("Synthetic exact frontend/test and four existing metadata files")
            for attribute, unpinned in (("_HELP_INTRO_PRODUCT_SHA256", None),
                                        ("_HELP_INTRO_PRODUCT_PATHS", frozenset())):
                with self.subTest(unpinned=attribute), patch.object(review, attribute, unpinned):
                    with self.assertRaisesRegex(ValueError, "product bytes are not pinned"):
                        review.review_member_release_source(self.repo, baseline, candidate)
            result = review.review_member_release_source(self.repo, baseline, candidate)
            self.assertEqual(result["schema"], review.HELP_INTRO_REVIEW_SCHEMA)
            self.assertEqual(result["accepted_owner_source"], baseline)
            self.assertEqual(result["member_audience"], "tiered")
            self.assertTrue(result["owner_only_gate_preserved"])
            self.assertEqual(result["member_database_id"], review.MEMBER_BINDING["database_id"])
            with self.assertRaises(ValueError):
                review.review_member_release_source(self.repo, self.baseline, candidate)
            for name, data, error in (
                (product, b"unreviewed frontend alteration", "reviewed bytes"),
                ("scripts/windows/test-weak-early-beta-daily-runner.mjs", b"unreviewed test alteration", "reviewed bytes"),
                (runtime, b"unreviewed runtime alteration", "exact reviewed source scope"),
                (self.prepare_path, b"prior " + self.prepare_path.encode(), "exact reviewed source scope"),
                (review.ENTRY, b"unreviewed owner authorization", "existing Discord or owner authorization"),
                (review.CONFIG, config.replace(b'"tiered"', b'"role_only"'), "approved Worker configuration"),
            ):
                with self.subTest(altered_path=name):
                    self.git("reset", "--hard", candidate)
                    self.write(name, data)
                    with self.assertRaisesRegex(ValueError, error):
                        review.review_member_release_source(self.repo, baseline,
                                                           self.commit("Synthetic rejected modification"))
            self.git("reset", "--hard", candidate)
            self.write("unreviewed-new-file.txt", b"unapproved addition")
            with self.assertRaisesRegex(ValueError, "mode or inventory"):
                review.review_member_release_source(self.repo, baseline, self.commit("Synthetic rejected new file"))
            self.git("reset", "--hard", candidate)
            self.git("rm", "-q", product)
            with self.assertRaisesRegex(ValueError, "mode or inventory"):
                review.review_member_release_source(self.repo, baseline, self.commit("Synthetic rejected deletion"))
            self.git("reset", "--hard", candidate)
            self.git("update-index", "--chmod=+x", product)
            self.git("commit", "-qm", "Synthetic rejected mode change")
            with self.assertRaisesRegex(ValueError, "mode or inventory"):
                review.review_member_release_source(self.repo, baseline, self.git("rev-parse", "HEAD"))

    def test_purchase_requires_exact_predecessor_scope_bytes_and_authorization(self):
        product = "weak-early-beta-gate/scripts/new-a-ui-source/assets/member-presentation.js"
        product_paths = frozenset({product, "tests/new_a_role_presentation_candidate.test.cjs"})
        self.assertEqual(review.PURCHASE_REVIEW_SCHEMA,
                         "NEW_A_MEMBER_PURCHASE_SUCCESSOR_SOURCE_REVIEW_V1")
        self.assertEqual(review._PURCHASE_BASELINE, '27941562183de19a6da307f4f300898a3fbc9f20')
        self.assertEqual(review._PURCHASE_PRODUCT_PATHS, frozenset({
            'tests/new_a_role_presentation_candidate.test.cjs',
            'weak-early-beta-gate/scripts/build-new-a-member-frame.mjs',
            'weak-early-beta-gate/scripts/new-a-ui-source/assets/member-presentation.js',
        }))
        self.assertEqual(review._PURCHASE_PRODUCT_SHA256, '8dfcc30d6d4a92e574c02ce604dac9e992dfd47bf4b08f61b1a645bb9ab295a8')
        with (patch.object(review, "_PURCHASE_PRODUCT_PATHS", None),
              patch.object(review, "_PURCHASE_PRODUCT_SHA256", None),
              patch.object(review, "_successor_paths", side_effect=AssertionError("unpinned scope reached Git"))):
            with self.assertRaisesRegex(ValueError, "product bytes are not pinned"):
                review._member_successor(self.repo, review._PURCHASE_BASELINE, "f" * 40)
        self.assertEqual(review._SUCCESSOR_REVIEW_PATHS, frozenset({
            "weak_early_beta/new_a/member_release_source_review.py",
            "weak_early_beta/new_a/member_ordinary_acceptance.py",
            "tests/test_new_a_member_release_source_review.py",
            "tests/test_new_a_member_ordinary_acceptance.py",
        }))
        config = json.dumps(self.config, indent=2).encode().replace(
            b'    "CLOUD_MEMBER_VIEW_ENABLED": "true",\n',
            review._ROLE_ONLY_CONFIG_LINE + review._TIERED_AUDIENCE_LINE)
        self.write(review.CONFIG, config)
        runtime = "scripts/windows/weak-early-beta-daily-runner.mjs"
        self.write(runtime, b"unchanged runtime")
        for name in sorted(product_paths | review._SUCCESSOR_REVIEW_PATHS):
            self.write(name, b"prior " + name.encode())
        baseline = self.commit("Synthetic purchase accepted predecessor")
        for name in sorted(product_paths):
            self.write(name, b"reviewed synthetic purchase product " + name.encode())
        product_only = self.commit("Synthetic purchase product without review metadata")
        product_sha = review._product_digest(self.repo, product_only, product_paths)
        with (patch.object(review, "_PURCHASE_BASELINE", baseline),
              patch.object(review, "_PURCHASE_PRODUCT_PATHS", product_paths),
              patch.object(review, "_PURCHASE_PRODUCT_SHA256", product_sha)):
            with self.assertRaisesRegex(ValueError, "exact reviewed source scope"):
                review.review_member_release_source(self.repo, baseline, product_only)
            for name in sorted(review._SUCCESSOR_REVIEW_PATHS):
                self.write(name, b"reviewed " + name.encode())
            candidate = self.commit("Synthetic exact member view/test and four existing metadata files")
            for attribute, unpinned in (("_PURCHASE_PRODUCT_SHA256", None),
                                        ("_PURCHASE_PRODUCT_PATHS", frozenset())):
                with self.subTest(unpinned=attribute), patch.object(review, attribute, unpinned):
                    with self.assertRaisesRegex(ValueError, "product bytes are not pinned"):
                        review.review_member_release_source(self.repo, baseline, candidate)
            result = review.review_member_release_source(self.repo, baseline, candidate)
            self.assertEqual(result["schema"], review.PURCHASE_REVIEW_SCHEMA)
            self.assertEqual(result["accepted_owner_source"], baseline)
            self.assertEqual(result["member_audience"], "tiered")
            self.assertTrue(result["owner_only_gate_preserved"])
            self.assertEqual(result["member_database_id"], review.MEMBER_BINDING["database_id"])
            with self.assertRaises(ValueError):
                review.review_member_release_source(self.repo, self.baseline, candidate)
            for name, data, error in (
                (product, b"unreviewed member view alteration", "reviewed bytes"),
                ("tests/new_a_role_presentation_candidate.test.cjs", b"unreviewed test alteration", "reviewed bytes"),
                (runtime, b"unreviewed runtime alteration", "exact reviewed source scope"),
                (self.prepare_path, b"prior " + self.prepare_path.encode(), "exact reviewed source scope"),
                (review.ENTRY, b"unreviewed owner authorization", "existing Discord or owner authorization"),
                (review.CONFIG, config.replace(b'"tiered"', b'"role_only"'), "approved Worker configuration"),
            ):
                with self.subTest(altered_path=name):
                    self.git("reset", "--hard", candidate)
                    self.write(name, data)
                    with self.assertRaisesRegex(ValueError, error):
                        review.review_member_release_source(self.repo, baseline,
                                                           self.commit("Synthetic rejected modification"))
            self.git("reset", "--hard", candidate)
            self.write("unreviewed-new-file.txt", b"unapproved addition")
            with self.assertRaisesRegex(ValueError, "mode or inventory"):
                review.review_member_release_source(self.repo, baseline, self.commit("Synthetic rejected new file"))
            self.git("reset", "--hard", candidate)
            self.git("rm", "-q", product)
            with self.assertRaisesRegex(ValueError, "mode or inventory"):
                review.review_member_release_source(self.repo, baseline, self.commit("Synthetic rejected deletion"))
            self.git("reset", "--hard", candidate)
            self.git("update-index", "--chmod=+x", product)
            self.git("commit", "-qm", "Synthetic rejected mode change")
            with self.assertRaisesRegex(ValueError, "mode or inventory"):
                review.review_member_release_source(self.repo, baseline, self.git("rev-parse", "HEAD"))

    def test_christmas_beta_requires_exact_predecessor_scope_bytes_and_authorization(self):
        self.assertEqual(review.CHRISTMAS_BETA_REVIEW_SCHEMA,
                         "NEW_A_MEMBER_CHRISTMAS_BETA_SUCCESSOR_SOURCE_REVIEW_V1")
        self.assertEqual(review._CHRISTMAS_BETA_BASELINE, '837279ff92ac45823f212333d35ff927e75e52ed')
        self.assertEqual(review._CHRISTMAS_BETA_PRODUCT_PATHS, frozenset({
            'tests/new_a_member_consistency.test.cjs',
            'tests/new_a_member_worker.test.cjs',
            'tests/new_a_role_facade_candidate.test.cjs',
            'weak-early-beta-gate/scripts/new-a-ui-source/assets/member-loader.js',
            'weak-early-beta-gate/src/new-a-member-release.ts',
            'weak-early-beta-gate/src/new-a-role-facade.ts',
            'weak-early-beta-gate/src/new-a-role-integration.ts',
        }))
        self.assertEqual(review._CHRISTMAS_BETA_PRODUCT_SHA256, '5ce6fe1822ef5a1ce380671065da6d3a7130b1e038d6be4265e03ea0ca1bba5a')
        self._check_christmas_source("_CHRISTMAS_BETA", review.CHRISTMAS_BETA_REVIEW_SCHEMA)

    def test_christmas_beta_extension_requires_exact_predecessor_scope_bytes_and_authorization(self):
        self.assertEqual(review.CHRISTMAS_BETA_EXTENSION_REVIEW_SCHEMA,
                         "NEW_A_MEMBER_CHRISTMAS_BETA_EXTENSION_SUCCESSOR_SOURCE_REVIEW_V1")
        self.assertEqual(review._CHRISTMAS_BETA_EXTENSION_BASELINE,
                         "9c4712cf7aef1d35b7bb8e2b55d7f5f641c84fc7")
        self.assertEqual(review._CHRISTMAS_BETA_EXTENSION_PRODUCT_PATHS, frozenset({
            "tests/new_a_member_consistency.test.cjs",
            "tests/new_a_member_worker.test.cjs",
            "tests/new_a_role_facade_candidate.test.cjs",
            "weak-early-beta-gate/src/new-a-role-facade.ts",
        }))
        self.assertEqual(review._CHRISTMAS_BETA_EXTENSION_PRODUCT_SHA256,
                         "4b06bb528bbd24e9d806543f1361054aaffe8b634c5d5d9a72b011b840936041")
        self._check_christmas_source("_CHRISTMAS_BETA_EXTENSION", review.CHRISTMAS_BETA_EXTENSION_REVIEW_SCHEMA)

    def _check_christmas_source(self, prefix, schema):
        product = "weak-early-beta-gate/src/new-a-role-facade.ts"
        product_paths = frozenset({product, "tests/new_a_member_worker.test.cjs"})
        with (patch.object(review, prefix + "_PRODUCT_PATHS", None),
              patch.object(review, prefix + "_PRODUCT_SHA256", None),
              patch.object(review, "_successor_paths", side_effect=AssertionError("unpinned scope reached Git"))):
            with self.assertRaisesRegex(ValueError, "product bytes are not pinned"):
                review._member_successor(self.repo, getattr(review, prefix + "_BASELINE"), "f" * 40)
        self.assertEqual(review._SUCCESSOR_REVIEW_PATHS, frozenset({
            "weak_early_beta/new_a/member_release_source_review.py",
            "weak_early_beta/new_a/member_ordinary_acceptance.py",
            "tests/test_new_a_member_release_source_review.py",
            "tests/test_new_a_member_ordinary_acceptance.py",
        }))
        config = json.dumps(self.config, indent=2).encode().replace(
            b'    "CLOUD_MEMBER_VIEW_ENABLED": "true",\n',
            review._ROLE_ONLY_CONFIG_LINE + review._TIERED_AUDIENCE_LINE)
        self.write(review.CONFIG, config)
        runtime = "scripts/windows/weak-early-beta-daily-runner.mjs"
        self.write(runtime, b"unchanged runtime")
        purchase = "weak-early-beta-gate/scripts/new-a-ui-source/assets/member-presentation.js"
        self.write(purchase, b"approved purchase links")
        for name in sorted(product_paths | review._SUCCESSOR_REVIEW_PATHS):
            self.write(name, b"prior " + name.encode())
        baseline = self.commit("Synthetic christmas-beta accepted predecessor")
        for name in sorted(product_paths):
            self.write(name, b"reviewed synthetic christmas-beta product " + name.encode())
        product_only = self.commit("Synthetic christmas-beta product without review metadata")
        product_sha = review._product_digest(self.repo, product_only, product_paths)
        with (patch.object(review, prefix + "_BASELINE", baseline),
              patch.object(review, prefix + "_PRODUCT_PATHS", product_paths),
              patch.object(review, prefix + "_PRODUCT_SHA256", product_sha)):
            with self.assertRaisesRegex(ValueError, "exact reviewed source scope"):
                review.review_member_release_source(self.repo, baseline, product_only)
            for name in sorted(review._SUCCESSOR_REVIEW_PATHS):
                self.write(name, b"reviewed " + name.encode())
            candidate = self.commit("Synthetic exact member view/test and four existing metadata files")
            for attribute, unpinned in ((prefix + "_PRODUCT_SHA256", None),
                                        (prefix + "_PRODUCT_PATHS", frozenset())):
                with self.subTest(unpinned=attribute), patch.object(review, attribute, unpinned):
                    with self.assertRaisesRegex(ValueError, "product bytes are not pinned"):
                        review.review_member_release_source(self.repo, baseline, candidate)
            result = review.review_member_release_source(self.repo, baseline, candidate)
            self.assertEqual(result["schema"], schema)
            self.assertEqual(result["accepted_owner_source"], baseline)
            self.assertEqual(result["member_audience"], "tiered")
            self.assertTrue(result["owner_only_gate_preserved"])
            self.assertEqual(result["member_database_id"], review.MEMBER_BINDING["database_id"])
            with self.assertRaises(ValueError):
                review.review_member_release_source(self.repo, self.baseline, candidate)
            for name, data, error in (
                (product, b"unreviewed member view alteration", "reviewed bytes"),
                ("tests/new_a_member_worker.test.cjs", b"unreviewed test alteration", "reviewed bytes"),
                (runtime, b"unreviewed runtime alteration", "exact reviewed source scope"),
                (purchase, b"unreviewed purchase alteration", "exact reviewed source scope"),
                (self.prepare_path, b"prior " + self.prepare_path.encode(), "exact reviewed source scope"),
                (review.ENTRY, b"unreviewed owner authorization", "existing Discord or owner authorization"),
                (review.CONFIG, config.replace(b'"tiered"', b'"role_only"'), "approved Worker configuration"),
            ):
                with self.subTest(altered_path=name):
                    self.git("reset", "--hard", candidate)
                    self.write(name, data)
                    with self.assertRaisesRegex(ValueError, error):
                        review.review_member_release_source(self.repo, baseline,
                                                           self.commit("Synthetic rejected modification"))
            self.git("reset", "--hard", candidate)
            self.write("unreviewed-new-file.txt", b"unapproved addition")
            with self.assertRaisesRegex(ValueError, "mode or inventory"):
                review.review_member_release_source(self.repo, baseline, self.commit("Synthetic rejected new file"))
            self.git("reset", "--hard", candidate)
            self.git("rm", "-q", product)
            with self.assertRaisesRegex(ValueError, "mode or inventory"):
                review.review_member_release_source(self.repo, baseline, self.commit("Synthetic rejected deletion"))
            self.git("reset", "--hard", candidate)
            self.git("update-index", "--chmod=+x", product)
            self.git("commit", "-qm", "Synthetic rejected mode change")
            with self.assertRaisesRegex(ValueError, "mode or inventory"):
                review.review_member_release_source(self.repo, baseline, self.git("rev-parse", "HEAD"))

    def test_daily_ui_requires_exact_predecessor_scope_bytes_and_authorization(self):
        product = "weak-early-beta-gate/scripts/new-a-ui-source/assets/synthetic-daily-ui.js"
        extra = 'weak-early-beta-gate/scripts/require-cloud-regression.mjs'
        product_paths = frozenset({extra, product, "scripts/windows/test-weak-early-beta-daily-runner.mjs"})
        self.assertEqual(review.DAILY_UI_REVIEW_SCHEMA,
                         "NEW_A_MEMBER_DAILY_UI_SUCCESSOR_SOURCE_REVIEW_V1")
        self.assertEqual(review._DAILY_UI_BASELINE,
                         "4dbbe0f29eb33753b53513d66f9fac4f8cd2aa06")
        self.assertEqual(review._DAILY_UI_PRODUCT_PATHS, frozenset({
            '.github/workflows/weak-early-beta-reliability.yml',
            '.github/workflows/weak-early-beta-report-deploy.yml',
            'tests/cloud_release_config.test.cjs',
            'tests/new_a_member_consistency.test.cjs',
            'tests/new_a_role_presentation_candidate.test.cjs',
            'tests/new_a_role_settings_candidate.test.cjs',
            'weak-early-beta-gate/scripts/new-a-ui-source/assets/member-loader.js',
            'weak-early-beta-gate/scripts/new-a-ui-source/assets/member-presentation.js',
            'weak-early-beta-gate/scripts/new-a-ui-source/assets/member-settings.js',
            'weak-early-beta-gate/scripts/new-a-ui-source/assets/reference-analytics.js',
            'weak-early-beta-gate/scripts/new-a-ui-source/frame.html',
            'weak-early-beta-gate/scripts/require-cloud-regression.mjs',
            'weak-early-beta-gate/src/new-a-member-services.ts',
        }))
        self.assertEqual(review._DAILY_UI_ADDITIONS, frozenset({'weak-early-beta-gate/scripts/require-cloud-regression.mjs'}))
        self.assertEqual(review._DAILY_UI_PRODUCT_SHA256, '05e7c26852879bed6dd66dc18d9cb018b12f8227250e01590694081bfec75879')
        with (patch.object(review, "_DAILY_UI_PRODUCT_PATHS", None),
              patch.object(review, "_DAILY_UI_PRODUCT_SHA256", None),
              patch.object(review, "_successor_paths", side_effect=AssertionError("unpinned scope reached Git"))):
            with self.assertRaisesRegex(ValueError, "product bytes are not pinned"):
                review._member_successor(self.repo, review._DAILY_UI_BASELINE, "f" * 40)
        self.assertEqual(review._SUCCESSOR_REVIEW_PATHS, frozenset({
            "weak_early_beta/new_a/member_release_source_review.py",
            "weak_early_beta/new_a/member_ordinary_acceptance.py",
            "tests/test_new_a_member_release_source_review.py",
            "tests/test_new_a_member_ordinary_acceptance.py",
        }))
        config = json.dumps(self.config, indent=2).encode().replace(
            b'    "CLOUD_MEMBER_VIEW_ENABLED": "true",\n',
            review._ROLE_ONLY_CONFIG_LINE + review._TIERED_AUDIENCE_LINE)
        self.write(review.CONFIG, config)
        runtime = "scripts/windows/weak-early-beta-daily-runner.mjs"
        self.write(runtime, b"unchanged runtime")
        for name in sorted((product_paths - {extra}) | review._SUCCESSOR_REVIEW_PATHS):
            self.write(name, b"prior " + name.encode())
        baseline = self.commit("Synthetic daily-ui accepted predecessor")
        for name in sorted(product_paths):
            self.write(name, b"reviewed synthetic daily-ui product " + name.encode())
        product_only = self.commit("Synthetic daily-ui product without review metadata")
        product_sha = review._product_digest(self.repo, product_only, product_paths)
        with (patch.object(review, "_DAILY_UI_BASELINE", baseline),
              patch.object(review, "_DAILY_UI_PRODUCT_PATHS", product_paths),
              patch.object(review, "_DAILY_UI_PRODUCT_SHA256", product_sha)):
            with self.assertRaisesRegex(ValueError, "exact reviewed source scope"):
                review.review_member_release_source(self.repo, baseline, product_only)
            for name in sorted(review._SUCCESSOR_REVIEW_PATHS):
                self.write(name, b"reviewed " + name.encode())
            candidate = self.commit("Synthetic exact frontend/test and four existing metadata files")
            for attribute, unpinned in (("_DAILY_UI_PRODUCT_SHA256", None),
                                        ("_DAILY_UI_PRODUCT_PATHS", frozenset())):
                with self.subTest(unpinned=attribute), patch.object(review, attribute, unpinned):
                    with self.assertRaisesRegex(ValueError, "product bytes are not pinned"):
                        review.review_member_release_source(self.repo, baseline, candidate)
            result = review.review_member_release_source(self.repo, baseline, candidate)
            self.assertEqual(result["schema"], review.DAILY_UI_REVIEW_SCHEMA)
            self.assertEqual(result["accepted_owner_source"], baseline)
            self.assertEqual(result["member_audience"], "tiered")
            self.assertTrue(result["owner_only_gate_preserved"])
            self.assertEqual(result["member_database_id"], review.MEMBER_BINDING["database_id"])
            with self.assertRaises(ValueError):
                review.review_member_release_source(self.repo, self.baseline, candidate)
            for name, data, error in (
                (product, b"unreviewed frontend alteration", "reviewed bytes"),
                ("scripts/windows/test-weak-early-beta-daily-runner.mjs", b"unreviewed test alteration", "reviewed bytes"),
                (runtime, b"unreviewed runtime alteration", "exact reviewed source scope"),
                (self.prepare_path, b"prior " + self.prepare_path.encode(), "exact reviewed source scope"),
                (review.ENTRY, b"unreviewed owner authorization", "existing Discord or owner authorization"),
                (review.CONFIG, config.replace(b'"tiered"', b'"role_only"'), "approved Worker configuration"),
            ):
                with self.subTest(altered_path=name):
                    self.git("reset", "--hard", candidate)
                    self.write(name, data)
                    with self.assertRaisesRegex(ValueError, error):
                        review.review_member_release_source(self.repo, baseline,
                                                           self.commit("Synthetic rejected modification"))
            self.git("reset", "--hard", candidate)
            self.write("unreviewed-new-file.txt", b"unapproved addition")
            with self.assertRaisesRegex(ValueError, "mode or inventory"):
                review.review_member_release_source(self.repo, baseline, self.commit("Synthetic rejected new file"))
            self.git("reset", "--hard", candidate)
            self.git("rm", "-q", product)
            with self.assertRaisesRegex(ValueError, "mode or inventory"):
                review.review_member_release_source(self.repo, baseline, self.commit("Synthetic rejected deletion"))
            self.git("reset", "--hard", candidate)
            self.git("update-index", "--chmod=+x", product)
            self.git("commit", "-qm", "Synthetic rejected mode change")
            with self.assertRaisesRegex(ValueError, "mode or inventory"):
                review.review_member_release_source(self.repo, baseline, self.git("rev-parse", "HEAD"))

    def test_child_log_requires_exact_predecessor_scope_bytes_and_authorization(self):
        product = "scripts/windows/weak-early-beta-daily-runner.mjs"
        product_paths = frozenset({
            product,
            "scripts/windows/test-weak-early-beta-daily-runner.mjs",
            "scripts/windows/test-new-a-runner.mjs",
            "weak_early_beta/new_a/member_publication.py",
            "tests/test_new_a_member_publisher.py",
        })
        self.assertEqual(review.CHILD_LOG_REVIEW_SCHEMA,
                         "NEW_A_MEMBER_CHILD_LOG_SUCCESSOR_SOURCE_REVIEW_V1")
        self.assertEqual(review._CHILD_LOG_BASELINE, '40b6500f4f81410421225a693b1c43fe5c82852a')
        self.assertEqual(review._CHILD_LOG_PRODUCT_PATHS, product_paths)
        self.assertEqual(review._CHILD_LOG_PRODUCT_SHA256, '165293ed778281dd4cdc26d804af9c0ffffe79d5ffe3ae8e585e510f540a05d6')
        with (patch.object(review, "_CHILD_LOG_PRODUCT_PATHS", None),
              patch.object(review, "_CHILD_LOG_PRODUCT_SHA256", None),
              patch.object(review, "_successor_paths", side_effect=AssertionError("unpinned scope reached Git"))):
            with self.assertRaisesRegex(ValueError, "product bytes are not pinned"):
                review._member_successor(self.repo, review._CHILD_LOG_BASELINE, "f" * 40)
        self.assertEqual(review._SUCCESSOR_REVIEW_PATHS, frozenset({
            "weak_early_beta/new_a/member_release_source_review.py",
            "weak_early_beta/new_a/member_ordinary_acceptance.py",
            "tests/test_new_a_member_release_source_review.py",
            "tests/test_new_a_member_ordinary_acceptance.py",
        }))
        config = json.dumps(self.config, indent=2).encode().replace(
            b'    "CLOUD_MEMBER_VIEW_ENABLED": "true",\n',
            review._ROLE_ONLY_CONFIG_LINE + review._TIERED_AUDIENCE_LINE)
        self.write(review.CONFIG, config)
        other = "scripts/windows/weak-early-beta-task-entry.mjs"
        self.write(other, b"unchanged task entry")
        for name in sorted(product_paths | review._SUCCESSOR_REVIEW_PATHS):
            self.write(name, b"prior " + name.encode())
        baseline = self.commit("Synthetic child_log accepted predecessor")
        for name in sorted(product_paths):
            self.write(name, b"reviewed synthetic child_log product " + name.encode())
        product_only = self.commit("Synthetic child_log product without review metadata")
        product_sha = review._product_digest(self.repo, product_only, product_paths)
        with (patch.object(review, "_CHILD_LOG_BASELINE", baseline),
              patch.object(review, "_CHILD_LOG_PRODUCT_PATHS", product_paths),
              patch.object(review, "_CHILD_LOG_PRODUCT_SHA256", product_sha)):
            with self.assertRaisesRegex(ValueError, "exact reviewed source scope"):
                review.review_member_release_source(self.repo, baseline, product_only)
            for name in sorted(review._SUCCESSOR_REVIEW_PATHS):
                self.write(name, b"reviewed " + name.encode())
            candidate = self.commit("Synthetic exact child log and publication fixes with four review files")
            for attribute, unpinned in (("_CHILD_LOG_PRODUCT_SHA256", None),
                                        ("_CHILD_LOG_PRODUCT_PATHS", frozenset())):
                with self.subTest(unpinned=attribute), patch.object(review, attribute, unpinned):
                    with self.assertRaisesRegex(ValueError, "product bytes are not pinned"):
                        review.review_member_release_source(self.repo, baseline, candidate)
            result = review.review_member_release_source(self.repo, baseline, candidate)
            self.assertEqual(result["schema"], review.CHILD_LOG_REVIEW_SCHEMA)
            self.assertEqual(result["accepted_owner_source"], baseline)
            self.assertEqual(result["member_audience"], "tiered")
            self.assertTrue(result["owner_only_gate_preserved"])
            self.assertEqual(result["member_database_id"], review.MEMBER_BINDING["database_id"])
            with self.assertRaises(ValueError):
                review.review_member_release_source(self.repo, self.baseline, candidate)
            for name, data, error in (
                (product, b"unreviewed runner alteration", "reviewed bytes"),
                ("scripts/windows/test-weak-early-beta-daily-runner.mjs", b"unreviewed test alteration", "reviewed bytes"),
                ("scripts/windows/test-new-a-runner.mjs", b"unreviewed timeout change", "reviewed bytes"),
                ("weak_early_beta/new_a/member_publication.py", b"unreviewed approval change", "reviewed bytes"),
                ("tests/test_new_a_member_publisher.py", b"unreviewed publication test", "reviewed bytes"),
                (other, b"unreviewed task entry alteration", "exact reviewed source scope"),
                (self.prepare_path, b"prior " + self.prepare_path.encode(), "exact reviewed source scope"),
                (review.ENTRY, b"unreviewed owner authorization", "existing Discord or owner authorization"),
                (review.CONFIG, config.replace(b'"tiered"', b'"role_only"'), "approved Worker configuration"),
            ):
                with self.subTest(altered_path=name):
                    self.git("reset", "--hard", candidate)
                    self.write(name, data)
                    with self.assertRaisesRegex(ValueError, error):
                        review.review_member_release_source(self.repo, baseline,
                                                           self.commit("Synthetic rejected modification"))
            self.git("reset", "--hard", candidate)
            self.write("unreviewed-new-file.txt", b"unapproved addition")
            with self.assertRaisesRegex(ValueError, "mode or inventory"):
                review.review_member_release_source(self.repo, baseline, self.commit("Synthetic rejected new file"))
            self.git("reset", "--hard", candidate)
            self.git("rm", "-q", product)
            with self.assertRaisesRegex(ValueError, "mode or inventory"):
                review.review_member_release_source(self.repo, baseline, self.commit("Synthetic rejected deletion"))
            self.git("reset", "--hard", candidate)
            self.git("update-index", "--chmod=+x", product)
            self.git("commit", "-qm", "Synthetic rejected mode change")
            with self.assertRaisesRegex(ValueError, "mode or inventory"):
                review.review_member_release_source(self.repo, baseline, self.git("rev-parse", "HEAD"))

    def test_premium_format_requires_exact_predecessor_scope_bytes_and_authorization(self):
        addition = "scripts/windows/new-a-premium-format.mjs"
        product_paths = frozenset({
            addition,
            "scripts/windows/AGENTS.md",
            "scripts/windows/new-a-fundamental-stage.mjs",
            "scripts/windows/test-new-a-fundamental-stage.mjs",
        })
        self.assertEqual(review.PREMIUM_FORMAT_REVIEW_SCHEMA, "NEW_A_MEMBER_PREMIUM_FORMAT_SUCCESSOR_SOURCE_REVIEW_V1")
        self.assertEqual(review._PREMIUM_FORMAT_BASELINE, "5a63a626d4484f6831a198fde0bbb92426fd4c6d")
        self.assertEqual(review._PREMIUM_FORMAT_ADDITIONS, frozenset({addition}))
        self.assertEqual(review._PREMIUM_FORMAT_PRODUCT_PATHS, product_paths)
        self.assertEqual(review._PREMIUM_FORMAT_PRODUCT_SHA256, "2632723e41473602d3487249b9628bee2b882d906002eb9ee3f769327ab20637")
        config = copy.deepcopy(self.config)
        config["vars"]["CLOUD_MEMBER_AUDIENCE"] = "tiered"
        self.write(review.CONFIG, json.dumps(config).encode())
        other = "scripts/windows/weak-early-beta-daily-runner.mjs"
        self.write(other, b"unchanged runner")
        for name in sorted((product_paths - {addition}) | review._SUCCESSOR_REVIEW_PATHS):
            self.write(name, b"prior " + name.encode())
        baseline = self.commit("Accepted child log predecessor")
        for name in sorted(product_paths):
            self.write(name, b"reviewed product " + name.encode())
        product_only = self.commit("Premium format without review metadata")
        for name in sorted(review._SUCCESSOR_REVIEW_PATHS):
            self.write(name, b"reviewed " + name.encode())
        candidate = self.commit("Exact Premium format and four review files")
        product_sha = review._product_digest(self.repo, product_only, product_paths)
        with (patch.object(review, "_PREMIUM_FORMAT_BASELINE", baseline),
              patch.object(review, "_PREMIUM_FORMAT_PRODUCT_SHA256", product_sha)):
            for attribute, unpinned in (("_PREMIUM_FORMAT_PRODUCT_SHA256", None),
                                        ("_PREMIUM_FORMAT_PRODUCT_SHA256", "not-a-hash"),
                                        ("_PREMIUM_FORMAT_PRODUCT_PATHS", frozenset())):
                with (self.subTest(unpinned=attribute), patch.object(review, attribute, unpinned),
                      patch.object(review, "_successor_paths", side_effect=AssertionError("unpinned scope reached Git"))):
                    with self.assertRaisesRegex(ValueError, "product bytes are not pinned"):
                        review._member_successor(self.repo, baseline, candidate)
            with self.assertRaisesRegex(ValueError, "exact reviewed source scope"):
                review.review_member_release_source(self.repo, baseline, product_only)
            result = review.review_member_release_source(self.repo, baseline, candidate)
            self.assertEqual(result["schema"], review.PREMIUM_FORMAT_REVIEW_SCHEMA)
            self.assertEqual(result["accepted_owner_source"], baseline)
            self.assertEqual(result["candidate_source"], candidate)
            self.assertEqual(result["member_audience"], "tiered")
            self.assertTrue(result["owner_only_gate_preserved"])
            self.assertEqual(result["member_database_id"], review.MEMBER_BINDING["database_id"])
            with self.assertRaises(ValueError):
                review.review_member_release_source(self.repo, self.baseline, candidate)
            for name in sorted(product_paths):
                with self.subTest(altered_product=name):
                    self.git("reset", "--hard", candidate)
                    self.write(name, b"unreviewed change")
                    with self.assertRaisesRegex(ValueError, "reviewed bytes"):
                        review._member_successor(self.repo, baseline, self.commit("Altered product"))
            for name, data, error in (
                (other, b"unreviewed runner", "exact reviewed source scope"),
                (self.prepare_path, b"prior " + self.prepare_path.encode(), "exact reviewed source scope"),
                ("unreviewed-new-file.txt", b"unapproved addition", "mode or inventory"),
                (review.ENTRY, b"unreviewed owner authorization", "existing Discord or owner authorization"),
                (review.CONFIG, json.dumps(self.config).encode(), "approved Worker configuration"),
            ):
                with self.subTest(altered_path=name):
                    self.git("reset", "--hard", candidate)
                    self.write(name, data)
                    with self.assertRaisesRegex(ValueError, error):
                        review.review_member_release_source(self.repo, baseline, self.commit("Rejected modification"))
            self.git("reset", "--hard", candidate)
            self.git("rm", "-q", addition)
            with self.assertRaisesRegex(ValueError, "exact reviewed source scope"):
                review._member_successor(self.repo, baseline, self.commit("Missing format module"))
            self.git("reset", "--hard", candidate)
            self.git("update-index", "--chmod=+x", addition)
            self.git("commit", "-qm", "Rejected executable format module")
            with self.assertRaisesRegex(ValueError, "mode or inventory"):
                review._member_successor(self.repo, baseline, self.git("rev-parse", "HEAD"))

    def test_disclosure_repair_requires_exact_predecessor_scope_bytes_and_authorization(self):
        additions = frozenset({
            "scripts/windows/new-a-filing-evidence.mjs",
            "scripts/windows/new-a-repair-progress.mjs",
            "scripts/windows/test-new-a-filing-evidence.mjs",
            "scripts/windows/test-new-a-repair-progress.mjs",
        })
        product_paths = additions | frozenset({
            ".github/workflows/weak-early-beta-reliability.yml",
            "scripts/windows/AGENTS.md",
            "scripts/windows/cloud-premium-references/AGENTS.md",
            "scripts/windows/cloud-premium-references/COPY_MANIFEST.json",
            "scripts/windows/cloud-premium-references/PREMIUM_CLOUD_WORKER.mjs",
            "scripts/windows/cloud-premium-references/SOURCE_COMPANION_REVIEW.md",
            "scripts/windows/cloud-premium-references/issuer-date-evidence.mjs",
            "scripts/windows/cloud-premium-references/verified-untimed-disclosures.json",
            "scripts/windows/new-a-fundamental-stage.mjs",
            "scripts/windows/new-a-unpublished-fundamental-recovery.mjs",
            "scripts/windows/test-issuer-date-evidence.mjs",
            "scripts/windows/test-new-a-fundamental-stage.mjs",
            "scripts/windows/test-new-a-unpublished-fundamental-recovery.mjs",
            "tests/test_new_a_cloud_worker_release_readback.py",
            "tests/test_new_a_unpublished_delivery.py",
            "weak_early_beta/new_a/cloud_worker_release_readback.py",
            "weak_early_beta/new_a/fundamental_unpublished_delivery.py",
        })
        self.assertEqual(review.DISCLOSURE_REPAIR_REVIEW_SCHEMA, "NEW_A_MEMBER_DISCLOSURE_REPAIR_SUCCESSOR_SOURCE_REVIEW_V1")
        self.assertEqual(review._DISCLOSURE_REPAIR_BASELINE, "284ae5b066cd88d9cf77af052d40ff14e600738a")
        self.assertEqual(review._DISCLOSURE_REPAIR_ADDITIONS, additions)
        self.assertEqual(review._DISCLOSURE_REPAIR_PRODUCT_PATHS, product_paths)
        self.assertEqual(review._DISCLOSURE_REPAIR_PRODUCT_SHA256, "1de21e228f94514f1ed3875ac980bc71c60cb57b8da8cb080e7ec0027ef24c0a")
        self._check_disclosure_source("_DISCLOSURE_REPAIR", review.DISCLOSURE_REPAIR_REVIEW_SCHEMA,
                                      product_paths, "scripts/windows/test-issuer-date-evidence.mjs", additions)

    def test_fujicco_evidence_requires_exact_predecessor_scope_bytes_and_authorization(self):
        product_paths = frozenset({
            "scripts/windows/cloud-premium-references/AGENTS.md",
            "scripts/windows/cloud-premium-references/COPY_MANIFEST.json",
            "scripts/windows/cloud-premium-references/SOURCE_COMPANION_REVIEW.md",
            "scripts/windows/cloud-premium-references/issuer-date-evidence.mjs",
            "scripts/windows/new-a-fundamental-backlog-recovery.mjs",
            "scripts/windows/new-a-fundamental-stage.mjs",
            "scripts/windows/test-new-a-fundamental-backlog-recovery.mjs",
            "scripts/windows/test-new-a-fundamental-stage.mjs",
            "tests/test_new_a_fundamental_backlog.py",
            "tests/test_new_a_fundamental_publication_origin.py",
            "weak_early_beta/new_a/fundamental_backlog.py",
        })
        self.assertEqual(review.FUJICCO_EVIDENCE_REVIEW_SCHEMA, "NEW_A_MEMBER_FUJICCO_EVIDENCE_SUCCESSOR_SOURCE_REVIEW_V1")
        self.assertEqual(review._FUJICCO_EVIDENCE_BASELINE, "0f60fb2dd89372b020e7526af48ff8cdb20f6b33")
        self.assertEqual(review._FUJICCO_EVIDENCE_PRODUCT_PATHS, product_paths)
        self.assertEqual(review._FUJICCO_EVIDENCE_PRODUCT_SHA256, "2ec0c6f78487258ad6250d228ce78011700326762aa5a45587c4e5765738525c")
        self._check_disclosure_source("_FUJICCO_EVIDENCE", review.FUJICCO_EVIDENCE_REVIEW_SCHEMA,
                                      product_paths, "scripts/windows/test-new-a-fundamental-stage.mjs")

    def test_next_session_exits_requires_exact_predecessor_scope_bytes_and_authorization(self):
        additions = frozenset({
            "tests/new_a_next_session_exits.test.cjs",
            "tests/test_new_a_next_session_exits.py",
        })
        producer = "weak-early-beta-gate/scripts/prepare-new-a-entry-plan.cjs"
        product_paths = additions | {producer, "weak_early_beta/new_a/notifications.py"}
        self.assertEqual(review.NEXT_SESSION_EXITS_REVIEW_SCHEMA, "NEW_A_MEMBER_NEXT_SESSION_EXITS_SUCCESSOR_SOURCE_REVIEW_V1")
        self.assertEqual(review._NEXT_SESSION_EXITS_BASELINE, "b40ecb192fe7b77daded6bb43956dc2e75ab2129")
        self.assertEqual(review._NEXT_SESSION_EXITS_ADDITIONS, additions)
        self.assertEqual(review._NEXT_SESSION_EXITS_PRODUCT_PATHS, product_paths)
        self.assertEqual(review._NEXT_SESSION_EXITS_PRODUCT_SHA256, "ec6a0e6ce2827bb2d0afd94aeae0e8c62055ac673677a2c73f1ed246c5eca371")
        self._check_disclosure_source("_NEXT_SESSION_EXITS", review.NEXT_SESSION_EXITS_REVIEW_SCHEMA,
                                      product_paths, producer, additions)

    def test_kakaku_official_html_requires_exact_reviewed_scope_and_bytes(self):
        product_paths = frozenset({
            'scripts/windows/cloud-premium-references/COPY_MANIFEST.json',
            'scripts/windows/cloud-premium-references/verified-untimed-disclosures.json',
            'scripts/windows/new-a-fundamental-backlog-recovery.mjs',
            'scripts/windows/new-a-fundamental-stage.mjs',
            'scripts/windows/new-a-unpublished-fundamental-recovery.mjs',
            'scripts/windows/test-new-a-fundamental-stage.mjs',
        })
        self.assertEqual(review.KAKAKU_OFFICIAL_HTML_REVIEW_SCHEMA, "NEW_A_MEMBER_KAKAKU_OFFICIAL_HTML_SUCCESSOR_SOURCE_REVIEW_V1")
        self.assertEqual(review._KAKAKU_OFFICIAL_HTML_BASELINE, "9a497eae8330c553d9540974f2dfc82c03b2969c")
        self.assertEqual(review._KAKAKU_OFFICIAL_HTML_PRODUCT_PATHS, product_paths)
        self.assertEqual(review._KAKAKU_OFFICIAL_HTML_PRODUCT_SHA256, "3c1e44495161d66a09ee5e289d28ed157a9c688f1631082f6ee90805e1f68bc5")
        self._check_disclosure_source("_KAKAKU_OFFICIAL_HTML", review.KAKAKU_OFFICIAL_HTML_REVIEW_SCHEMA,
                                      product_paths, "scripts/windows/test-new-a-fundamental-stage.mjs")

    def test_late_notifications_requires_exact_reviewed_scope_bytes_and_authorization(self):
        additions = frozenset({
            "weak_early_beta/new_a/late_notifications.py",
            "scripts/windows/new-a-late-notification-recovery.mjs",
            "scripts/windows/test-new-a-late-notification-recovery.mjs",
            "tests/test_new_a_late_notifications.py",
            "tests/test_new_a_late_delivery.py",
        })
        product_paths = additions | frozenset({
            ".github/workflows/weak-early-beta-reliability.yml",
            "tests/test_new_a_unpublished_delivery.py",
            "weak_early_beta/new_a/cli.py",
            "weak_early_beta/new_a/notifications.py",
            "weak_early_beta/new_a/fundamental_unpublished_delivery.py",
            "weak_early_beta/new_a/AGENTS.md",
            "scripts/windows/new-a-task-route.cjs",
            "scripts/windows/task-entry-arbitration.mjs",
            "scripts/windows/weak-early-beta-task-entry.mjs",
            "scripts/windows/weak-early-beta-daily-runner.mjs",
            "scripts/windows/AGENTS.md",
        })
        self.assertEqual(review.LATE_NOTIFICATIONS_REVIEW_SCHEMA, "NEW_A_MEMBER_LATE_NOTIFICATIONS_SUCCESSOR_SOURCE_REVIEW_V1")
        self.assertEqual(review._LATE_NOTIFICATIONS_BASELINE, "290b5669a5b475ff1380c6870f051bbd12f3c7ec")
        self.assertEqual(review._LATE_NOTIFICATIONS_ADDITIONS, additions)
        self.assertEqual(review._LATE_NOTIFICATIONS_PRODUCT_PATHS, product_paths)
        self.assertRegex(review._LATE_NOTIFICATIONS_PRODUCT_SHA256, r"^[a-f0-9]{64}$")
        self._check_disclosure_source("_LATE_NOTIFICATIONS", review.LATE_NOTIFICATIONS_REVIEW_SCHEMA,
                                      product_paths, "weak_early_beta/new_a/notifications.py", additions,
                                      other="scripts/windows/weak-early-beta-exit-reminder-runner.mjs")

    def test_card_details_requires_exact_reviewed_scope_bytes_and_authorization(self):
        paths = frozenset({
            "weak-early-beta-gate/scripts/new-a-ui-source/assets/member-loader.js",
            "weak-early-beta-gate/scripts/new-a-ui-source/frame.html",
            "tests/new_a_role_presentation_candidate.test.cjs",
        })
        self.assertEqual(review.CARD_DETAILS_REVIEW_SCHEMA, "NEW_A_MEMBER_CARD_DETAILS_SUCCESSOR_SOURCE_REVIEW_V1")
        self.assertEqual(review._CARD_DETAILS_BASELINE, "5ed7a044b19069f011d328797a971a65a3b3b30a")
        self.assertEqual(review._CARD_DETAILS_PRODUCT_PATHS, paths)
        self.assertRegex(review._CARD_DETAILS_PRODUCT_SHA256, r"^[a-f0-9]{64}$")
        self._check_disclosure_source("_CARD_DETAILS", review.CARD_DETAILS_REVIEW_SCHEMA,
                                      paths, "tests/new_a_role_presentation_candidate.test.cjs")

    def test_shared_order_cap_requires_exact_reviewed_scope_bytes_and_authorization(self):
        paths = frozenset({
            "tests/cloud_bundle_sync.test.cjs",
            "tests/new_a_dashboard_details.test.cjs",
            "tests/new_a_entry_plan.test.cjs",
            "tests/new_a_member_consistency.test.cjs",
            "tests/new_a_member_worker.test.cjs",
            "tests/new_a_role_presentation_candidate.test.cjs",
            "tests/test_new_a_connection.py",
            "tests/test_new_a_member_publisher.py",
            "weak-early-beta-gate/scripts/new-a-ui-source/assets/member-loader.js",
            "weak-early-beta-gate/scripts/new-a-ui-source/assets/member-presentation.js",
            "weak-early-beta-gate/scripts/new-a-ui-source/assets/owner-loader.js",
            "weak-early-beta-gate/scripts/new-a-ui-source/guide-body.html",
            "weak-early-beta-gate/scripts/prepare-new-a-reference-view.cjs",
            "weak-early-beta-gate/src/new-a-member-reference.ts",
            "weak-early-beta-gate/src/new-a-member-services.ts",
            "weak-early-beta-gate/src/new-a-preferences.ts",
            "weak_early_beta/new_a/member_reference_publication.py",
        })
        self.assertEqual(review.SHARED_ORDER_CAP_REVIEW_SCHEMA, "NEW_A_MEMBER_SHARED_ORDER_CAP_SUCCESSOR_SOURCE_REVIEW_V1")
        self.assertEqual(review._SHARED_ORDER_CAP_BASELINE, "89365c4bf293389a9b489ad579da984b599b44ac")
        self.assertEqual(review._SHARED_ORDER_CAP_PRODUCT_PATHS, paths)
        self.assertRegex(review._SHARED_ORDER_CAP_PRODUCT_SHA256, r"^[a-f0-9]{64}$")
        self._check_disclosure_source("_SHARED_ORDER_CAP", review.SHARED_ORDER_CAP_REVIEW_SCHEMA,
                                      paths, "weak-early-beta-gate/src/new-a-preferences.ts")

    def test_defensive_limits_requires_exact_reviewed_scope_bytes_and_authorization(self):
        paths = frozenset({
            "tests/cloud_bundle_sync.test.cjs",
            "tests/new_a_analytics_presets.test.cjs",
            "tests/new_a_member_consistency.test.cjs",
            "tests/new_a_member_worker.test.cjs",
            "tests/new_a_role_presentation_candidate.test.cjs",
            "tests/test_new_a_member_publisher.py",
            "tests/test_new_a_settlement_recovery.py",
            "weak-early-beta-gate/scripts/new-a-ui-source/assets/finite-controller.js",
            "weak-early-beta-gate/scripts/new-a-ui-source/assets/member-loader.js",
            "weak-early-beta-gate/scripts/new-a-ui-source/assets/member-presentation.js",
            "weak-early-beta-gate/scripts/new-a-ui-source/assets/owner-loader.js",
            "weak-early-beta-gate/scripts/new-a-ui-source/engine/dataset-runtime.cjs",
            "weak-early-beta-gate/scripts/new-a-ui-source/engine/finite-engine.cjs",
            "weak-early-beta-gate/scripts/new-a-ui-source/guide-body.html",
            "weak-early-beta-gate/scripts/prepare-new-a-member-projection.cjs",
            "weak-early-beta-gate/scripts/prepare-new-a-reference-view.cjs",
            "weak-early-beta-gate/src/new-a-member-reference.ts",
            "weak-early-beta-gate/src/new-a-member-services.ts",
            "weak_early_beta/new_a/member_reference_publication.py",
            "weak_early_beta/new_a/settlement_recovery.py",
        })
        self.assertEqual(review.DEFENSIVE_LIMITS_REVIEW_SCHEMA, "NEW_A_MEMBER_DEFENSIVE_LIMITS_SUCCESSOR_SOURCE_REVIEW_V1")
        self.assertEqual(review._DEFENSIVE_LIMITS_BASELINE, "baca34b17e9c023052aab16f79372a84bc8d6271")
        self.assertEqual(review._DEFENSIVE_LIMITS_PRODUCT_PATHS, paths)
        self.assertRegex(review._DEFENSIVE_LIMITS_PRODUCT_SHA256, r"^[a-f0-9]{64}$")
        self._check_disclosure_source("_DEFENSIVE_LIMITS", review.DEFENSIVE_LIMITS_REVIEW_SCHEMA,
                                      paths, "weak-early-beta-gate/scripts/new-a-ui-source/engine/finite-engine.cjs")

    def test_member_links_requires_exact_reviewed_scope_bytes_and_authorization(self):
        paths = frozenset({
            "tests/new_a_member_consistency.test.cjs",
            "tests/new_a_member_worker.test.cjs",
            "tests/new_a_role_presentation_candidate.test.cjs",
            "weak-early-beta-gate/scripts/build-new-a-member-frame.mjs",
            "weak-early-beta-gate/scripts/new-a-ui-source/assets/member-loader.js",
            "weak-early-beta-gate/scripts/new-a-ui-source/assets/member-presentation.js",
            "weak-early-beta-gate/src/new-a-role-facade.ts",
            "weak-early-beta-gate/src/new-a-role-integration.ts",
        })
        self.assertEqual(review.MEMBER_LINKS_REVIEW_SCHEMA, "NEW_A_MEMBER_CAMPAIGN_LINKS_SUCCESSOR_SOURCE_REVIEW_V1")
        self.assertEqual(review._MEMBER_LINKS_BASELINE, "65389f05a6cad9a1a4f4516d39fc20014d2fb452")
        self.assertEqual(review._MEMBER_LINKS_PRODUCT_PATHS, paths)
        self.assertRegex(review._MEMBER_LINKS_PRODUCT_SHA256, r"^[a-f0-9]{64}$")
        self._check_disclosure_source("_MEMBER_LINKS", review.MEMBER_LINKS_REVIEW_SCHEMA,
                                      paths, "weak-early-beta-gate/src/new-a-role-facade.ts")

    def test_price_labels_requires_exact_reviewed_scope_bytes_and_authorization(self):
        paths = frozenset({
            "tests/cloud_bundle_sync.test.cjs",
            "tests/new_a_member_consistency.test.cjs",
            "weak-early-beta-gate/scripts/new-a-ui-source/assets/reference-analytics.js",
            "weak-early-beta-gate/scripts/new-a-ui-source/frame.html",
            "weak-early-beta-gate/scripts/new-a-ui-source/guide-body.html",
        })
        self.assertEqual(review.PRICE_LABELS_REVIEW_SCHEMA, "NEW_A_MEMBER_PRICE_LABELS_SUCCESSOR_SOURCE_REVIEW_V1")
        self.assertEqual(review._PRICE_LABELS_BASELINE, "c5fb0b97fcd62f3800bdf81e5ece9e697cbf1c0c")
        self.assertEqual(review._PRICE_LABELS_PRODUCT_PATHS, paths)
        self.assertRegex(review._PRICE_LABELS_PRODUCT_SHA256, r"^[a-f0-9]{64}$")
        self._check_disclosure_source("_PRICE_LABELS", review.PRICE_LABELS_REVIEW_SCHEMA,
                                      paths, "weak-early-beta-gate/scripts/new-a-ui-source/assets/reference-analytics.js")

    def test_scroll_position_requires_exact_reviewed_scope_bytes_and_authorization(self):
        paths = frozenset({
            "tests/new_a_member_consistency.test.cjs",
            "weak-early-beta-gate/scripts/new-a-ui-source/assets/member-loader.js",
        })
        self.assertEqual(review.SCROLL_POSITION_REVIEW_SCHEMA, "NEW_A_MEMBER_SCROLL_POSITION_SUCCESSOR_SOURCE_REVIEW_V1")
        self.assertEqual(review._SCROLL_POSITION_BASELINE, "0413663b9eabaacd243a6041d68577b289a07a15")
        self.assertEqual(review._SCROLL_POSITION_PRODUCT_PATHS, paths)
        self.assertRegex(review._SCROLL_POSITION_PRODUCT_SHA256, r"^[a-f0-9]{64}$")
        self._check_disclosure_source("_SCROLL_POSITION", review.SCROLL_POSITION_REVIEW_SCHEMA,
                                      paths, "weak-early-beta-gate/scripts/new-a-ui-source/assets/member-loader.js")

    def test_zero_update_notification_requires_exact_scope_bytes_and_authorization(self):
        paths = frozenset({
            ".github/workflows/weak-early-beta-reliability.yml",
            "tests/test_new_a_connection.py",
            "tests/test_new_a_next_session_exits.py",
            "weak_early_beta/new_a/notifications.py",
            "weak_early_beta/new_a/outbox.py",
            "tests/test_new_a_zero_update_notifications.py",
        })
        self.assertEqual(review.ZERO_UPDATE_NOTIFICATION_REVIEW_SCHEMA,
                         "NEW_A_MEMBER_ZERO_UPDATE_NOTIFICATION_SUCCESSOR_SOURCE_REVIEW_V1")
        self.assertEqual(review._ZERO_UPDATE_NOTIFICATION_BASELINE,
                         "28ee0fd08ac8dafd6b39c3bbd01ac1559d9e7869")
        self.assertEqual(review._ZERO_UPDATE_NOTIFICATION_PRODUCT_PATHS, paths)
        self.assertEqual(review._ZERO_UPDATE_NOTIFICATION_ADDITIONS,
                         frozenset({"tests/test_new_a_zero_update_notifications.py"}))
        self.assertRegex(review._ZERO_UPDATE_NOTIFICATION_PRODUCT_SHA256, r"^[a-f0-9]{64}$")
        self._check_disclosure_source("_ZERO_UPDATE_NOTIFICATION", review.ZERO_UPDATE_NOTIFICATION_REVIEW_SCHEMA,
                                      paths, "weak_early_beta/new_a/notifications.py",
                                      additions=review._ZERO_UPDATE_NOTIFICATION_ADDITIONS)

    def _check_disclosure_source(self, prefix, schema, product_paths, issuer_test, additions=frozenset(),
                                 *, other="scripts/windows/weak-early-beta-daily-runner.mjs", config_delta=None):
        config = copy.deepcopy(self.config)
        config["vars"]["CLOUD_MEMBER_AUDIENCE"] = "tiered"
        if config_delta is not None:
            self.assertEqual(prefix, "_STATE_STORAGE")
            self.assertIn(review.CONFIG, product_paths)
        self.write(review.CONFIG, json.dumps(config).encode())
        self.write(other, b"unchanged runner")
        for name in sorted((product_paths - additions) | review._SUCCESSOR_REVIEW_PATHS):
            self.write(name, config_delta[0] if config_delta and name == review.CONFIG else b"prior " + name.encode())
        baseline = self.commit("Accepted disclosure predecessor")
        for name in sorted(product_paths):
            self.write(name, config_delta[1] if config_delta and name == review.CONFIG else b"reviewed product " + name.encode())
        product_only = self.commit("Disclosure repair without review metadata")
        for name in sorted(review._SUCCESSOR_REVIEW_PATHS):
            self.write(name, b"reviewed " + name.encode())
        candidate = self.commit("Disclosure repair and four review files")
        product_sha = review._product_digest(self.repo, product_only, product_paths)
        with (patch.object(review, prefix + "_BASELINE", baseline),
              patch.object(review, prefix + "_PRODUCT_SHA256", product_sha)):
            for attribute, unpinned in ((prefix + "_PRODUCT_SHA256", None),
                                        (prefix + "_PRODUCT_SHA256", "not-a-hash"),
                                        (prefix + "_PRODUCT_PATHS", frozenset())):
                with (self.subTest(unpinned=attribute), patch.object(review, attribute, unpinned),
                      patch.object(review, "_successor_paths", side_effect=AssertionError("unpinned scope reached Git"))):
                    with self.assertRaisesRegex(ValueError, "product bytes are not pinned"):
                        review._member_successor(self.repo, baseline, candidate)
            with self.assertRaisesRegex(ValueError, "exact reviewed source scope"):
                review.review_member_release_source(self.repo, baseline, product_only)
            result = review.review_member_release_source(self.repo, baseline, candidate)
            self.assertEqual(result["schema"], schema)
            self.assertEqual(result["accepted_owner_source"], baseline)
            self.assertEqual(result["candidate_source"], candidate)
            delta = subprocess.check_output([
                "git", "diff", "--binary", "--full-index", "--no-renames", "--no-ext-diff", "--no-textconv",
                "--no-color", "--src-prefix=a/", "--dst-prefix=b/", "--unified=3", "--diff-algorithm=myers",
                "--no-indent-heuristic", baseline, candidate, "--",
            ], cwd=self.repo)
            self.assertEqual(result["reviewed_diff_sha256"], hashlib.sha256(delta).hexdigest())
            self.assertEqual(result["member_audience"], "tiered")
            self.assertTrue(result["owner_only_gate_preserved"])
            self.assertEqual(result["member_database_id"], review.MEMBER_BINDING["database_id"])
            with self.assertRaises(ValueError):
                review.review_member_release_source(self.repo, self.baseline, candidate)
            for name in sorted(product_paths):
                with self.subTest(altered_product=name):
                    self.git("reset", "--hard", candidate)
                    self.write(name, b"unreviewed change")
                    with self.assertRaisesRegex(ValueError, "reviewed bytes"):
                        review._member_successor(self.repo, baseline, self.commit("Altered product"))
            for name, data, error in (
                (issuer_test, b"prior " + issuer_test.encode(), "exact reviewed source scope"),
                (other, b"unreviewed runner", "exact reviewed source scope"),
                (self.prepare_path, b"prior " + self.prepare_path.encode(), "exact reviewed source scope"),
                ("unreviewed-new-file.txt", b"unapproved addition", "mode or inventory"),
                (review.ENTRY, b"unreviewed owner authorization", "existing Discord or owner authorization"),
                (review.CONFIG, json.dumps(self.config).encode(), "approved Worker configuration"),
            ):
                with self.subTest(altered_path=name):
                    self.git("reset", "--hard", candidate)
                    self.write(name, data)
                    with self.assertRaisesRegex(ValueError, error):
                        review.review_member_release_source(self.repo, baseline, self.commit("Rejected modification"))
            for name in sorted(additions):
                with self.subTest(added_path=name):
                    self.git("reset", "--hard", candidate)
                    self.git("rm", "-q", name)
                    with self.assertRaisesRegex(ValueError, "exact reviewed source scope"):
                        review._member_successor(self.repo, baseline, self.commit("Missing disclosure module"))
                    self.git("reset", "--hard", candidate)
                    self.git("update-index", "--chmod=+x", name)
                    self.git("commit", "-qm", "Rejected executable disclosure module")
                    with self.assertRaisesRegex(ValueError, "mode or inventory"):
                        review._member_successor(self.repo, baseline, self.git("rev-parse", "HEAD"))

    def test_monthly_sizing_requires_exact_scope_bytes_and_authorization(self):
        self.assertEqual(review._MONTHLY_SIZING_BASELINE, "70b9f7d264423dc5c2e6b65e31d039cee775d6a9")
        self.assertEqual(review._MONTHLY_SIZING_ADDITIONS, {"tests/new_a_monthly_sizing.test.cjs"})
        self._check_disclosure_source("_MONTHLY_SIZING", review.MONTHLY_SIZING_REVIEW_SCHEMA,
                                      review._MONTHLY_SIZING_PRODUCT_PATHS,
                                      "weak-early-beta-gate/scripts/new-a-ui-source/engine/finite-engine.cjs",
                                      additions=review._MONTHLY_SIZING_ADDITIONS)

    def test_research_procedure_requires_exact_scope_bytes_and_authorization(self):
        self.assertEqual(review._RESEARCH_PROCEDURE_BASELINE, "cf0e56bbf91a0d5a44d432c0171c05b4fa85ee88")
        self.assertEqual(review._RESEARCH_PROCEDURE_PRODUCT_PATHS, {
            "scripts/windows/cloud-premium-references/COPY_MANIFEST.json",
            "scripts/windows/cloud-premium-references/FUNDAMENTAL_RESEARCH_PROCEDURE.md",
            "scripts/windows/new-a-fundamental-stage.mjs",
        })
        self.assertEqual(review._RESEARCH_PROCEDURE_PRODUCT_SHA256,
                         "c40ba069c6c606505f27b77deca1848fc8b5fd93847bd43a1555efc973097815")
        self._check_disclosure_source("_RESEARCH_PROCEDURE", review.RESEARCH_PROCEDURE_REVIEW_SCHEMA,
                                      review._RESEARCH_PROCEDURE_PRODUCT_PATHS,
                                      "scripts/windows/new-a-fundamental-stage.mjs")

    def test_history_capacity_requires_exact_scope_bytes_and_authorization(self):
        self.assertEqual(review._HISTORY_CAPACITY_BASELINE, "6237f2742e3ed5f61e153803aefd2a9326bf4f77")
        self._check_disclosure_source("_HISTORY_CAPACITY", review.HISTORY_CAPACITY_REVIEW_SCHEMA,
                                      review._HISTORY_CAPACITY_PRODUCT_PATHS,
                                      "weak_early_beta/new_a/publisher.py")

    def test_dividend_badge_requires_exact_scope_bytes_and_authorization(self):
        self.assertEqual(review._DIVIDEND_BADGE_BASELINE, "12912e075ae0162c176b97a1d02731149320f374")
        self._check_disclosure_source("_DIVIDEND_BADGE", review.DIVIDEND_BADGE_REVIEW_SCHEMA,
                                      review._DIVIDEND_BADGE_PRODUCT_PATHS,
                                      "weak-early-beta-gate/scripts/new-a-ui-source/guide-body.html")

    def test_dividend_label_requires_exact_scope_bytes_and_authorization(self):
        self.assertEqual(review._DIVIDEND_LABEL_BASELINE, "e143fba0d29efda6e97452e778180ad561ecb9f8")
        self._check_disclosure_source("_DIVIDEND_LABEL", review.DIVIDEND_LABEL_REVIEW_SCHEMA,
                                      review._DIVIDEND_LABEL_PRODUCT_PATHS,
                                      "weak-early-beta-gate/scripts/new-a-ui-source/frame.html")

    def test_dividend_payment_requires_exact_scope_bytes_and_authorization(self):
        self.assertEqual(review._DIVIDEND_PAYMENT_BASELINE, "736e4bb02120c8919302a17503068fcd096528c9")
        self.assertIn("weak-early-beta-gate/scripts/dividend-history.json", review._DIVIDEND_PAYMENT_ADDITIONS)
        self._check_disclosure_source("_DIVIDEND_PAYMENT", review.DIVIDEND_PAYMENT_REVIEW_SCHEMA,
                                      review._DIVIDEND_PAYMENT_PRODUCT_PATHS,
                                      "weak-early-beta-gate/scripts/new-a-ui-source/engine/finite-engine.cjs",
                                      additions=review._DIVIDEND_PAYMENT_ADDITIONS)

    def test_xml_publication_requires_exact_scope_bytes_and_authorization(self):
        self.assertEqual(review._XML_PUBLICATION_BASELINE, 'f5e7d6c1176e5e95b06cd063b532f496922c11b6')
        self._check_disclosure_source("_XML_PUBLICATION", review.XML_PUBLICATION_REVIEW_SCHEMA,
                                      review._XML_PUBLICATION_PRODUCT_PATHS,
                                      "scripts/windows/cloud-premium-references/issuer-date-evidence.mjs")

    def test_notification_resume_requires_exact_scope_bytes_and_authorization(self):
        self.assertEqual(review._NOTIFICATION_RESUME_BASELINE, 'b7a7dff4525050ab142abeef681bcba82e45f86e')
        self.assertEqual(review.NOTIFICATION_RESUME_REVIEW_SCHEMA,
                         "NEW_A_MEMBER_NOTIFICATION_RESUME_SUCCESSOR_SOURCE_REVIEW_V1")
        self.assertEqual(review._NOTIFICATION_RESUME_PRODUCT_SHA256, '084cc3b50390ab87d9ae8d1890b8b0da80868bee69a1bd8fe471b7b96a47b8b2')
        self.assertEqual(review._NOTIFICATION_RESUME_CONFIG_SHA256, '0f9e46d3a89aa1a4cc558c19603d64373894f7e5cad055cb02da1029336e25f0')
        self.assertEqual(review._NOTIFICATION_RESUME_CONFIG_SHA256, review._STATE_STORAGE_CONFIG_AFTER_SHA256)
        self.assertEqual(review._NOTIFICATION_RESUME_ADDITIONS, frozenset())
        self.assertEqual(review._NOTIFICATION_RESUME_PRODUCT_PATHS, {
            'tests/cloud_role_runtime.test.cjs',
            'tests/new_a_event_filter.test.cjs',
            'tests/new_a_member_consistency.test.cjs',
            'tests/new_a_member_push.test.cjs',
            'tests/new_a_member_push_core.test.cjs',
            'tests/new_a_member_push_dispatch.test.cjs',
            'tests/new_a_member_push_ui.test.cjs',
            'tests/new_a_owner_push.test.cjs',
            'tests/test_new_a_notification_assets.py',
            'weak-early-beta-gate/scripts/event-calendar.cjs',
            'weak-early-beta-gate/scripts/new-a-ui-source/assets/member-loader.js',
            'weak-early-beta-gate/scripts/new-a-ui-source/assets/member-settings.js',
            'weak-early-beta-gate/src/cloud-push-dispatch.ts',
            'weak-early-beta-gate/src/new-a-member-push-core.ts',
            'weak-early-beta-gate/src/new-a-member-push-dispatch.ts',
            'weak-early-beta-gate/src/new-a-member-push.ts',
            'weak-early-beta-gate/src/new-a-role-integration.ts',
            'weak_early_beta/new_a/notifications.py',
        })
        self.assertEqual(review.acceptance.AUTH_FILES, {
            'report-gate/src/index.ts',
            'weak-early-beta-gate/src/cloud-api.ts',
            'weak-early-beta-gate/src/cloud-membership.ts',
            'weak-early-beta-gate/src/cloud-owner-only.ts',
            'weak-early-beta-gate/src/cloud-role-authority.ts',
            'weak-early-beta-gate/src/index.ts',
            'weak-early-beta-gate/src/new-a-cloud.ts',
        })
        self.assertTrue(review._NOTIFICATION_RESUME_PRODUCT_PATHS.isdisjoint(
            review._SUCCESSOR_REVIEW_PATHS | review.acceptance.AUTH_FILES | {
                review.CONFIG, 'weak-early-beta-gate/member-state-migrations/0001_member_state.sql', 'weak-early-beta-gate/member-migrations/0008_new_a_push_self_tests.sql'}))
        self.config = json.loads(state_storage_config_pair()[1])
        fixture_hash = hashlib.sha256(json.dumps(self.config).encode()).hexdigest()
        del self.config["vars"]["CLOUD_MEMBER_AUDIENCE"]
        with (approval_blobs(self.repo),
              patch.object(review, "_NOTIFICATION_RESUME_CONFIG_SHA256", fixture_hash)):
            self._check_disclosure_source("_NOTIFICATION_RESUME", review.NOTIFICATION_RESUME_REVIEW_SCHEMA,
                                          review._NOTIFICATION_RESUME_PRODUCT_PATHS,
                                          "weak-early-beta-gate/src/new-a-member-push.ts",
                                          other='weak-early-beta-gate/member-migrations/0008_new_a_push_self_tests.sql')

    def test_state_storage_requires_exact_scope_bytes_and_authorization(self):
        self.assertEqual(review._STATE_STORAGE_BASELINE, 'd7ccd7e41952760010f932af56b6a128784ac959')
        self.assertEqual(review.STATE_STORAGE_REVIEW_SCHEMA, "NEW_A_MEMBER_STATE_STORAGE_SUCCESSOR_SOURCE_REVIEW_V1")
        self.assertEqual(review._STATE_STORAGE_PRODUCT_SHA256, 'c83c418952be96fb5efe7a1086eb30ab5746ad9a8c9031249bcfedbc1669c932')
        self.assertEqual(review._STATE_STORAGE_CONFIG_BEFORE_SHA256, '8a75add1d80b9afa827a98baf0c8f4cd20b89ef71f47e584ae33d084f9acf70f')
        self.assertEqual(review._STATE_STORAGE_CONFIG_AFTER_SHA256, '0f9e46d3a89aa1a4cc558c19603d64373894f7e5cad055cb02da1029336e25f0')
        self.assertEqual(review._STATE_STORAGE_ADDITIONS, {'weak-early-beta-gate/member-state-migrations/0001_member_state.sql'})
        self.assertEqual(review._STATE_STORAGE_PRODUCT_PATHS, {
            'tests/cloud_release_config.test.cjs',
            'tests/new_a_member_push.test.cjs',
            'tests/new_a_member_push_core.test.cjs',
            'tests/new_a_member_push_dispatch.test.cjs',
            'tests/new_a_member_selection_runtime.test.cjs',
            'tests/new_a_member_stage_config.test.mjs',
            'tests/new_a_member_worker.test.cjs',
            'tests/test-wrangler-query-bridge.cjs',
            'tests/test_new_a_member_push_host.py',
            'tests/test_new_a_wrangler_response.py',
            'weak-early-beta-gate/member-state-migrations/0001_member_state.sql',
            'weak-early-beta-gate/scripts/prepare-new-a-member-stage.mjs',
            'weak-early-beta-gate/scripts/verify-release-config.mjs',
            'weak-early-beta-gate/src/new-a-member-push-core.ts',
            'weak-early-beta-gate/src/new-a-member-push-dispatch.ts',
            'weak-early-beta-gate/src/new-a-member-push.ts',
            'weak-early-beta-gate/src/new-a-member-storage.ts',
            'weak-early-beta-gate/src/new-a-role-integration.ts',
            'weak-early-beta-gate/wrangler.jsonc',
            'weak_early_beta/new_a/member_push_host.py',
            'weak_early_beta/new_a/publisher.py',
            'weak_early_beta/new_a/wrangler-query.cjs',
        })
        self.assertEqual(review.acceptance.AUTH_FILES, {
            'report-gate/src/index.ts',
            'weak-early-beta-gate/src/cloud-api.ts',
            'weak-early-beta-gate/src/cloud-membership.ts',
            'weak-early-beta-gate/src/cloud-owner-only.ts',
            'weak-early-beta-gate/src/cloud-role-authority.ts',
            'weak-early-beta-gate/src/index.ts',
            'weak-early-beta-gate/src/new-a-cloud.ts',
        })
        self.assertTrue(review._STATE_STORAGE_PRODUCT_PATHS.isdisjoint(
            review._SUCCESSOR_REVIEW_PATHS | review.acceptance.AUTH_FILES))
        self.assertIn(review.CONFIG, review._STATE_STORAGE_PRODUCT_PATHS)
        before, after = state_storage_config_pair()
        with (approval_blobs(self.repo),
              patch.object(review, "_STATE_STORAGE_CONFIG_BEFORE_SHA256", hashlib.sha256(before).hexdigest()),
              patch.object(review, "_STATE_STORAGE_CONFIG_AFTER_SHA256", hashlib.sha256(after).hexdigest())):
            self.assertEqual(review._state_storage_config(before), after)
            self._check_disclosure_source("_STATE_STORAGE", review.STATE_STORAGE_REVIEW_SCHEMA,
                                          review._STATE_STORAGE_PRODUCT_PATHS,
                                          "weak-early-beta-gate/src/new-a-member-storage.ts",
                                          additions=review._STATE_STORAGE_ADDITIONS, config_delta=(before, after))

    def test_filter_controls_requires_exact_scope_bytes_and_authorization(self):
        self.assertEqual(review._FILTER_CONTROLS_BASELINE, '42724e21da4f8e53bb25b013452698e5f308378c')
        self.assertEqual(review.FILTER_CONTROLS_REVIEW_SCHEMA, "NEW_A_MEMBER_FILTER_CONTROLS_SUCCESSOR_SOURCE_REVIEW_V1")
        self.assertEqual(review._FILTER_CONTROLS_PRODUCT_SHA256,
                         "f8c5d21443c8dacc90c9a6c84e9a4a9a8ac4ea0da06d7861778e4a076ca54fcb")
        self.assertEqual(review._FILTER_CONTROLS_ADDITIONS, {
            "tests/new_a_member_selection_runtime.test.cjs",
        })
        self.assertEqual(review._FILTER_CONTROLS_PRODUCT_PATHS, {
            'tests/new_a_member_consistency.test.cjs',
            'tests/new_a_member_push_dispatch.test.cjs',
            'tests/new_a_member_push_ui.test.cjs',
            'tests/new_a_member_selection_runtime.test.cjs',
            'tests/new_a_member_storage.test.cjs',
            'tests/new_a_role_settings_candidate.test.cjs',
            'weak-early-beta-gate/package.json',
            'weak-early-beta-gate/scripts/new-a-ui-source/assets/member-loader.js',
            'weak-early-beta-gate/scripts/new-a-ui-source/assets/member-settings.js',
            'weak-early-beta-gate/scripts/new-a-ui-source/frame.html',
            'weak-early-beta-gate/scripts/new-a-ui-source/settings-dialog.js',
            'weak-early-beta-gate/src/new-a-member-storage.ts',
        })
        self.assertTrue(review._FILTER_CONTROLS_PRODUCT_PATHS.isdisjoint(
            review._SUCCESSOR_REVIEW_PATHS | review.acceptance.AUTH_FILES | {review.CONFIG}))
        with approval_blobs(self.repo):
            self._check_disclosure_source("_FILTER_CONTROLS", review.FILTER_CONTROLS_REVIEW_SCHEMA,
                                          review._FILTER_CONTROLS_PRODUCT_PATHS,
                                          "weak-early-beta-gate/scripts/new-a-ui-source/assets/member-loader.js",
                                          additions=review._FILTER_CONTROLS_ADDITIONS,
                                          other="scripts/windows/weak-early-beta-daily-runner.mjs")

    def test_event_display_requires_exact_scope_bytes_and_authorization(self):
        self.assertEqual(review._EVENT_DISPLAY_BASELINE, '63680d3585c30cb59658c409bdf321ea0650da7e')
        self.assertEqual(review.EVENT_DISPLAY_REVIEW_SCHEMA, "NEW_A_MEMBER_EVENT_DISPLAY_SUCCESSOR_SOURCE_REVIEW_V1")
        self.assertEqual(review._EVENT_DISPLAY_PRODUCT_SHA256,
                         "fdd78c7d78ea5e2b81784e7cd40c5ce41e7738c76ff38bd2d3463f17820028b3")
        self.assertEqual(review._EVENT_DISPLAY_ADDITIONS, {
            "weak-early-beta-gate/member-migrations/0008_new_a_push_self_tests.sql",
        })
        self.assertEqual(review._EVENT_DISPLAY_PRODUCT_PATHS, {
            'tests/new_a_member_consistency.test.cjs',
            'tests/new_a_member_push_ui.test.cjs',
            'tests/new_a_role_presentation_candidate.test.cjs',
            'weak-early-beta-gate/member-migrations/0008_new_a_push_self_tests.sql',
            'weak-early-beta-gate/scripts/new-a-ui-source/assets/member-loader.js',
            'weak-early-beta-gate/scripts/new-a-ui-source/assets/reference-analytics.js',
            'weak-early-beta-gate/scripts/new-a-ui-source/frame.html',
        })
        self.assertTrue(review._EVENT_DISPLAY_PRODUCT_PATHS.isdisjoint(
            review._SUCCESSOR_REVIEW_PATHS | review.acceptance.AUTH_FILES | {review.CONFIG}))
        with approval_blobs(self.repo):
            self._check_disclosure_source("_EVENT_DISPLAY", review.EVENT_DISPLAY_REVIEW_SCHEMA,
                                          review._EVENT_DISPLAY_PRODUCT_PATHS,
                                          "weak-early-beta-gate/scripts/new-a-ui-source/assets/member-loader.js",
                                          additions=review._EVENT_DISPLAY_ADDITIONS,
                                          other="scripts/windows/weak-early-beta-daily-runner.mjs")

    def test_event_filter_requires_exact_scope_bytes_and_authorization(self):
        self.assertEqual(review._EVENT_FILTER_BASELINE, '0c3fe5123005bbf5201bc9a682cbc172811be06f')
        self.assertEqual(review.EVENT_FILTER_REVIEW_SCHEMA, "NEW_A_MEMBER_EVENT_FILTER_SUCCESSOR_SOURCE_REVIEW_V1")
        self.assertEqual(review._EVENT_FILTER_ADDITIONS, {
            'tests/new_a_event_filter.test.cjs',
            'tests/new_a_member_push.test.cjs',
            'tests/new_a_member_push_core.test.cjs',
            'tests/new_a_member_push_dispatch.test.cjs',
            'tests/new_a_member_push_ui.test.cjs',
            'tests/test_new_a_event_calendar.py',
            'tests/test_new_a_event_sources.py',
            'tests/test_new_a_member_push_host.py',
            'weak-early-beta-gate/member-migrations/0007_new_a_member_push.sql',
            'weak-early-beta-gate/scripts/cloud-app-icons/cloud-180.png',
            'weak-early-beta-gate/scripts/cloud-app-icons/cloud-192.png',
            'weak-early-beta-gate/scripts/cloud-app-icons/cloud-512.png',
            'weak-early-beta-gate/scripts/cloud-app-icons/cloud-maskable-512.png',
            'weak-early-beta-gate/scripts/event-calendar.cjs',
            'weak-early-beta-gate/src/new-a-member-push-core.ts',
            'weak-early-beta-gate/src/new-a-member-push-dispatch.ts',
            'weak-early-beta-gate/src/new-a-member-push.ts',
            'weak_early_beta/new_a/event_calendar.py',
            'weak_early_beta/new_a/event_sources.py',
            'weak_early_beta/new_a/member_push_host.py',
        })
        self.assertEqual(review._EVENT_FILTER_PRODUCT_SHA256,
                         "991a50d908bb06aaf5f9d3fa655a14ff09806ebbacf16a524fdc856486f24e6a")
        self.assertEqual(len(review._EVENT_FILTER_PRODUCT_PATHS), 50)
        self.assertIn("weak-early-beta-gate/src/new-a-role-facade.ts", review._EVENT_FILTER_PRODUCT_PATHS)
        self.assertTrue(review._EVENT_FILTER_PRODUCT_PATHS.isdisjoint(
            review._SUCCESSOR_REVIEW_PATHS | review.acceptance.AUTH_FILES | {review.CONFIG}))
        self.assertEqual({path for path in review._EVENT_FILTER_PRODUCT_PATHS if "/member-migrations/" in path},
                         {"weak-early-beta-gate/member-migrations/0007_new_a_member_push.sql"})
        with approval_blobs(self.repo):
            self._check_disclosure_source("_EVENT_FILTER", review.EVENT_FILTER_REVIEW_SCHEMA,
                                          review._EVENT_FILTER_PRODUCT_PATHS,
                                          "weak-early-beta-gate/src/new-a-member-reference.ts",
                                          additions=review._EVENT_FILTER_ADDITIONS,
                                          other="scripts/windows/weak-early-beta-launch-preflight.mjs")

    def test_event_filter_preserves_raw_binary_icon_bytes(self):
        icons = sorted(path for path in review._EVENT_FILTER_ADDITIONS if path.endswith(".png"))
        self.assertEqual(len(icons), 4)
        expected = hashlib.sha256()
        for path in icons:
            # Synthetic binary payloads include CRLF, NUL and non-UTF-8 bytes.
            body = b"\x89PNG\r\n\x1a\n\x00\xff" + path.encode()
            self.write(path, body)
            expected.update(path.encode() + b"\0" + hashlib.sha256(body).digest())
        candidate = self.commit("Add binary icon fixtures")
        with approval_blobs(self.repo):
            self.assertEqual(review._successor_paths(self.repo, self.baseline, candidate,
                                                     allowed_additions=review._EVENT_FILTER_ADDITIONS), set(icons))
            self.assertEqual(review._product_digest(self.repo, candidate, icons), expected.hexdigest())
            delta = review.git(self.repo, *review.review_delta(self.baseline, candidate))
            self.assertEqual(delta.count(b"GIT binary patch\n"), len(icons))

    def test_filter_controls_requires_existing_tiered_audience(self):
        self.write("weak-early-beta-gate/scripts/new-a-ui-source/assets/member-loader.js", b"proposed notice")
        candidate = self.commit("Untiered predecessor")
        with (patch.object(review, "_FILTER_CONTROLS_BASELINE", self.baseline),
              self.assertRaisesRegex(ValueError, "existing tiered audience")):
            review.review_member_release_source(self.repo, self.baseline, candidate)

    def test_event_display_requires_existing_tiered_audience(self):
        self.write("weak-early-beta-gate/scripts/new-a-ui-source/assets/member-loader.js", b"proposed notice")
        candidate = self.commit("Untiered predecessor")
        with (patch.object(review, "_EVENT_DISPLAY_BASELINE", self.baseline),
              self.assertRaisesRegex(ValueError, "existing tiered audience")):
            review.review_member_release_source(self.repo, self.baseline, candidate)

    def test_event_filter_requires_existing_tiered_audience(self):
        self.write("weak_early_beta/new_a/notifications.py", b"proposed notice")
        candidate = self.commit("Untiered predecessor")
        with (patch.object(review, "_EVENT_FILTER_BASELINE", self.baseline),
              self.assertRaisesRegex(ValueError, "existing tiered audience")):
            review.review_member_release_source(self.repo, self.baseline, candidate)

    def test_evidence_data_requires_exact_scope_bytes_and_authorization(self):
        self.assertEqual(review._EVIDENCE_DATA_BASELINE, '41d4789283366bf6d09ec6a7219cd80a03992489')
        self.assertEqual(review.EVIDENCE_DATA_REVIEW_SCHEMA,
                         "NEW_A_MEMBER_EVIDENCE_DATA_SUCCESSOR_SOURCE_REVIEW_V1")
        self.assertEqual(review._EVIDENCE_DATA_PRODUCT_SHA256,
                         'f14c42f2cc346c5e687b75dc57add75c71b29108392202c0fcbfcd953438a589')
        self.assertEqual(review._EVIDENCE_DATA_ADDITIONS, {
            'scripts/windows/test-issuer-evidence-data.mjs',
            'tests/test_new_a_evidence_data.py',
        })
        self._check_disclosure_source("_EVIDENCE_DATA", review.EVIDENCE_DATA_REVIEW_SCHEMA,
                                      review._EVIDENCE_DATA_PRODUCT_PATHS,
                                      "scripts/windows/cloud-premium-references/issuer-date-evidence.mjs",
                                      additions=review._EVIDENCE_DATA_ADDITIONS)

    def test_retained_runtime_requires_exact_scope_bytes_and_authorization(self):
        self.assertEqual(review._RETAINED_RUNTIME_BASELINE, '6f62338b3023997d681c76d09101dc8d78c61dc1')
        self.assertEqual(review.RETAINED_RUNTIME_REVIEW_SCHEMA,
                         "NEW_A_MEMBER_RETAINED_RUNTIME_SUCCESSOR_SOURCE_REVIEW_V1")
        self.assertEqual(review._RETAINED_RUNTIME_PRODUCT_SHA256,
                         '15637274a26f2f661710609c314de293b7a84ecbb063ca1368f80e1e7d8dddb9')
        self._check_disclosure_source("_RETAINED_RUNTIME", review.RETAINED_RUNTIME_REVIEW_SCHEMA,
                                      review._RETAINED_RUNTIME_PRODUCT_PATHS,
                                      "weak_early_beta/new_a/notification_fundamentals.py")

    def test_prior_visibility_requires_exact_scope_bytes_and_authorization(self):
        self.assertEqual(review._VISIBLE_BY_BASELINE, '479e324ccef0ead1322dd8fc9d1b95c59c9b4ff2')
        self.assertEqual(review.VISIBLE_BY_REVIEW_SCHEMA, 'NEW_A_MEMBER_VISIBLE_BY_SUCCESSOR_SOURCE_REVIEW_V1')
        self.assertEqual(review._VISIBLE_BY_ADDITIONS, {
            'scripts/windows/test-issuer-visible-by.mjs', 'tests/test_new_a_visible_by.py',
        })
        self._check_disclosure_source('_VISIBLE_BY', review.VISIBLE_BY_REVIEW_SCHEMA,
                                      review._VISIBLE_BY_PRODUCT_PATHS,
                                      'scripts/windows/cloud-premium-references/issuer-date-evidence.mjs',
                                      additions=review._VISIBLE_BY_ADDITIONS)

    def test_individual_html_publication_requires_exact_scope_bytes_and_authorization(self):
        self.assertEqual(review._INDIVIDUAL_HTML_PUBLICATION_BASELINE,
                         '85c4a8bcc71a688f019b8e6e7c962d718b07ce1e')
        self.assertEqual(review.INDIVIDUAL_HTML_PUBLICATION_REVIEW_SCHEMA,
                         'NEW_A_MEMBER_INDIVIDUAL_HTML_PUBLICATION_SUCCESSOR_SOURCE_REVIEW_V1')
        # Test synthetic reviewed product bytes without granting any release
        # authority to the intentionally unfinished source pins above.
        synthetic_additions = frozenset({
            'scripts/windows/cloud-premium-references/issuer-html-evidence.mjs',
            'scripts/windows/test-issuer-html-evidence.mjs',
        })
        paths = (review._INDIVIDUAL_HTML_PUBLICATION_PRODUCT_PATHS or
                 synthetic_additions | {'scripts/windows/cloud-premium-references/issuer-date-evidence.mjs'})
        additions = (review._INDIVIDUAL_HTML_PUBLICATION_ADDITIONS
                     if review._INDIVIDUAL_HTML_PUBLICATION_PRODUCT_PATHS else synthetic_additions)
        with (patch.object(review, '_INDIVIDUAL_HTML_PUBLICATION_PRODUCT_PATHS', paths),
              patch.object(review, '_INDIVIDUAL_HTML_PUBLICATION_ADDITIONS', additions)):
            self._check_disclosure_source('_INDIVIDUAL_HTML_PUBLICATION',
                                          review.INDIVIDUAL_HTML_PUBLICATION_REVIEW_SCHEMA, paths,
                                          'scripts/windows/cloud-premium-references/issuer-date-evidence.mjs',
                                          additions=additions)

    def test_eir_installation_requires_exact_scope_bytes_and_authorization(self):
        self.assertEqual(review._EIR_INSTALLATION_BASELINE, '8d0d4dacfc2738d0dc8bd78d36f5671f8d03f840')
        self._check_disclosure_source("_EIR_INSTALLATION", review.EIR_INSTALLATION_REVIEW_SCHEMA,
                                      review._EIR_INSTALLATION_PRODUCT_PATHS,
                                      "scripts/windows/cloud-premium-references/issuer-date-evidence.mjs")

    def test_research_and_owner_auth_exact_scope_and_bytes(self):
        self.assertEqual(review._RESEARCH_AND_OWNER_AUTH_BASELINE, '9e6916f5558bf80d4e5cceb041f06b7b69e87ba1')
        self.assertIn('scripts/windows/test-issuer-date-park24.mjs', review._RESEARCH_AND_OWNER_AUTH_ADDITIONS)
        self.assertIn('scripts/windows/cloud-premium-references/issuer-date-evidence.mjs',
                      review._RESEARCH_AND_OWNER_AUTH_PRODUCT_PATHS)
        self._check_disclosure_source("_RESEARCH_AND_OWNER_AUTH", review.RESEARCH_AND_OWNER_AUTH_REVIEW_SCHEMA,
                                      review._RESEARCH_AND_OWNER_AUTH_PRODUCT_PATHS,
                                      "scripts/windows/cloud-premium-references/issuer-date-evidence.mjs",
                                      additions=review._RESEARCH_AND_OWNER_AUTH_ADDITIONS)


class NotificationConcurrentSourceReviewTests(unittest.TestCase):
    """Exact product/component and historical-scope boundaries, synthetic Git only."""
    def setUp(self):
        self.paths=review._NOTICE_PRODUCT_PATHS|review._NOTICE_REVIEW_PATHS
        self.component_paths=review._NOTICE_PRODUCT_PATHS
        self.parents={AFTER:[review._NOTICE_BASELINE],review._NOTICE_COMPONENT:[review._NOTICE_BASELINE]}
        self.edits={}
        config=json.loads(state_storage_config_pair()[1]);config['d1_databases'][1]=review.LIVE_VIEW_BINDING
        self.config=json.dumps(config).encode()
        self.continuity=b'# unchanged prior logic\n'+review._NOTICE_CONTINUITY_BEFORE+b'\n# unchanged following logic\n'
    def git(self,repo,*args):
        if args[0]=='merge-base':return review._NOTICE_BASELINE.encode()
        if args[:3]==('--no-replace-objects','cat-file','commit'):
            return b'tree '+b'c'*40+b'\n'+b''.join(b'parent '+p.encode()+b'\n' for p in self.parents[args[3]])+b'\nfixture'
        if args[0]=='show':
            commit,name=args[1].split(':',1)
            if (commit,name) in self.edits:return self.edits[commit,name]
            if name==review.CONFIG:return self.config
            if name==review._NOTICE_CONTINUITY_PATH:
                return self.continuity if commit==review._NOTICE_BASELINE else self.continuity.replace(review._NOTICE_CONTINUITY_BEFORE,review._NOTICE_CONTINUITY_AFTER)
            return name.encode()
        if args==review.review_delta(review._NOTICE_BASELINE,AFTER):return b'exact full-index notice diff'
        raise AssertionError(args)
    def scope(self,repo,old,new,*,allowed_additions=()):
        self.assertEqual(old,review._NOTICE_BASELINE);self.assertEqual(allowed_additions,review._NOTICE_ADDITIONS)
        return self.component_paths if new==review._NOTICE_COMPONENT else self.paths
    def inspect(self,outer=False):
        with (patch.object(review,'git',side_effect=self.git),patch.object(review,'_successor_paths',side_effect=self.scope),
              patch.object(review,'_product_digest',return_value=review._NOTICE_PRODUCT_SHA256)):
            return (review.review_member_release_source if outer else review._member_successor)(Path('.'),review._NOTICE_BASELINE,AFTER)
    def test_notice_has_separate_seven_paths_and_preserves_historical_four(self):
        self.assertEqual(review._SUCCESSOR_REVIEW_PATHS,{'weak_early_beta/new_a/member_release_source_review.py',
            'weak_early_beta/new_a/member_ordinary_acceptance.py','tests/test_new_a_member_release_source_review.py','tests/test_new_a_member_ordinary_acceptance.py'})
        self.assertEqual(len(review._NOTICE_REVIEW_PATHS),7);self.assertEqual(len(review._NOTICE_PRODUCT_PATHS),18)
        self.assertEqual(review._NOTICE_BASELINE,'44d40417b608d6b6df6cf4fd8e575bb1de579bba')
        self.assertEqual(review._NOTICE_COMPONENT,'e75feb99cbd5d1ce3a64bbddf244797c687c2c0d')
        self.assertEqual(review._NOTICE_PRODUCT_SHA256,'87cb29aa2ab156e0ac7ab6bf447e899428291b962a7d991308fee08d4996cd41')
        self.assertFalse(review._NOTICE_PRODUCT_PATHS & (review.acceptance.AUTH_FILES|{review.CONFIG}|review._NOTICE_DEFERRED_AND_DECODER_PATHS))
    def test_exact_notice_result_and_outer_live_config(self):
        result=self.inspect(outer=True)
        self.assertEqual(result['schema'],review.NOTICE_REVIEW_SCHEMA)
        self.assertEqual(result['member_database_id'],review.LIVE_VIEW_BINDING['database_id'])
        self.assertEqual(result['member_audience'],'tiered');self.assertEqual(result['transition_kind'],'reviewed_worker')
        self.assertTrue(result['notification_only'] and result['frontend_blobs_unchanged'] and result['shared_research_procedure_unchanged'])
        self.assertEqual(result['notification_component_source'],review._NOTICE_COMPONENT)
        self.assertEqual(result['notification_component_paths'],sorted(review._NOTICE_PRODUCT_PATHS))
        self.assertRegex(result['unchanged_auth_sha256'],r'^[a-f0-9]{64}$')
        self.assertNotIn('internal_only',result)
    def test_extra_or_missing_product_review_or_deferred_paths_rejected(self):
        original=self.paths
        for path in ['index.js',review.CONFIG,*sorted(review._NOTICE_DEFERRED_AND_DECODER_PATHS)]:
            self.paths=original|{path}
            with self.subTest(path=path),self.assertRaisesRegex(ValueError,'scope'):self.inspect()
        self.paths=original-{next(iter(review._NOTICE_REVIEW_PATHS))}
        with self.assertRaisesRegex(ValueError,'scope'):self.inspect()
    def test_candidate_and_component_require_exact_single_parent(self):
        for commit in (AFTER,review._NOTICE_COMPONENT):
            for parents in ([],['f'*40],[review._NOTICE_BASELINE,'f'*40]):
                original=self.parents[commit];self.parents[commit]=parents
                with self.subTest(commit=commit,parents=parents),self.assertRaisesRegex(ValueError,'single Git parent'):self.inspect()
                self.parents[commit]=original
    def test_original_component_inventory_must_be_exact(self):
        self.component_paths=review._NOTICE_PRODUCT_PATHS|{'SYNTHETIC_EXTRA.py'}
        with self.assertRaisesRegex(ValueError,'scope'):self.inspect()
    def test_component_and_candidate_bytes_are_both_pinned(self):
        for changed in (AFTER,review._NOTICE_COMPONENT):
            with (patch.object(review,'git',side_effect=self.git),patch.object(review,'_successor_paths',side_effect=self.scope),
                  patch.object(review,'_product_digest',side_effect=lambda repo,commit,paths:'0'*64 if commit==changed else review._NOTICE_PRODUCT_SHA256),
                  self.subTest(changed=changed),self.assertRaisesRegex(ValueError,'component bytes')):
                review._member_successor(Path('.'),review._NOTICE_BASELINE,AFTER)
        with patch.object(review,'_NOTICE_PRODUCT_SHA256',None),self.assertRaisesRegex(ValueError,'not pinned'):self.inspect()
    def test_continuity_logic_change_beyond_schema_enum_rejected(self):
        self.edits[AFTER,review._NOTICE_CONTINUITY_PATH]=self.continuity.replace(review._NOTICE_CONTINUITY_BEFORE,review._NOTICE_CONTINUITY_AFTER)+b'# changed logic\n'
        with self.assertRaisesRegex(ValueError,'schema enumeration'):self.inspect()
    def test_existing_auth_config_and_tiered_audience_remain_exact(self):
        for name,data in [(next(iter(review.acceptance.AUTH_FILES)),b'changed authorization'),(review.CONFIG,self.config+b' '),
                (review.CONFIG,self.config.replace(b'tiered',b'role_only'))]:
            self.edits={(AFTER,name):data}
            with self.subTest(name=name),self.assertRaises(ValueError):self.inspect(outer=True)
    def test_regular_modes_and_allowed_additions_are_not_weakened(self):
        for metadata,path in [(b':100644 120000 '+b'a'*40+b' '+b'b'*40+b' M',next(iter(review._NOTICE_PRODUCT_PATHS))),
                (b':000000 100644 '+b'0'*40+b' '+b'b'*40+b' A','SYNTHETIC_UNAPPROVED.py')]:
            raw=metadata+b'\0'+path.encode()+b'\0'
            with patch.object(review,'git',return_value=raw),self.subTest(path=path),self.assertRaisesRegex(ValueError,'mode or inventory'):
                review._successor_paths(Path('.'),review._NOTICE_BASELINE,AFTER,allowed_additions=review._NOTICE_ADDITIONS)


class RestoredNotificationSourceReviewTests(unittest.TestCase):
    """Synthetic Git metadata only; no real restoration or release authority."""
    def setUp(self):
        self.paths=set(review._RESTORED_NOTIFICATION_PATHS)
        self.component_paths=set(review._RESTORED_NOTIFICATION_COMPONENT_PATHS)
        self.parents=[review._RESTORED_NOTIFICATION_BASELINE]
        self.edits={};self.blob_edits={};self.mode_edits={};self.omitted=set()
        self.core={p:self.blob_oid(p) for p in review._RESTORED_NOTIFICATION_CORE_BLOBS}
        config=json.loads(state_storage_config_pair()[1]);config['d1_databases'][1]=review.LIVE_VIEW_BINDING
        self.config=json.dumps(config).encode()
    def blob_oid(self,path):
        data=path.encode();return hashlib.sha1(b'blob '+str(len(data)).encode()+b'\0'+data).hexdigest()
    def git(self,repo,*args):
        if args[0]=='merge-base':return review._RESTORED_NOTIFICATION_BASELINE.encode()
        if args[:3]==('--no-replace-objects','cat-file','commit'):
            return b'tree '+b'c'*40+b'\n'+b''.join(b'parent '+p.encode()+b'\n' for p in self.parents)+b'\nfixture'
        if args[:3]==('--no-replace-objects','ls-tree','-z'):
            commit=args[3];rows=[]
            for path in args[5:]:
                if (commit,path) in self.omitted:continue
                oid=self.blob_edits.get((commit,path),self.blob_oid(path))
                mode=self.mode_edits.get((commit,path),'100644')
                rows.append(f'{mode} blob {oid}\t{path}'.encode()+b'\0')
            return b''.join(rows)
        if args[0]=='show':
            commit,path=args[1].split(':',1)
            if (commit,path) in self.edits:return self.edits[commit,path]
            return self.config if path==review.CONFIG else path.encode()
        if args==review.review_delta(review._RESTORED_NOTIFICATION_BASELINE,AFTER):return b'exact combined full-index diff'
        raise AssertionError(args)
    def scope(self,repo,old,new,*,allowed_additions=()):
        self.assertEqual(old,review._RESTORED_NOTIFICATION_BASELINE)
        return self.component_paths if new==review._RESTORED_NOTIFICATION_COMPONENT else self.paths
    def product(self,repo,commit,paths):
        if paths==review._RESTORED_NOTIFICATION_STABLE_PATHS:return review._RESTORED_NOTIFICATION_STABLE_SHA256
        self.assertEqual(paths,review._NOTICE_PRODUCT_PATHS)
        return review._NOTICE_PRODUCT_SHA256
    def inspect(self,outer=False):
        with (patch.object(review,'git',side_effect=self.git),patch.object(review,'_successor_paths',side_effect=self.scope),
              patch.object(review,'_product_digest',side_effect=self.product),
              patch.object(review,'_RESTORED_NOTIFICATION_CORE_BLOBS',self.core)):
            return (review.review_member_release_source if outer else review._member_successor)(Path('.'),review._RESTORED_NOTIFICATION_BASELINE,AFTER)
    def test_exact_result_tiered_live_database_and_no_false_only_flags(self):
        result=self.inspect(outer=True)
        self.assertEqual(result['schema'],review.RESTORED_NOTICE_REVIEW_SCHEMA)
        self.assertEqual(result['accepted_owner_source'],review._RESTORED_NOTIFICATION_BASELINE)
        self.assertEqual(result['member_database_id'],review.LIVE_VIEW_BINDING['database_id'])
        self.assertTrue(result['restored_continuity'] and result['restoration_chain_required'])
        self.assertEqual(result['restoration_chain_schema'],'NEW_A_NORMAL_RESTORATION_CHAIN_V1')
        self.assertNotIn('restoration_chain_hops',result)
        self.assertEqual(result['member_audience'],'tiered');self.assertEqual(result['transition_kind'],'reviewed_worker')
        self.assertEqual(result['notification_component_source'],review._NOTICE_COMPONENT)
        self.assertEqual(result['internal_continuity_component_source'],review._NOTICE_BASELINE)
        self.assertNotIn('notification_only',result);self.assertNotIn('internal_only',result)
    def test_exact_inventory_and_historical_registration_sets(self):
        self.assertEqual(len(review._RESTORED_NOTIFICATION_PATHS),44)
        self.assertEqual(len(review._RESTORED_NOTIFICATION_STABLE_PATHS),35)
        self.assertEqual(len(review._SUCCESSOR_REVIEW_PATHS),4)
        self.assertEqual(len(review._NOTICE_REVIEW_PATHS),7)
        self.assertFalse(review._RESTORED_NOTIFICATION_PATHS & (review.acceptance.AUTH_FILES|{review.CONFIG}))
    def test_unfinished_core_pin_is_never_accepted(self):
        for value in (None,'a'*7,'0'*40,'0'*64):
            bad={**self.core,next(iter(self.core)):value}
            with (patch.object(review,'git',side_effect=self.git),patch.object(review,'_RESTORED_NOTIFICATION_CORE_BLOBS',bad),
                  self.subTest(value=value),self.assertRaisesRegex(ValueError,'not pinned')):
                review._check_restored_notification_successor(Path('.'),review._RESTORED_NOTIFICATION_BASELINE,AFTER)
    def test_single_parent_is_required(self):
        for parents in ([],['e'*40],[review._RESTORED_NOTIFICATION_BASELINE,'e'*40]):
            self.parents=parents
            with self.subTest(parents=parents),self.assertRaisesRegex(ValueError,'single Git parent'):self.inspect()
    def test_extra_missing_or_deferred_file_rejected(self):
        original=set(self.paths)
        for path in ['index.js',review.CONFIG,'weak-early-beta-gate/scripts/new-a-ui-source/assets/member-settings.js',
                     'scripts/windows/cloud-premium-references/FUNDAMENTAL_RESEARCH_PROCEDURE.md']:
            self.paths=original|{path}
            with self.subTest(path=path),self.assertRaisesRegex(ValueError,'source scope'):self.inspect()
        self.paths=original-{next(iter(review._RESTORED_NOTIFICATION_CHAIN_PATHS))}
        with self.assertRaisesRegex(ValueError,'source scope'):self.inspect()
    def test_component_inventory_is_exact(self):
        self.component_paths.add('SYNTHETIC_EXTRA')
        with self.assertRaisesRegex(ValueError,'source scope'):self.inspect()
    def test_stable_and_core_blobs_are_exact(self):
        for path in [next(iter(review._RESTORED_NOTIFICATION_STABLE_PATHS)),next(iter(self.core))]:
            self.blob_edits={(AFTER,path):'e'*40}
            with self.subTest(path=path),self.assertRaisesRegex(ValueError,'blob bytes'):self.inspect()
    def test_exact_fixture_clock_registration_only(self):
        path = review._RESTORED_CLOCK_TEST_PATH
        old = review._RESTORED_NOTIFICATION_COMPONENT
        self.blob_edits={(old,path):review._RESTORED_CLOCK_TEST_OLD_BLOB,
                         (AFTER,path):review._RESTORED_CLOCK_TEST_NEW_BLOB}
        def product(repo,commit,paths):
            if commit == AFTER:
                if paths == review._RESTORED_NOTIFICATION_STABLE_PATHS:
                    return review._RESTORED_CLOCK_STABLE_SHA256
                self.assertEqual(paths,review._NOTICE_PRODUCT_PATHS)
                return review._RESTORED_CLOCK_NOTICE_SHA256
            return self.product_original(repo,commit,paths)
        self.product_original=self.product
        self.product=product
        self.assertEqual(self.inspect(outer=True)['schema'],review.RESTORED_NOTICE_REVIEW_SCHEMA)
        good=dict(self.blob_edits)
        for changed in ({(old,path):'e'*40},{(AFTER,path):'e'*40},
                        {(AFTER,next(iter(review._RESTORED_NOTIFICATION_STABLE_PATHS-{path}))):'e'*40}):
            self.blob_edits={**good,**changed}
            with self.subTest(changed=changed),self.assertRaisesRegex(ValueError,'blob bytes'):
                self.inspect()
        self.blob_edits=good
        self.product=lambda repo,commit,paths: ('0'*64 if commit==AFTER and paths==review._NOTICE_PRODUCT_PATHS else product(repo,commit,paths))
        with self.assertRaisesRegex(ValueError,'blob bytes'):self.inspect()

    def test_all_regular_modes_full_oids_and_inventory_required(self):
        path=next(iter(self.paths))
        for mode in ('120000','160000','100755'):
            self.mode_edits={(AFTER,path):mode}
            with self.subTest(mode=mode),self.assertRaisesRegex(ValueError,'regular blobs'):self.inspect()
        self.mode_edits={};self.blob_edits={(AFTER,path):'a'*7}
        with self.assertRaisesRegex(ValueError,'full OIDs'):self.inspect()
        self.blob_edits={};self.omitted={(AFTER,path)}
        with self.assertRaisesRegex(ValueError,'inventory differs'):self.inspect()
    def test_core_object_payload_must_match_registered_oid(self):
        path=next(iter(self.core))
        self.edits[(AFTER,path)]=b'payload differs from the recorded core object'
        with self.assertRaisesRegex(ValueError,'core blob object'):self.inspect()
    def test_product_digest_is_independently_checked(self):
        with (patch.object(review,'git',side_effect=self.git),patch.object(review,'_successor_paths',side_effect=self.scope),
              patch.object(review,'_RESTORED_NOTIFICATION_CORE_BLOBS',self.core),patch.object(review,'_product_digest',return_value='0'*64),
              self.assertRaisesRegex(ValueError,'blob bytes')):
            review._member_successor(Path('.'),review._RESTORED_NOTIFICATION_BASELINE,AFTER)
    def test_auth_config_decoder_and_scope_instructions_are_unchanged(self):
        for path in [next(iter(review.acceptance.AUTH_FILES)),review.CONFIG,
                     'weak_early_beta/new_a/detection_output.py',
                     'scripts/windows/cloud-premium-references/FUNDAMENTAL_RESEARCH_PROCEDURE.md']:
            self.edits={(AFTER,path):b'changed protected source'}
            with self.subTest(path=path),self.assertRaises(ValueError):self.inspect(outer=True)


class EarlyRecoveryIncrementalReviewTests(unittest.TestCase):
    """Unit fixtures only; these are never native/receipt/CI/host authority."""
    def rows(self):
        old = {p: '1'*40 for p in review._EARLY_MODIFIED}
        new = {p: '2'*40 for p in review._EARLY_PATHS}
        records = []
        for p in sorted(new):
            meta = (':100644 100644 ' + old[p] + ' ' + new[p] + ' M' if p in old
                    else ':000000 100644 ' + '0'*40 + ' ' + new[p] + ' A')
            records.append(meta.encode() + b'\0' + p.encode() + b'\0')
        return records, old, new

    def test_exact_two_adds_two_modifications_required(self):
        records, old, new = self.rows()
        self.assertEqual(review._early_delta_rows(b''.join(records), old, new), new)
        self.assertEqual(len(new),4); self.assertEqual(len(old),2)
        for invalid in (records[:-1], records+[records[-1]], records[:-1]+[records[0]]):
            with self.subTest(inventory=invalid), self.assertRaises(ValueError):
                review._early_delta_rows(b''.join(invalid), old, new)
        with self.assertRaises(ValueError):
            review._early_delta_rows(b''.join(records)[:-1], old, new)

    def test_wrong_type_status_oid_and_mode_are_denied(self):
        records,old,new=self.rows()
        raw=b''.join(records)
        for before,after in [(b':000000 100644', b':000000 120000'),(b':100644 100644',b':100644 100755'),
            (b':000000 100644', b':000000 160000'),(b' A\0',b' R100\0'),(b' M\0',b' C100\0'),
            (b' M\0',b' D\0'),(b'0'*40+b' ',b'9'*40+b' '),(b'2'*40+b' ',b'3'*40+b' '),
            (b'1'*40+b' ',b'7'*40+b' '),(b'2'*40+b' ',b'2'*8+b' ')]:
            with self.subTest(after=after), self.assertRaises(ValueError):
                review._early_delta_rows(raw.replace(before,after,1), old, new)
        for extra in (review.CONFIG,review.ENTRY,'weak_early_beta/new_a/member_ordinary_acceptance.py',
                'scripts/windows/weak-early-beta-daily-runner.mjs','weak_early_beta/new_a/delivery_notifications.py',
                'weak_early_beta/new_a/release_restoration_chain.py'):
            with self.subTest(path=extra),self.assertRaises(ValueError):
                review._early_delta_rows(raw.replace(review._EARLY_TEST.encode(),extra.encode(),1), old, new)

    def test_original_commit_object_and_unique_parent_are_checked(self):
        parent=review._EARLY_PARENT.encode();tree=b'c'*40
        def obj(lines):
            return b'tree '+tree+b'\n'+b''.join(b'parent '+p+b'\n' for p in lines)+b'\na test fixture'
        raw=obj([parent]);commit=review._early_git_oid(b'commit',raw)
        with patch.object(review,'git',return_value=raw):
            self.assertEqual(review._early_pinned_tree('.',commit,review._EARLY_PARENT),tree.decode())
            with self.assertRaisesRegex(ValueError,'original commit bytes'): review._early_pinned_tree('.','f'*40,review._EARLY_PARENT)
        for lines in ([],[b'd'*40],[parent,parent],[parent,b'd'*40]):
            raw=obj(lines)
            with self.subTest(parents=lines),patch.object(review,'git',return_value=raw),self.assertRaisesRegex(ValueError,'one pinned parent'):
                review._early_pinned_tree('.',review._early_git_oid(b'commit',raw),review._EARLY_PARENT)

    def fixture_files(self):
        norm=b"fixture\n_EARLY_SELF_TEMPLATE = '"+b'0'*64+b"'\nend\n"
        own=hashlib.sha256(norm).hexdigest()
        data={k:k.encode() for k in review._EARLY_PATHS}
        data[review._EARLY_REVIEWER]=norm.replace(b'0'*64,own.encode(),1)
        pins={p:hashlib.sha256(data[p]).hexdigest() for p in review._EARLY_PATHS-{review._EARLY_REVIEWER}}
        return data,pins,own

    def test_reviewed_blobs_and_pinned_review_program_are_exact(self):
        data,pins,own=self.fixture_files()
        with patch.object(review,'_EARLY_DATA_PINS',pins),patch.object(review,'_EARLY_SELF_TEMPLATE',own):
            self.assertEqual(set(review._early_hash_files(data)),review._EARLY_PATHS)
            for p in data:
                with self.subTest(path=p),self.assertRaises(ValueError):
                    review._early_hash_files({**data,p:data[p]+b'changed'})
            for replace in (data[review._EARLY_REVIEWER].replace(own.encode(),b'd'*64),
                    data[review._EARLY_REVIEWER]*2):
                with self.assertRaises(ValueError):
                    review._early_hash_files({**data,review._EARLY_REVIEWER:replace})
        for bogus in ('', '0'*64,'unassigned', 'AB'*32):
            with self.subTest(bogus=bogus),patch.object(review,'_EARLY_SELF_TEMPLATE',bogus),self.assertRaises(ValueError):
                review._early_hash_files(data)

    def test_missing_or_changed_parent_proof_cannot_admit_child(self):
        from weak_early_beta.new_a.files import digest
        parent={'schema':review.RESTORED_NOTICE_REVIEW_SCHEMA,'accepted_owner_source':review._RESTORED_NOTIFICATION_BASELINE,
            'candidate_source':review._EARLY_PARENT,'reviewed_diff_sha256':review._EARLY_PARENT_DIFF}
        with (patch.object(review,'git',return_value=b''),patch.object(review,'_early_pinned_tree',side_effect=[review._EARLY_PARENT_TREE,'b'*40]),
              patch.object(review,'review_member_release_source',return_value=parent) as historical,
              patch.object(review,'_regular_blob_map',side_effect=AssertionError('no child after denied parent')),
              self.assertRaisesRegex(ValueError,'44-path')):
            self.assertNotEqual(digest(parent),review._EARLY_PARENT_REVIEW)
            review._early_source_report('.',review._RESTORED_NOTIFICATION_BASELINE,'f'*40)
        historical.assert_called_once_with('.',review._RESTORED_NOTIFICATION_BASELINE,review._EARLY_PARENT)

    def test_no_empty_retag_or_replaced_source(self):
        for candidate in (review._EARLY_PARENT,review._RESTORED_NOTIFICATION_BASELINE):
            with self.subTest(candidate=candidate),self.assertRaisesRegex(ValueError,'distinct'):
                review._early_source_report('.',review._RESTORED_NOTIFICATION_BASELINE,candidate)
        with patch.object(review,'git',return_value=b'refs/replace/example\n'),self.assertRaisesRegex(ValueError,'unreplaced'):
            review._early_source_report('.',review._RESTORED_NOTIFICATION_BASELINE,'f'*40)
        with (patch.object(review,'git',return_value=b''),patch.object(review,'_early_pinned_tree',return_value=review._EARLY_PARENT_TREE),
              self.assertRaisesRegex(ValueError,'empty')):
            review._early_source_report('.',review._RESTORED_NOTIFICATION_BASELINE,'f'*40)

    def test_child_provenance_is_separate_from_live_baseline_and_is_not_authority(self):
        from weak_early_beta.new_a.files import digest
        data,pins,own=self.fixture_files()
        base=review._RESTORED_NOTIFICATION_BASELINE;parent=review._EARLY_PARENT;candidate='e'*40
        predecessor={'schema':review.RESTORED_NOTICE_REVIEW_SCHEMA,'accepted_owner_source':base,'candidate_source':parent,
            'restoration_chain_required':True,'reviewed_diff_sha256':review._EARLY_PARENT_DIFF}
        original={p:'1'*40 for p in review._EARLY_MODIFIED}
        child={p:review._early_git_oid(b'blob',b) for p,b in data.items()}
        by_oid={child[p]:b for p,b in data.items()}
        records=[]
        for p in sorted(child):
            info=((':100644 100644 '+original[p]+' '+child[p]+' M') if p in original
                  else (':000000 100644 '+'0'*40+' '+child[p]+' A'))
            records.append(info.encode()+b'\0'+p.encode()+b'\0')
        def git(repo,*args):
            self.assertEqual(args[0],'--no-replace-objects')
            op=args[1:]
            if op[0]=='for-each-ref':return b''
            if op[:2]==('cat-file','blob'):return by_oid[op[2]]
            if op==review.path_delta(parent,candidate):return b''.join(records)
            if op==review.review_delta(parent,candidate):return b'incremental fixture'
            if op==review.review_delta(base,candidate):return b'aggregate fixture'
            raise AssertionError(op)
        with (patch.dict('os.environ',{},clear=True),patch.object(review,'git',side_effect=git),
              patch.object(review,'_early_pinned_tree',side_effect=[review._EARLY_PARENT_TREE,'c'*40]),
              patch.object(review,'review_member_release_source',return_value=predecessor) as old_guard,
              patch.object(review,'_EARLY_PARENT_REVIEW',digest(predecessor)),patch.object(review,'_regular_blob_map',side_effect=[original,child]),
              patch.object(review,'_EARLY_DATA_PINS',pins),patch.object(review,'_EARLY_SELF_TEMPLATE',own)):
            result=review._early_source_report('.',base,candidate)
        old_guard.assert_called_once_with('.',base,parent)
        self.assertEqual((result['accepted_owner_source'],result['candidate_source']),(base,candidate))
        self.assertIs(result['restoration_chain_required'], True)
        self.assertEqual(result['reviewed_diff_sha256'],hashlib.sha256(b'aggregate fixture').hexdigest())
        inc=result['incremental_source_review']
        self.assertEqual(inc['incremental_diff_sha256'],hashlib.sha256(b'incremental fixture').hexdigest())
        self.assertEqual(inc['reviewed_parent'],parent); self.assertEqual(inc['blob_ids'],child)
        self.assertEqual(inc['blob_sha256'],{p:hashlib.sha256(b).hexdigest() for p,b in data.items()})
        self.assertNotIn('owner_review',result);self.assertNotIn('ci_run_id',result);self.assertNotIn('restoration_chain_hops',result)
