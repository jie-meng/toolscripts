"""Tests for core.files safe-replacement helpers."""

from __future__ import annotations

from pathlib import Path

from toolscripts.core.files import write_if_changed, write_with_backup


def _backups(p: Path) -> list[Path]:
    return sorted(p.parent.glob(f"{p.name}.bak-*"))


def test_write_creates_new_file(tmp_path: Path) -> None:
    p = tmp_path / "sub" / "f.md"
    assert write_with_backup(p, "hello") is True
    assert p.read_text(encoding="utf-8") == "hello"
    assert _backups(p) == []


def test_write_identical_is_noop(tmp_path: Path) -> None:
    p = tmp_path / "f.md"
    p.write_text("hello", encoding="utf-8")
    assert write_with_backup(p, "hello") is False
    assert _backups(p) == []


def test_write_different_backs_up(tmp_path: Path) -> None:
    p = tmp_path / "f.md"
    p.write_text("mine", encoding="utf-8")
    write_with_backup(p, "bundled")
    assert p.read_text(encoding="utf-8") == "bundled"
    (bak,) = _backups(p)
    assert bak.read_text(encoding="utf-8") == "mine"


def test_backup_names_do_not_collide(tmp_path: Path) -> None:
    p = tmp_path / "f.md"
    for content in ("a", "b", "c"):
        p.write_text(content, encoding="utf-8")
        write_with_backup(p, "bundled")
    assert sorted(b.read_text(encoding="utf-8") for b in _backups(p)) == ["a", "b", "c"]


def test_write_if_changed_overwrites_without_backup(tmp_path: Path) -> None:
    p = tmp_path / "sub" / "f.md"
    assert write_if_changed(p, "v1") is True
    assert write_if_changed(p, "v1") is False
    assert write_if_changed(p, "v2") is True
    assert p.read_text(encoding="utf-8") == "v2"
    assert _backups(p) == []


def test_write_if_changed_replaces_symlink_not_target(tmp_path: Path) -> None:
    target = tmp_path / "dotfiles.md"
    target.write_text("v1", encoding="utf-8")
    link = tmp_path / "f.md"
    link.symlink_to(target)
    assert write_if_changed(link, "v1") is True
    assert not link.is_symlink()
    assert target.read_text(encoding="utf-8") == "v1"
