"""Tests for ``git-quick-commit`` staged-file parsing and suggestions."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from toolscripts.commands.git import quick_commit as qc


def _git(cwd: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-c", "user.email=t@t", "-c", "user.name=t", *args],
        cwd=cwd,
        check=True,
        capture_output=True,
    )


def test_staged_info_keeps_unicode_and_space_paths(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = tmp_path / "r"
    subprocess.run(["git", "init", "-q", "-b", "master", str(repo)], check=True)
    (repo / "old name.txt").write_text("x\n" * 20)
    _git(repo, "add", ".")
    _git(repo, "commit", "-qm", "init")
    (repo / "docs").mkdir()
    _git(repo, "mv", "old name.txt", "docs/中文 文档.txt")
    (repo / "新文件.py").write_text("print(1)\n")
    _git(repo, "add", ".")

    monkeypatch.chdir(repo)
    files, shortstat = qc._get_staged_info()

    assert sorted(files) == [("A", "新文件.py"), ("R", "docs/中文 文档.txt")]
    assert "changed" in shortstat


def test_detached_head_gets_no_branch_hint() -> None:
    files = [("M", "src/pkg/mod.py")]
    suggestions = qc.generate_suggestions("", qc._classify_staged(files), files)
    assert suggestions
    assert not any("detached" in s for s in suggestions)
    assert not any(s.startswith("feat") for s in suggestions)
