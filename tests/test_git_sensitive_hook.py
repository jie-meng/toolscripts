"""Tests for ``git-install-sensitive-hook`` (hook location + backup)."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

from toolscripts.commands.git import sensitive_hook


def _git(cwd: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-c", "user.email=t@t", "-c", "user.name=t", *args],
        cwd=cwd,
        check=check,
        capture_output=True,
        text=True,
    )


@pytest.fixture()
def repo(tmp_path: Path) -> Path:
    work = tmp_path / "work"
    subprocess.run(["git", "init", "-q", "-b", "master", str(work)], check=True)
    _git(work, "commit", "--allow-empty", "-qm", "init")
    return work


def _install(cwd: Path, monkeypatch: pytest.MonkeyPatch, *terms: str) -> None:
    monkeypatch.chdir(cwd)
    monkeypatch.setattr(sys, "argv", ["git-install-sensitive-hook", *terms])
    sensitive_hook.main()


def test_installs_from_subdir_and_backs_up_existing_hook(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    hooks = repo / ".git" / "hooks"
    hooks.mkdir(exist_ok=True)
    (hooks / "commit-msg").write_text("#!/bin/sh\n# gerrit change-id\n")
    sub = repo / "pkg" / "inner"
    sub.mkdir(parents=True)

    _install(sub, monkeypatch, "secret")

    hook = hooks / "commit-msg"
    assert "SENSITIVE_TERMS = ['secret']" in hook.read_text()
    assert os.access(hook, os.X_OK)
    backups = list(hooks.glob("commit-msg.bak-*"))
    assert len(backups) == 1 and "gerrit" in backups[0].read_text()

    _install(sub, monkeypatch, "secret")  # identical content: no second backup
    assert len(list(hooks.glob("commit-msg.bak-*"))) == 1


def test_honours_core_hookspath_and_blocks_commit(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _git(repo, "config", "core.hooksPath", ".githooks")

    _install(repo, monkeypatch, "topsecret")

    hook = repo / ".githooks" / "commit-msg"
    assert hook.is_file()
    assert not (repo / ".git" / "hooks" / "commit-msg").exists()

    (repo / "f.txt").write_text("the topsecret value\n")
    _git(repo, "add", "f.txt")
    result = _git(repo, "commit", "-qm", "leak", check=False)
    assert result.returncode != 0
    assert "topsecret" in result.stderr


def test_linked_worktree_uses_common_hooks_dir(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    wt = tmp_path / "wt"
    _git(repo, "worktree", "add", "-q", str(wt))

    _install(wt, monkeypatch, "secret")

    assert (repo / ".git" / "hooks" / "commit-msg").is_file()
