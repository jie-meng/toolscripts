"""ai-links must only ever touch symlinks it manages, never real user files."""

from __future__ import annotations

from pathlib import Path

from toolscripts.commands.ai.ai_links import _apply_selection, _gitignore_entries


def _repo(tmp_path: Path) -> Path:
    (tmp_path / "AGENTS.md").write_text("x", encoding="utf-8")
    (tmp_path / ".agents" / "skills").mkdir(parents=True)
    (tmp_path / ".agents" / "agents").mkdir(parents=True)
    return tmp_path


def test_deselect_keeps_real_dirs_and_files(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    workflows = root / ".github" / "workflows"
    workflows.mkdir(parents=True)
    (workflows / "ci.yml").write_text("on: push", encoding="utf-8")
    (root / "CLAUDE.md").write_text("hand written", encoding="utf-8")
    (root / ".claude").mkdir()
    (root / ".claude" / "settings.json").write_text("{}", encoding="utf-8")

    _apply_selection(root, selected=set())

    assert (workflows / "ci.yml").read_text(encoding="utf-8") == "on: push"
    assert (root / "CLAUDE.md").read_text(encoding="utf-8") == "hand written"
    assert (root / ".claude" / "settings.json").exists()


def test_select_does_not_replace_real_dir(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    (root / ".claude").mkdir()
    (root / ".claude" / "settings.json").write_text("{}", encoding="utf-8")

    _apply_selection(root, selected={"claude-code"})

    assert not (root / ".claude").is_symlink()
    assert (root / ".claude" / "settings.json").exists()
    assert (root / "CLAUDE.md").is_symlink()
    assert ".claude" not in _gitignore_entries(root, {"claude-code"})
    assert "CLAUDE.md" in _gitignore_entries(root, {"claude-code"})


def test_select_then_deselect_round_trip(tmp_path: Path) -> None:
    root = _repo(tmp_path)

    _apply_selection(root, selected={"claude-code"})
    assert (root / ".claude").is_symlink()
    assert (root / "CLAUDE.md").is_symlink()

    _apply_selection(root, selected=set())
    assert not (root / ".claude").exists()
    assert not (root / "CLAUDE.md").exists()
    assert (root / "AGENTS.md").exists()
    assert (root / ".agents" / "skills").is_dir()
