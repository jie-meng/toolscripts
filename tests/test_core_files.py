"""Tests for core.files safe-replacement helpers."""

from __future__ import annotations

from pathlib import Path

from toolscripts.core.files import remove_if_matches, write_with_backup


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


def test_remove_if_matches(tmp_path: Path) -> None:
    p = tmp_path / "f.md"
    p.write_text("bundled", encoding="utf-8")
    assert remove_if_matches(p, "bundled") is True
    assert not p.exists()
    assert _backups(p) == []


def test_remove_if_differs_backs_up(tmp_path: Path) -> None:
    p = tmp_path / "f.md"
    p.write_text("edited", encoding="utf-8")
    assert remove_if_matches(p, "bundled") is True
    assert not p.exists()
    (bak,) = _backups(p)
    assert bak.read_text(encoding="utf-8") == "edited"


def test_remove_missing_is_noop(tmp_path: Path) -> None:
    assert remove_if_matches(tmp_path / "nope", "x") is False
