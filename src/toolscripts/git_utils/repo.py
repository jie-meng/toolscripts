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
