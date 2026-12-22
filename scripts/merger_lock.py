"""merger_lock.py — one merger per target branch, on this machine (#287).

Two mergers on one target branch would each merge a PR checked against a tip the other is about to move. A
merger run holds one lock per (repo, target branch) from before it reads the queue until it ends.
``prep_merger.py`` takes it and ``merge_route.py`` checks it on every call; both compose this module in-process.

**The file.** ``/tmp/gh-merger-locks-<uid>/<16 hex>.json``, the hex being the start of
``sha256("<owner/repo>\\0<target>")`` with the repo lower-cased, since GitHub reads two spellings of one repo as
the same repo. It is not in the clone, so two clones on one machine still meet at one lock. It holds
``{repo, target, token, started_at, pr}``: ``token`` is what the run proves its hold with, ``pr`` the PR it has in
hand. A lock never expires: a run waiting an hour on CI is normal, so only the operator can say that a run is gone
(:func:`take_over`).

**Concurrency.** Every function runs under an exclusive ``flock`` on a ``.guard`` file beside the lock, which the
kernel drops when its process dies, so each read-compare-write is one step: of two concurrent take-overs, exactly one
wins. The lock itself is published whole (:func:`_create`), so a run killed mid-write leaves no half-written lock.

**Trust.** The directory is a fixed ``/tmp`` path another account could create first. A directory or file the
current user does not own, a symlink, a directory others can write to, and a file that is not this lock's record all
read as ``unreadable``. The caller treats that as a hard failure and never as "no merger is running".

Every function but :func:`lock_path` returns ``{ok, token, holder, reason}``: ``holder`` is
``{token, started_at, pr}`` or ``None``, and ``reason`` is ``None`` or one of :data:`REASONS`. No state of the path makes
one raise. An argument that cannot name a lock or a PR (a ``target`` with no UTF-8 form, a ``pr`` that is no PR number)
is the caller's error: it raises ``ValueError`` before the lock is touched. ``base_dir`` replaces the
lock directory, for a test. Import-only: no subcommand, no envelope, no decision code of its own.
"""

import contextlib
import fcntl
import json
import os
import re
import secrets
import stat
import time
from pathlib import Path

from pipelib import atomic
from pipelib.hashing import sha256_hex

# Why a call did not succeed. `held`: `acquire` found a holder. `not-holder`: the token passed is not the lock's
# (or there is no lock). `changed`: `take_over` found another holder than the one it was told of, or none.
# `unreadable`: the path cannot be trusted, read or written, never a bad argument, which raises.
REASONS = ("held", "not-holder", "changed", "unreadable")

_TOKEN_RE = re.compile(r"[0-9a-f]{32}")
_STARTED_AT_RE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z")
_FIELDS = {"repo", "target", "token", "started_at", "pr"}


class _Unreadable(Exception):
    """The lock path is not one this process can trust."""


def lock_path(repo, target, base_dir=None):
    """The lock file's path for ``target`` (a branch name) in ``repo`` (``owner/repo``)."""
    base = Path(base_dir) if base_dir is not None else Path("/tmp/gh-merger-locks-%d" % os.getuid())
    return base / ("%s.json" % sha256_hex(("%s\0%s" % (repo.lower(), target)).encode("utf-8"))[:16])


def _result(record=None, reason=None):
    """The one result shape. ``record`` is the lock as it now stands, or ``None``."""
    holder = {key: record[key] for key in ("token", "started_at", "pr")} if record is not None else None
    ok = reason is None
    return {"ok": ok, "token": holder["token"] if ok and holder else None, "holder": holder, "reason": reason}


def _require_owned(st, is_kind):
    if not is_kind(st.st_mode) or st.st_uid != os.getuid():
        raise _Unreadable


