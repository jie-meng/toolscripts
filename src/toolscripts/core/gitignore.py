"""Managed blocks in ``.gitignore``.

A command that owns some ignore rules writes them as one block that starts
with a ``# <header>`` comment line and runs until the next ``# `` comment or
the end of the file. Re-applying replaces the block in place of appending
duplicates, and everything outside the block is left alone. Used by
``ai-links`` (``# AI tools config``) and ``graphifycmd`` (``# graphify-out``).
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from pathlib import Path


def _block_re(header: str) -> re.Pattern[str]:
    return re.compile(rf"\n*{re.escape(header)}\n(?:[^\n]*\n)*?(?=\n*(?:# |\Z))", re.MULTILINE)


def replace_block(
    content: str,
    header: str,
    entries: Sequence[str],
    *,
    drop_lines: Iterable[str] = (),
) -> str:
    """Return ``content`` with the ``header`` block set to ``entries``.

    An empty ``entries`` removes the block. ``drop_lines`` are stray lines
    (stripped match) removed anywhere in the file, e.g. entries an older
    version wrote outside its block.
    """
    cleaned = _block_re(header).sub("\n", content if content.endswith("\n") else content + "\n")
    drop = set(drop_lines)
    if drop:
        cleaned = "\n".join(line for line in cleaned.splitlines() if line.strip() not in drop)
    cleaned = cleaned.strip("\n")
    if not entries:
        return (cleaned + "\n") if cleaned else ""
    block = "\n".join([header, *entries])
    return (cleaned + "\n\n" if cleaned else "") + block + "\n"


def update_block(
    path: Path,
    header: str,
    entries: Sequence[str],
    *,
    drop_lines: Iterable[str] = (),
) -> bool:
    """Apply :func:`replace_block` to the file at ``path``; True if it changed.

    A missing file is left missing (returns False) — creating a .gitignore is
    the caller's decision.
    """
    if not path.exists():
        return False
    content = path.read_text(encoding="utf-8")
    new = replace_block(content, header, entries, drop_lines=drop_lines)
    if new == content:
        return False
    path.write_text(new, encoding="utf-8")
    return True
