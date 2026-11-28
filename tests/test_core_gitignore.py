"""core.gitignore managed blocks (ai-links / graphifycmd)."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from toolscripts.core.gitignore import replace_block, update_block

H = "# AI tools config"


def _old_ai_links(content: str, entries: list[str]) -> str:
    """The pre-refactor ai-links implementation, kept as an oracle."""
    pattern = re.compile(rf"\n*{re.escape(H)}\n(?:[^\n]*\n)*?(?=\n*(?:# |\Z))", re.MULTILINE)
    cleaned = pattern.sub("\n", content).strip("\n")
    if not entries:
        return (cleaned + "\n") if cleaned else ""
    return (cleaned + "\n\n" if cleaned else "") + "\n".join([H, *entries]) + "\n"


SAMPLES = [
    "",
    "node_modules/\n",
    f"node_modules/\n\n{H}\nCLAUDE.md\n.claude\n",
    f"{H}\nCLAUDE.md\n\n# other\nbuild/\n",
    f"a\n{H}\nx\ny\n# graphify-out\n**/graphify-out/\n",
]


@pytest.mark.parametrize("content", SAMPLES)
@pytest.mark.parametrize("entries", [[], ["CLAUDE.md", ".claude"]])
def test_matches_previous_ai_links_behavior(content: str, entries: list[str]) -> None:
    assert replace_block(content, H, entries) == _old_ai_links(content, entries)


def test_idempotent_and_keeps_other_blocks() -> None:
    once = replace_block("build/\n# other\nkeep\n", H, ["a"])
    assert replace_block(once, H, ["a"]) == once
    assert "# other\nkeep" in once


def test_drop_lines_removes_strays_anywhere() -> None:
    out = replace_block(
        "graphify-out/\nkeep\n",
        "# graphify-out",
        ["**/graphify-out/"],
        drop_lines=["graphify-out/"],
    )
    assert out == "keep\n\n# graphify-out\n**/graphify-out/\n"


def test_update_block_file(tmp_path: Path) -> None:
    p = tmp_path / ".gitignore"
    assert update_block(p, H, ["x"]) is False and not p.exists()
    p.write_text("a\n", encoding="utf-8")
    assert update_block(p, H, ["x"]) is True
    assert update_block(p, H, ["x"]) is False
    assert p.read_text(encoding="utf-8") == f"a\n\n{H}\nx\n"