@contextlib.contextmanager
def _guarded(path):
    """Hold the guard over ``path``, creating and checking its directory first."""
    directory = str(path.parent)
    with contextlib.suppress(FileExistsError):
        os.mkdir(directory, 0o700)
    st = os.lstat(directory)
    _require_owned(st, stat.S_ISDIR)
    if st.st_mode & 0o022:
        raise _Unreadable
    fd = os.open(str(path.with_suffix(".guard")), os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
    try:
        _require_owned(os.fstat(fd), stat.S_ISREG)
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        os.close(fd)


def _read(path, repo, target):
    """The lock's record, or ``None`` when there is no lock."""
    try:
        fd = os.open(str(path), os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        return None
    with os.fdopen(fd, "r", encoding="utf-8") as fh:
        _require_owned(os.fstat(fh.fileno()), stat.S_ISREG)
        record = json.load(fh)
    if not (
        isinstance(record, dict) and set(record) == _FIELDS
        and isinstance(record["repo"], str) and record["repo"].lower() == repo.lower() and record["target"] == target
        and isinstance(record["token"], str) and _TOKEN_RE.fullmatch(record["token"])
        and isinstance(record["started_at"], str) and _STARTED_AT_RE.fullmatch(record["started_at"])
        and (record["pr"] is None or type(record["pr"]) is int)
    ):
        raise _Unreadable
    return record


def _new_record(repo, target):
    return {"repo": repo, "target": target, "token": secrets.token_hex(16),
            "started_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "pr": None}


def _create(path, record):
    """Publish a new lock. It is written under a temporary name and linked into place, so the lock appears whole or not
    at all, and never over one that exists (``os.link`` refuses)."""
    tmp = path.with_name("%s.%s.tmp" % (path.stem, record["token"]))
    fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(record, fh)
        os.link(str(tmp), str(path))
    finally:
        os.unlink(str(tmp))


def _replace(path, record):
    atomic.write_text(path, json.dumps(record), ".%s-" % path.stem)


def _locked(repo, target, base_dir, step):
    """Run ``step(path, record)`` under the guard, any untrusted path or failed read or write as ``unreadable``."""
    path = lock_path(repo, target, base_dir)
    try:
        with _guarded(path):
            return step(path, _read(path, repo, target))
    except (_Unreadable, OSError, ValueError, RecursionError):
        return _result(reason="unreadable")


def acquire(repo, target, base_dir=None):
    """Take the lock with a new token, or ``held`` with the holder's facts."""
    def step(path, record):
        if record is not None:
            return _result(record, "held")
        record = _new_record(repo, target)
        _create(path, record)
        return _result(record)
    return _locked(repo, target, base_dir, step)


def _is_holder(record, token):
    return record is not None and record["token"] == token


def holds(repo, target, token, base_dir=None):
    """Whether ``token`` still holds the lock, else ``not-holder`` with whoever does, or with ``holder`` ``None`` when no
    run does."""
    return _locked(repo, target, base_dir,
                   lambda _path, record: _result(record, None if _is_holder(record, token) else "not-holder"))


def take_over(repo, target, holder_token, base_dir=None):
    """Replace the holder the operator was shown, ``holder_token``, with a new run: a compare-and-swap. ``changed``
    when the lock is held by another run by now, or by none."""
    def step(path, record):
        if not _is_holder(record, holder_token):
            return _result(record, "changed")
        record = _new_record(repo, target)
        _replace(path, record)
        return _result(record)
    return _locked(repo, target, base_dir, step)


def _pr_number(pr):
    """``pr`` as :func:`_read` accepts it, or ``ValueError``."""
    if pr is None or (type(pr) is int and pr > 0):
        return pr
    if isinstance(pr, str) and re.fullmatch(r"[1-9][0-9]*", pr):
        return int(pr)
    raise ValueError("merger_lock: %r is not a PR number" % (pr,))


def note_pr(repo, target, token, pr, base_dir=None):
    """Record the PR the holder has in hand (``None`` for none), which a refused second merger is told. A ``pr`` that is
    no PR number raises ``ValueError`` with the lock unchanged: written, it would make the lock unreadable to its own
    holder."""
    pr = _pr_number(pr)

    def step(path, record):
        if not _is_holder(record, token):
            return _result(record, "not-holder")
        record = dict(record, pr=pr)
        _replace(path, record)
        return _result(record)
    return _locked(repo, target, base_dir, step)


def release(repo, target, token, base_dir=None):
    """Delete the lock when ``token`` holds it (``ok`` with no holder left); any other lock stays."""
    def step(path, record):
        if not _is_holder(record, token):
            return _result(record, "not-holder")
        os.unlink(str(path))
        return _result()
    return _locked(repo, target, base_dir, step)
