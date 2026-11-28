"""git-make-patches / git-apply-patches must never touch unrelated *.patch files."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from toolscripts.commands.git.apply_patches import apply_patches, extract_patches
from toolscripts.commands.git.make_patches import make_patch_zip
from toolscripts.git_utils import is_git_repo


def _git(cwd: Path, *args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=cwd, check=True, capture_output=True, text=True
    ).stdout.strip()


def _init(path: Path) -> Path:
    subprocess.run(["git", "init", "-q", "-b", "master", str(path)], check=True)
    _git(path, "config", "user.email", "t@t")
    _git(path, "config", "user.name", "t")
    (path / "a.txt").write_text("base\n", encoding="utf-8")
    _git(path, "add", ".")
    _git(path, "commit", "-qm", "base")
    return path


@pytest.fixture()
def src(tmp_path: Path) -> Path:
    repo = _init(tmp_path / "src")
    for i in (1, 2):
        (repo / f"f{i}.txt").write_text(f"{i}\n", encoding="utf-8")
        _git(repo, "add", ".")
        _git(repo, "commit", "-qm", f"c{i}")
    return repo


def test_make_patch_zip_leaves_existing_patches(src: Path, tmp_path: Path) -> None:
    mine = src / "mine.patch"
    mine.write_text("keep me", encoding="utf-8")
    out = tmp_path / "p.zip"

    assert make_patch_zip(2, out, cwd=src) == 2
    assert mine.read_text(encoding="utf-8") == "keep me"
    assert list(src.glob("0*.patch")) == []


def test_round_trip_applies_series(src: Path, tmp_path: Path) -> None:
    out = tmp_path / "p.zip"
    make_patch_zip(2, out, cwd=src)

    dst = tmp_path / "dst"
    subprocess.run(["git", "clone", "-q", str(src), str(dst)], check=True)
    _git(dst, "config", "user.email", "t@t")
    _git(dst, "config", "user.name", "t")
    _git(dst, "reset", "-q", "--hard", "HEAD~2")
    unrelated = dst / "unrelated.patch"
    unrelated.write_text("not mine", encoding="utf-8")

    extract_dir = tmp_path / "x"
    extract_dir.mkdir()
    patches = extract_patches(out, extract_dir)
    assert [p.name[:4] for p in patches] == ["0001", "0002"]
    assert apply_patches(patches, cwd=dst)
    assert _git(dst, "log", "--format=%s", "-2").splitlines() == ["c2", "c1"]
    assert unrelated.read_text(encoding="utf-8") == "not mine"


def test_is_git_repo_false_inside_dot_git(src: Path) -> None:
    assert is_git_repo(src)
    assert not is_git_repo(src / ".git")
