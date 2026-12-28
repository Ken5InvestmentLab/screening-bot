"""Historical approval reads return the exact bytes verified by ordinary Git."""

from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from weak_early_beta.new_a import approval_git as reader

from weak_early_beta.new_a.approval_git import approval_blobs, approval_git


class ApprovalGitTests(unittest.TestCase):
    def setUp(self):
        workspace = tempfile.TemporaryDirectory()
        self.addCleanup(workspace.cleanup)
        self.repo = Path(workspace.name)
        self.git("init", "-q")
        (self.repo / "evidence.txt").write_bytes(b"original\r\nbytes\x00\xff\n")
        self.git("add", "evidence.txt")
        self.commit("original")
        self.original = self.git("rev-parse", "HEAD").strip().decode()
        (self.repo / "evidence.txt").write_bytes(b"new\n")
        self.git("add", "evidence.txt")
        self.commit("new")

    def git(self, *args):
        return subprocess.check_output(["git", *args], cwd=self.repo)

    def commit(self, message):
        self.git("-c", "user.name=Approval Test", "-c", "user.email=test@example.invalid", "commit", "-qm", message)

    def test_pins_are_decoded_independently_and_other_commands_are_live(self):
        older = self.original + ":evidence.txt"
        newer = self.git("rev-parse", "HEAD").strip().decode() + ":evidence.txt"
        with approval_blobs(self.repo):
            self.assertEqual(approval_git(self.repo, "show", older), self.git("show", older))
            self.assertEqual(approval_git(self.repo, "show", newer), self.git("show", newer))
            self.assertEqual(approval_git(self.repo, "show", older), self.git("show", older))
            self.assertEqual(approval_git(self.repo, "rev-parse", "HEAD"), self.git("rev-parse", "HEAD"))
            with self.assertRaises(subprocess.CalledProcessError):
                approval_git(self.repo, "show", self.original + ":missing.txt")
            self.assertEqual(approval_git(self.repo, "show", newer), self.git("show", newer))

    def test_regular_git_is_used_with_replacement_refs(self):
        self.git("replace", self.original, "HEAD")
        target = self.original + ":evidence.txt"
        with approval_blobs(self.repo):
            self.assertEqual(approval_git(self.repo, "show", target), b"new\n")

    def test_fails_if_replacements_appear_during_the_read(self):
        with self.assertRaisesRegex(ValueError, "replacement refs changed"):
            with approval_blobs(self.repo):
                self.git("replace", self.original, "HEAD")

    def test_prefetched_commands_keep_the_exact_git_output_and_consume_it_once(self):
        after = self.git('rev-parse', 'HEAD').strip().decode()
        commands = [('merge-base', self.original, after), reader.path_delta(self.original, after),
                    reader.review_delta(self.original, after)]
        expected = [self.git(*args) for args in commands]
        with approval_blobs(self.repo):
            reader.prefetch_review(self.repo, self.original, after)
            reader.prefetch_review(self.repo, self.original, after)
            self.assertEqual(set(reader._ACTIVE.get()[3]), set(commands))
            for cmd, original in zip(reversed(commands), reversed(expected)):
                self.assertEqual(approval_git(self.repo, *cmd), original)
            self.assertFalse(reader._ACTIVE.get()[3])
            self.assertEqual(approval_git(self.repo, 'rev-parse', 'HEAD').strip().decode(), after)
        self.assertIsNone(reader._ACTIVE.get())

    def test_prefetch_is_local_scoped_and_never_treats_refs_as_fixed_commits(self):
        after = self.git('rev-parse', 'HEAD').strip().decode()
        with approval_blobs(self.repo):
            reader.prefetch_review(self.repo.parent, self.original, after)
            for name in ('HEAD', after[:9], '--help', '', None):
                reader.prefetch_review(self.repo, self.original, name)
                reader.prefetch_review(self.repo, name, after)
            self.assertFalse(reader._ACTIVE.get()[3])
        self.git('replace', self.original, 'HEAD')
        with approval_blobs(self.repo):
            reader.prefetch_review(self.repo, self.original, after)
            self.assertIsNone(reader._ACTIVE.get())

    def test_failed_prefetch_retries_the_ordinary_read_and_a_real_failure_still_fails(self):
        after = self.git('rev-parse', 'HEAD').strip().decode()
        expected = self.git('merge-base', self.original, after)
        actual = subprocess.check_output
        def read(command, **kw):
            if kw.get('env', {}).get('GIT_NO_LAZY_FETCH') == '1':
                raise subprocess.CalledProcessError(128, command)
            return actual(command, **kw)
        with patch.object(reader.subprocess, 'check_output', side_effect=read), approval_blobs(self.repo):
            reader.prefetch_review(self.repo, self.original, after)
            self.assertEqual(approval_git(self.repo, 'merge-base', self.original, after), expected)
            reader.prefetch_review(self.repo, self.original, '0' * 40)
            with self.assertRaises(subprocess.CalledProcessError):
                approval_git(self.repo, 'merge-base', self.original, '0' * 40)

    def test_replacements_racing_with_prefetch_invalidate_the_whole_verification(self):
        after = self.git('rev-parse', 'HEAD').strip().decode()
        with self.assertRaisesRegex(ValueError, 'replacement refs changed'):
            with approval_blobs(self.repo):
                reader.prefetch_review(self.repo, self.original, after)
                self.git('replace', self.original, 'HEAD')
        self.assertIsNone(reader._ACTIVE.get())

    def test_non_checkout_still_uses_the_validator_and_propagates_denial(self):
        from weak_early_beta.new_a import run
        import json
        with tempfile.TemporaryDirectory() as folder:
            repo = Path(folder)
            value = {'owner_acceptance': {'continuing_acceptance': {'sha256': 'b' * 64}}}
            (repo/'activation.json').write_text(json.dumps(value), encoding='utf8')
            with patch.object(reader, 'approval_blobs', side_effect=AssertionError('not a checkout')), \
                    patch('weak_early_beta.new_a.acceptance.validate_activation', side_effect=ValueError('revoked')) as validate:
                with self.assertRaisesRegex(ValueError, 'revoked'):
                    run.require_activation(repo, repo)
                validate.assert_called_once_with(value, repo)

    def test_cli_rechecks_each_activation_and_rejects_a_later_denial(self):
        from weak_early_beta.new_a import run
        import json
        path = self.repo / 'activation.json'
        value = {'owner_acceptance': {'continuing_acceptance': {'sha256': 'a' * 64}}}
        path.write_text(json.dumps(value), encoding='utf8')
        observed = []
        def validate(data, repo):
            self.assertIsNotNone(reader._ACTIVE.get())
            observed.append(data)
            if data.get('revoked'):
                raise ValueError('revoked')
            return data
        with patch('weak_early_beta.new_a.acceptance.validate_activation', side_effect=validate):
            self.assertEqual(run.require_activation(self.repo, self.repo), value)
            path.write_text(json.dumps(dict(value, revoked=True)), encoding='utf8')
            with self.assertRaisesRegex(ValueError, 'revoked'):
                run.require_activation(self.repo, self.repo)
        self.assertEqual(len(observed), 2)
        self.assertIsNone(reader._ACTIVE.get())

    def test_recovery_propagates_activation_revocation_before_head_selection(self):
        from weak_early_beta.new_a import continuing_acceptance as ca, fundamental_backlog as fb
        from weak_early_beta.new_a.files import atomic_write, private_root
        application = '1' * 64
        value = {'owner_acceptance': {'application_id': application}}
        atomic_write(private_root(self.repo)/'activation.json', value)
        completed = ca.root(self.repo)/'applications'/application/'completed.json'
        atomic_write(completed, {'schema': ca.MEMBER_ORDINARY_APPLICATION_SCHEMA})
        with patch('weak_early_beta.new_a.acceptance.validate_activation', side_effect=ValueError('revoked')) as validate, \
                patch.object(fb, '_clean_head', side_effect=AssertionError('revoked release selected')):
            with self.assertRaisesRegex(ValueError, 'revoked'):
                fb._authority(self.repo)
            validate.assert_called_once_with(value, self.repo.resolve())

    def test_authority_revalidates_release_once_and_checks_current_head(self):
        from weak_early_beta.new_a import fundamental_backlog as fb
        release = {'source_commit': self.git('rev-parse','HEAD').strip().decode()}
        with patch('weak_early_beta.new_a.continuing_transition.ordinary_runtime_release',
                   side_effect=[release, None, release]) as resolve:
            self.assertEqual(fb._authority(self.repo), release['source_commit'])
            self.assertEqual(resolve.call_count, 1)
            with self.assertRaisesRegex(ValueError, 'selected approved source'):
                fb._authority(self.repo)
            (self.repo/'untracked.txt').write_text('changed',encoding='utf8')
            with self.assertRaisesRegex(ValueError, 'clean checkout changed'):
                fb._authority(self.repo)
        self.assertEqual(resolve.call_count, 3)
