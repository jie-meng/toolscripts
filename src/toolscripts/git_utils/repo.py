"""Common git operations used by ``git-*`` commands."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from toolscripts.core.log import get_logger
from toolscripts.core.shell import CommandNotFoundError, capture, require

log = get_logger(__name__)


def is_git_repo(path: str | Path = ".") -> bool:
    """Return True if ``path`` is inside a git working tree.

    ``--is-inside-work-tree`` exits 0 but prints ``false`` inside ``.git/``,
    so the output has to be checked, not just the exit status.
    """
    try:
        out = capture(
            ["git", "-C", str(path), "rev-parse", "--is-inside-work-tree"],
            check=True,
        )
    except (subprocess.CalledProcessError, FileNotFoundError):
        return False
    return out == "true"


def require_git_repo(path: str | Path = ".") -> None:
    """Exit 1 with a clear error unless git is installed and ``path`` is in a work tree."""
    try:
        require("git")
    except CommandNotFoundError as exc:
        log.error("%s", exc)
        sys.exit(1)
    if not is_git_repo(path):
        log.error("not inside a git repository")
        sys.exit(1)


def repo_root(path: str | Path = ".") -> str:
    """Return the absolute path of the repo root containing ``path``."""
    return capture(["git", "-C", str(path), "rev-parse", "--show-toplevel"])


def current_branch(path: str | Path = ".") -> str:
    """Return the current branch name (or empty for detached HEAD)."""
    return capture(["git", "-C", str(path), "branch", "--show-current"])


def get_diff(
    *,
    staged: bool = False,
    against: str | None = None,
    path: str | Path = ".",
) -> str:
    """Return ``git diff`` output.

    Args:
        staged:  use ``--cached`` (only staged changes).
        against: compare against the given ref (e.g. ``main``).
        path:    repo path.
    """
    cmd = ["git", "-C", str(path), "diff"]
    if staged:
        cmd.append("--cached")
    if against:
        cmd.append(against)
    return capture(cmd, strip=False)


def config_get(key: str, *, path: str | Path = ".") -> str:
    """Return ``git config <key>`` as seen from ``path``, or ``""`` when unset."""
    return capture(["git", "-C", str(path), "config", key], check=False)


def git_path(name: str, *, path: str | Path = ".") -> Path:
    """Resolve ``git rev-parse --git-path <name>`` to an absolute path.

    Unlike joining onto ``.git/`` by hand this honours ``core.hooksPath``,
    linked worktrees (hooks live in the common dir) and subdirectories.
    """
    out = capture(["git", "-C", str(path), "rev-parse", "--git-path", name])
    return (Path(path).resolve() / out).resolve()


def _ref_exists(ref: str, path: str | Path) -> bool:
    out = capture(
        ["git", "-C", str(path), "rev-parse", "--verify", "--quiet", ref],
        check=False,
    )
    return bool(out)


def _pick_remote(path: str | Path, remote: str | None) -> str | None:
    remotes = capture(["git", "-C", str(path), "remote"], check=False).splitlines()
    if remote:
        return remote if remote in remotes else None
    if "origin" in remotes:
        return "origin"
    return remotes[0] if len(remotes) == 1 else None


def default_branch(path: str | Path = ".", *, remote: str | None = None) -> str | None:
    """Return the name of the repo's default branch (e.g. ``"main"``), or None.

    Prefers what the remote says (``refs/remotes/<remote>/HEAD``, set by
    ``git clone`` / ``git remote set-head``), then falls back to ``main`` /
    ``master`` existing locally or on the remote. ``remote`` defaults to
    ``origin`` (or the only remote, if there is exactly one).
    """
    name = _pick_remote(path, remote)
    if name:
        head = capture(
            [
                "git",
                "-C",
                str(path),
                "symbolic-ref",
                "--quiet",
                "--short",
                f"refs/remotes/{name}/HEAD",
            ],
            check=False,
        )
        if head.startswith(f"{name}/"):
            return head[len(name) + 1 :]
    for candidate in ("main", "master"):
        if _ref_exists(f"refs/heads/{candidate}", path):
            return candidate
        if name and _ref_exists(f"refs/remotes/{name}/{candidate}", path):
            return candidate
    return None


def default_base_ref(path: str | Path = ".", *, remote: str | None = None) -> str | None:
    """Ref to compare a topic branch against: ``<remote>/<default>`` when that
    remote-tracking ref exists (it's what will be merged into), else the local
    default branch. None when no default branch can be found.
    """
    branch = default_branch(path, remote=remote)
    if not branch:
        return None
    name = _pick_remote(path, remote)
    if name and _ref_exists(f"refs/remotes/{name}/{branch}", path):
        return f"{name}/{branch}"
    return branch
