"""End-to-end tests for git-merge-to-main against a throwaway remote."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest


def _git(cwd: Path, *args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=cwd, check=True, capture_output=True, text=True
    ).stdout.strip()


@pytest.fixture()
def work(tmp_path: Path) -> Path:
    remote = tmp_path / "remote.git"
    work = tmp_path / "work"
    subprocess.run(["git", "init", "-q", "-b", "main", "--bare", str(remote)], check=True)
    subprocess.run(["git", "init", "-q", "-b", "main", str(work)], check=True)
    _git(work, "config", "user.email", "t@t")
    _git(work, "config", "user.name", "t")
    (work / "a.txt").write_text("a\n", encoding="utf-8")
    _git(work, "add", ".")
    _git(work, "commit", "-qm", "init")
    # Deliberately not called "origin" to catch hard-coded remote names.
    _git(work, "remote", "add", "up", str(remote))
    _git(work, "push", "-qu", "up", "main")
    _git(work, "checkout", "-qb", "feat")
    (work / "b.txt").write_text("b\n", encoding="utf-8")
    _git(work, "add", ".")
    _git(work, "commit", "-qm", "feat work")
    _git(work, "push", "-qu", "up", "feat")
    return work


def _run(work: Path, answers: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "toolscripts.commands.git.merge_to_main"],
        cwd=work,
        input=answers,
        capture_output=True,
        text=True,
    )


def test_merges_pushes_and_deletes_remote_branch(work: Path) -> None:
    # ff? push main? delete local? delete remote?
    res = _run(work, "y\ny\ny\ny\n")
    assert res.returncode == 0, res.stderr
    remote = work.parent / "remote.git"
    assert _git(remote, "log", "--format=%s", "-1", "main") == "feat work"
    assert _git(remote, "branch", "--list", "feat") == ""
    assert _git(work, "branch", "--list", "feat") == ""


def test_remote_branch_kept_when_main_not_pushed(work: Path) -> None:
    # ff? yes; push main? no; delete local? yes
    res = _run(work, "y\nn\ny\n")
    remote = work.parent / "remote.git"
    assert _git(remote, "branch", "--list", "feat").strip() == "feat"
    assert "keeping up/feat" in res.stderr


def test_refuses_dirty_tree(work: Path) -> None:
    (work / "b.txt").write_text("changed\n", encoding="utf-8")
    res = _run(work, "")
    assert res.returncode == 1
    assert "uncommitted changes" in res.stderr
    assert _git(work, "branch", "--show-current") == "feat"
