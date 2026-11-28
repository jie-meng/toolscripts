"""Tests for shared git plumbing in ``git_utils.repo``."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from toolscripts.git_utils import config_get, default_base_ref, default_branch, git_path


def _git(cwd: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-c", "user.email=t@t", "-c", "user.name=t", *args],
        cwd=cwd,
        check=True,
        capture_output=True,
    )


@pytest.fixture()
def repo(tmp_path: Path) -> Path:
    work = tmp_path / "work"
    subprocess.run(["git", "init", "-q", "-b", "master", str(work)], check=True)
    _git(work, "commit", "--allow-empty", "-qm", "init")
    return work


def test_config_get(repo: Path) -> None:
    assert config_get("user.nonexistent-key", path=repo) == ""
    _git(repo, "config", "user.name", "Someone")
    assert config_get("user.name", path=repo) == "Someone"


def test_git_path_hooks_from_subdir_and_hookspath(repo: Path) -> None:
    sub = repo / "a" / "b"
    sub.mkdir(parents=True)
    assert git_path("hooks", path=sub) == (repo / ".git" / "hooks").resolve()
    _git(repo, "config", "core.hooksPath", ".githooks")
    assert git_path("hooks", path=repo) == (repo / ".githooks").resolve()


def test_git_path_hooks_in_linked_worktree(repo: Path, tmp_path: Path) -> None:
    wt = tmp_path / "wt"
    _git(repo, "worktree", "add", "-q", str(wt))
    # hooks are shared via the common dir, not the per-worktree gitdir
    assert git_path("hooks", path=wt) == (repo / ".git" / "hooks").resolve()


def test_default_branch_local_fallback(repo: Path) -> None:
    assert default_branch(repo) == "master"
    assert default_base_ref(repo) == "master"


def test_default_branch_prefers_remote_head(repo: Path, tmp_path: Path) -> None:
    remote = tmp_path / "remote.git"
    subprocess.run(["git", "init", "-q", "-b", "trunk", "--bare", str(remote)], check=True)
    _git(repo, "remote", "add", "origin", str(remote))
    _git(repo, "push", "-q", "origin", "master:trunk")
    _git(repo, "fetch", "-q", "origin")
    _git(repo, "remote", "set-head", "origin", "trunk")
    assert default_branch(repo) == "trunk"
    assert default_base_ref(repo) == "origin/trunk"


def test_default_branch_none(tmp_path: Path) -> None:
    work = tmp_path / "x"
    subprocess.run(["git", "init", "-q", "-b", "dev", str(work)], check=True)
    _git(work, "commit", "--allow-empty", "-qm", "init")
    assert default_branch(work) is None
    assert default_base_ref(work) is None
