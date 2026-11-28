"""Tests for ``git-copy-diff`` handlers (no curses / clipboard involved)."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from toolscripts.commands.git import copy_diff as cd


def _git(cwd: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-c", "user.email=t@t", "-c", "user.name=t", *args],
        cwd=cwd,
        check=True,
        capture_output=True,
    )


@pytest.fixture()
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    work = tmp_path / "work"
    subprocess.run(["git", "init", "-q", "-b", "master", str(work)], check=True)
    for i in range(5):
        (work / "f.txt").write_text(f"v{i}\n")
        _git(work, "add", "f.txt")
        _git(work, "commit", "-qm", f"c{i}")
    monkeypatch.chdir(work)
    return work


def test_recent_commits_respects_count(repo: Path) -> None:
    commits = cd._recent_commits(3)
    assert [s for _, s in commits] == ["c4", "c3", "c2"]


def test_multi_commit_diff_uses_every_pick(repo: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cd, "select_many", lambda title, items: [2, 0])
    diff, info = cd._multi_commit_diff(5)
    assert "+v4" in diff and "+v2" in diff and "+v3" not in diff
    assert diff.index("+v4") < diff.index("+v2")  # newest first


def test_single_commit_diff_and_cancel(repo: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cd, "select_one", lambda title, items: 1)
    diff, _ = cd._single_commit_diff(5)
    assert "+v3" in diff and "+v4" not in diff
    monkeypatch.setattr(cd, "select_one", lambda title, items: None)
    assert cd._single_commit_diff(5) is None


def test_branch_diff_defaults_to_detected_base(repo: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _git(repo, "checkout", "-qb", "feat/x")
    (repo / "f.txt").write_text("feature\n")
    _git(repo, "commit", "-qam", "feat")
    monkeypatch.setattr(cd, "ask", lambda q, default=None: default)
    diff, info = cd._branch_diff(5)
    assert "+feature" in diff
    assert "'master'" in info["success_msg"]


def test_branch_diff_bad_base_is_an_error(repo: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cd, "ask", lambda q, default=None: "no-such-ref")
    with pytest.raises(subprocess.CalledProcessError):
        cd._branch_diff(5)


def test_outside_repo_exits(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    with pytest.raises(SystemExit):
        cd._staged_diff(5)
