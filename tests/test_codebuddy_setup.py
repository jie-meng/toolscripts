from __future__ import annotations

from pathlib import Path

import pytest

from toolscripts.commands.system import codebuddy_setup as cs


@pytest.fixture
def hook_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Path, Path]:
    bundled = tmp_path / "bundled.py"
    bundled.write_text("# bundled\n")
    hook_dir = tmp_path / "hooks"
    monkeypatch.setattr(cs, "HOOK_DIR", hook_dir)
    monkeypatch.setattr(cs, "_bundled_hook", lambda: bundled)
    return bundled, hook_dir / cs.HOOK_NAME


def test_installs_missing_hook(hook_env: tuple[Path, Path]) -> None:
    bundled, target = hook_env
    assert cs._install_hook_file(force=False) == target
    assert target.read_text() == bundled.read_text()


def test_customized_hook_kept_without_force(hook_env: tuple[Path, Path]) -> None:
    _, target = hook_env
    target.parent.mkdir(parents=True)
    target.write_text("# mine\n")
    cs._install_hook_file(force=False)
    assert target.read_text() == "# mine\n"
    assert list(target.parent.iterdir()) == [target]


def test_customized_hook_backed_up_with_force(hook_env: tuple[Path, Path]) -> None:
    bundled, target = hook_env
    target.parent.mkdir(parents=True)
    target.write_text("# mine\n")
    cs._install_hook_file(force=True)
    assert target.read_text() == bundled.read_text()
    backups = [p for p in target.parent.iterdir() if p != target]
    assert len(backups) == 1 and backups[0].read_text() == "# mine\n"
