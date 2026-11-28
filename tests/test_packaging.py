"""Keep the public command surface consistent across pyproject, code and READMEs."""

from __future__ import annotations

import importlib
import re
import sys
from pathlib import Path

import pytest

if sys.version_info >= (3, 11):
    import tomllib
else:  # pragma: no cover
    tomllib = pytest.importorskip("tomli")

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS: dict[str, str] = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))[
    "project"
]["scripts"]


@pytest.mark.parametrize("name", sorted(SCRIPTS))
def test_entry_point_importable(name: str) -> None:
    module, func = SCRIPTS[name].split(":")
    assert callable(getattr(importlib.import_module(module), func))


@pytest.mark.parametrize("name", sorted(SCRIPTS))
def test_prog_matches_entry_point(name: str) -> None:
    """``--help`` must show the name users actually type."""
    module = SCRIPTS[name].split(":")[0]
    src = (ROOT / "src" / Path(*module.split("."))).with_suffix(".py").read_text(encoding="utf-8")
    progs = set(re.findall(r'\bprog\s*=\s*"([^"]+)"', src)) | set(
        re.findall(r"\bConversion\(\s*\"([^\"]+)\"", src)
    )
    assert name in progs, f"{module} declares prog {sorted(progs)}, entry point is {name!r}"


@pytest.mark.parametrize("readme", ["README.md", "README.zh-CN.md"])
def test_readme_lists_every_command(readme: str) -> None:
    text = (ROOT / readme).read_text(encoding="utf-8")
    missing = [n for n in SCRIPTS if f"`{n}`" not in text]
    assert not missing, f"{readme} is missing: {missing}"
