"""Read fixed approval inputs during one full verification."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from contextvars import ContextVar
import os
from pathlib import Path
import re
import subprocess


_GIT = ("git", "--no-optional-locks")
_BLOB = re.compile(r"[a-f0-9]{40}:([A-Za-z0-9_.-]+/)*[A-Za-z0-9_.-]+")
_HEADER = re.compile(rb"[a-f0-9]{40} blob (0|[1-9][0-9]{0,8})\n")
_ACTIVE = ContextVar("approval_git_reader", default=None)


def _replacement_refs(repo):
    return subprocess.check_output(
        [*_GIT, "for-each-ref", "--format=%(objectname) %(refname)", "refs/replace"],
        cwd=repo,
    )


@contextmanager
def approval_blobs(repo):
    """Retain ordinary Git reads where a repository uses object replacements."""
    repo = Path(repo).resolve()
    if "GIT_REPLACE_REF_BASE" in os.environ or _replacement_refs(repo):
        yield
        return

    # A single verification can span many accepted revisions. Only the fixed
    # Git command outputs are prepared concurrently. No decision is memoized.
    with subprocess.Popen(
        [*_GIT, "cat-file", "--batch"],
        cwd=repo,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
    ) as process:
        pool = ThreadPoolExecutor(max_workers=6)
        token = _ACTIVE.set((repo, process, pool, {}))
        try:
            yield
            if _replacement_refs(repo):
                raise ValueError("Approval Git replacement refs changed during verification")
        finally:
            _ACTIVE.reset(token)
            pool.shutdown(wait=True, cancel_futures=True)
            process.stdin.close()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()


def path_delta(baseline, candidate):
    return ("diff", "--raw", "--no-abbrev", "--no-renames", "-z", baseline, candidate, "--")


def review_delta(baseline, candidate):
    return ("diff", "--binary", "--full-index", "--no-renames", "--no-ext-diff", "--no-textconv",
            "--no-color", "--src-prefix=a/", "--dst-prefix=b/", "--unified=3", "--diff-algorithm=myers",
            "--no-indent-heuristic", baseline, candidate, "--")


def prefetch_review(repo, baseline, candidate):
    """Queue only historical, full-commit comparisons for this verification."""
    active = _ACTIVE.get()
    if (not active or Path(repo).resolve() != active[0] or
            not all(isinstance(s, str) and re.fullmatch(r"[a-f0-9]{40}", s) for s in (baseline, candidate))):
        return
    root, _, pool, pending = active
    for command in (("merge-base", baseline, candidate),
                    path_delta(baseline, candidate), review_delta(baseline, candidate)):
        if command not in pending:
            pending[command] = pool.submit(
                subprocess.check_output, [*_GIT, *command], cwd=root,
                env={**os.environ, "GIT_NO_LAZY_FETCH": "1"}, stderr=subprocess.DEVNULL)


def approval_git(repo, *args):
    active = _ACTIVE.get()
    if active and args in active[3] and Path(repo).resolve() == active[0]:
        try:
            return active[3].pop(args).result()
        except subprocess.CalledProcessError:
            # Missing local objects still go through the original, normal Git path.
            pass
    if (active is None or len(args) != 2 or args[0] != "show"
            or not isinstance(args[1], str) or not _BLOB.fullmatch(args[1])
            or Path(repo).resolve() != active[0]):
        return subprocess.check_output([*_GIT, *args], cwd=repo)

    process = active[1]
    request = args[1].encode("ascii")
    process.stdin.write(request + b"\n")
    process.stdin.flush()
    header = process.stdout.readline(len(request) + 64)
    if header == request + b" missing\n":
        raise subprocess.CalledProcessError(128, [*_GIT, *args])
    match = _HEADER.fullmatch(header)
    if not match:
        raise ValueError("Approval Git object is not a regular blob")
    size = int(match.group(1))
    if size > 128 * 1024 * 1024:
        raise ValueError("Approval Git blob exceeds the retained input limit")
    body = process.stdout.read(size)
    if len(body) != size or process.stdout.read(1) != b"\n":
        raise ValueError("Approval Git blob output is incomplete")
    return body
