"""Safe file-replacement helpers.

Commands that install files into user-owned locations (global AI
instruction files, git hooks, editor configs, ...) must never silently
destroy content the user wrote. These helpers make the safe path the easy
one: identical content is a no-op, anything else is backed up first.
"""

from __future__ import annotations

import time
from pathlib import Path

from toolscripts.core.log import get_logger

log = get_logger(__name__)


def backup_path(path: Path) -> Path:
    """Return a non-existing sibling path like ``name.bak-20261128-153000``."""
    stamp = time.strftime("%Y%m%d-%H%M%S")
    candidate = path.with_name(f"{path.name}.bak-{stamp}")
    n = 1
    while candidate.exists() or candidate.is_symlink():
        candidate = path.with_name(f"{path.name}.bak-{stamp}-{n}")
        n += 1
    return candidate


def move_to_backup(path: Path) -> Path:
    """Rename ``path`` to a timestamped backup next to it and return the new path."""
    dest = backup_path(path)
    path.rename(dest)
    log.warning("backed up %s -> %s", path, dest.name)
    return dest


def same_content(path: Path, data: bytes) -> bool:
    """True if ``path`` is a regular file whose bytes equal ``data``."""
    try:
        return path.is_file() and path.read_bytes() == data
    except OSError:
        return False


def write_with_backup(path: Path, data: bytes | str, *, encoding: str = "utf-8") -> bool:
    """Write ``data`` to ``path``, backing up any different existing content.

    Returns ``True`` if the file was written, ``False`` if it already held
    exactly ``data`` (no-op).
    """
    raw = data.encode(encoding) if isinstance(data, str) else data
    if same_content(path, raw):
        return False
    if path.exists() or path.is_symlink():
        move_to_backup(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(raw)
    return True


def remove_if_matches(path: Path, data: bytes | str, *, encoding: str = "utf-8") -> bool:
    """Remove ``path`` if it holds exactly ``data``; otherwise back it up.

    Used by "uninstall" flows: a file we installed verbatim is deleted, but a
    file the user has edited (or never came from us) is moved aside rather
    than lost. Returns ``True`` if anything was removed or moved.
    """
    if not (path.exists() or path.is_symlink()):
        return False
    raw = data.encode(encoding) if isinstance(data, str) else data
    if same_content(path, raw):
        path.unlink()
    else:
        move_to_backup(path)
    return True
