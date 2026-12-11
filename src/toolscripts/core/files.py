"""File-replacement helpers.

``write_with_backup`` is for files the user may have hand-edited (git hooks,
editor configs, ...): identical content is a no-op, anything else is backed
up first. ``write_if_changed`` is for files a command fully owns and simply
overwrites.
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


def write_if_changed(path: Path, data: bytes | str, *, encoding: str = "utf-8") -> bool:
    """Overwrite ``path`` with ``data`` unless it already holds exactly that.

    A symlink at ``path`` is replaced by a regular file rather than written
    through, so the link's target is never modified. Returns ``True`` if the
    file was written.
    """
    raw = data.encode(encoding) if isinstance(data, str) else data
    if same_content(path, raw) and not path.is_symlink():
        return False
    if path.is_symlink():
        path.unlink()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(raw)
    return True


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
