"""android-rename-project must move only the package dir, never its siblings."""

from __future__ import annotations

from pathlib import Path

from toolscripts.commands.android.rename_project import (
    _walk,
    apply_text_edits,
    move_package_dir,
    plan_dir_moves,
    plan_text_edits,
)


def _write(p: Path, text: str) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")


def _rename(root: Path, old: str, new: str) -> bool:
    files, dirs = _walk(root)
    apply_text_edits(plan_text_edits(files, old, new), old, new)
    return all(move_package_dir(d, old, new) for d in plan_dir_moves(dirs, old))


def test_sibling_packages_survive(tmp_path: Path) -> None:
    java = tmp_path / "app" / "src" / "main" / "java"
    _write(java / "com/example/app/Main.kt", "package com.example.app\n")
    _write(java / "com/other/lib/Util.kt", "package com.other.lib\n")
    _write(java / "com/example/shared/S.kt", "package com.example.shared\n")

    assert _rename(tmp_path, "com.example.app", "org.acme.app")

    assert (java / "org/acme/app/Main.kt").read_text() == "package org.acme.app\n"
    assert (java / "com/other/lib/Util.kt").exists()
    assert (java / "com/example/shared/S.kt").exists()
    assert not (java / "com/example/app").exists()


def test_empty_old_parents_removed(tmp_path: Path) -> None:
    java = tmp_path / "java"
    _write(java / "com/example/app/Main.kt", "package com.example.app\n")
    assert _rename(tmp_path, "com.example.app", "org.acme.app")
    assert not (java / "com").exists()


def test_new_nested_inside_old(tmp_path: Path) -> None:
    java = tmp_path / "java"
    _write(java / "com/example/Main.kt", "package com.example\n")
    assert _rename(tmp_path, "com.example", "com.example.app")
    assert (java / "com/example/app/Main.kt").read_text() == "package com.example.app\n"


def test_merge_into_existing_dir_and_refuse_clash(tmp_path: Path) -> None:
    java = tmp_path / "java"
    _write(java / "com/example/app/A.kt", "x")
    _write(java / "com/example/B.kt", "y")
    assert _rename(tmp_path, "com.example.app", "com.example")
    assert (java / "com/example/A.kt").exists() and (java / "com/example/B.kt").exists()

    _write(java / "org/a/C.kt", "1")
    _write(java / "org/b/C.kt", "2")
    files, dirs = _walk(tmp_path)
    (src,) = plan_dir_moves(dirs, "org.a")
    assert not move_package_dir(src, "org.a", "org.b")
    assert (java / "org/a/C.kt").read_text() == "1"
    assert (java / "org/b/C.kt").read_text() == "2"


def test_component_matching_and_skips(tmp_path: Path) -> None:
    _write(tmp_path / "xcom/example/F.kt", "x")
    _write(tmp_path / ".github/workflows/ci.yml", "com.example.app")
    _write(tmp_path / ".git/config", "com.example.app")
    files, dirs = _walk(tmp_path)
    assert plan_dir_moves(dirs, "com.example") == []
    edited = plan_text_edits(files, "com.example.app", "org.acme")
    assert tmp_path / ".github/workflows/ci.yml" in edited
    assert tmp_path / ".git/config" not in edited
