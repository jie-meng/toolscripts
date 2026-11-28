"""``android-rename-project`` - rename an Android project's package across files and directories."""

from __future__ import annotations

import argparse
import os
import shutil
import sys
from pathlib import Path

from toolscripts.core.log import add_logging_flags, configure_from_args, get_logger
from toolscripts.core.prompts import ask, yes_no

log = get_logger(__name__)

_SKIP_DIRS = {".git", ".gradle"}


def _is_binary(path: Path) -> bool:
    try:
        from binaryornot.check import is_binary  # type: ignore[import-not-found]
    except ImportError:
        with path.open("rb") as fh:
            chunk = fh.read(8192)
        return b"\x00" in chunk
    return is_binary(str(path))


def _walk(root: Path) -> tuple[list[Path], list[Path]]:
    """Return ``(files, dirs)`` under ``root``, skipping VCS / Gradle cache dirs."""
    files: list[Path] = []
    dirs: list[Path] = []
    for current_root, dnames, fnames in os.walk(root):
        dnames[:] = [d for d in dnames if d not in _SKIP_DIRS]
        base = Path(current_root)
        dirs.extend(base / d for d in dnames)
        files.extend(base / f for f in fnames)
    return files, dirs


def plan_text_edits(files: list[Path], old_package: str, new_package: str) -> list[Path]:
    """Files whose text mentions the old package (dotted or as a path)."""
    old_path = old_package.replace(".", "/")
    out: list[Path] = []
    for f in files:
        try:
            if _is_binary(f):
                continue
            text = f.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        if old_package in text or old_path in text:
            out.append(f)
    return out


def plan_dir_moves(dirs: list[Path], old_package: str) -> list[Path]:
    """Directories whose trailing path components spell the old package.

    Matching is on whole components, so ``xcom/example`` never matches
    ``com.example``.
    """
    old_parts = tuple(old_package.split("."))
    n = len(old_parts)
    return [d for d in dirs if d.parts[-n:] == old_parts]


def apply_text_edits(files: list[Path], old_package: str, new_package: str) -> None:
    old_path = old_package.replace(".", "/")
    new_path = new_package.replace(".", "/")
    for f in files:
        try:
            text = f.read_text(encoding="utf-8")
            f.write_text(
                text.replace(old_package, new_package).replace(old_path, new_path),
                encoding="utf-8",
            )
        except (OSError, UnicodeDecodeError) as exc:
            log.warning("could not update %s: %s", f, exc)


def _prune_empty(start: Path, stop: Path) -> None:
    cur = start
    while cur != stop and cur.is_dir() and not any(cur.iterdir()):
        cur.rmdir()
        cur = cur.parent


def move_package_dir(src: Path, old_package: str, new_package: str) -> bool:
    """Move ``.../<old as path>`` to ``.../<new as path>``.

    Only ``src`` itself moves; sibling packages under shared parents (e.g.
    other ``com/*`` packages) are left in place, and old parent dirs are
    removed only once they are empty. Works when the new package is nested
    inside the old one (``com.example`` → ``com.example.app``).
    """
    old_parts = old_package.split(".")
    base = src.parents[len(old_parts) - 1]
    dst = base.joinpath(*new_package.split("."))
    tmp = base / f".rename-{os.getpid()}-{src.name}"
    shutil.move(str(src), str(tmp))
    _prune_empty(src.parent, base)
    if dst.exists():
        # Merge into an existing package dir, but never overwrite anything.
        clashes = [c.name for c in tmp.iterdir() if (dst / c.name).exists()]
        if clashes:
            log.error("cannot move %s into %s: %s already exist", src, dst, ", ".join(clashes))
            src.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(tmp), str(src))
            return False
        for child in tmp.iterdir():
            shutil.move(str(child), str(dst / child.name))
        tmp.rmdir()
        return True
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(tmp), str(dst))
    return True


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="android-rename-project",
        description="Replace an Android package name everywhere (text and directory tree).",
    )
    parser.add_argument("--old-package", help="old package name (prompted if omitted)")
    parser.add_argument("--new-package", help="new package name (prompted if omitted)")
    parser.add_argument(
        "-n", "--dry-run", action="store_true", help="show what would change and exit"
    )
    parser.add_argument("-y", "--yes", action="store_true", help="skip the confirmation prompt")
    add_logging_flags(parser)
    args = parser.parse_args()
    configure_from_args(args)

    old_package = args.old_package or ask("old package")
    new_package = args.new_package or ask("new package")
    if not old_package or not new_package:
        log.error("both old-package and new-package are required")
        sys.exit(1)
    if old_package == new_package:
        log.error("old and new package are the same")
        sys.exit(1)

    cwd = Path.cwd()
    files, dirs = _walk(cwd)
    log.info("scanning %d files", len(files))
    edits = plan_text_edits(files, old_package, new_package)
    moves = plan_dir_moves(dirs, old_package)

    for f in edits:
        print(f"edit  {f.relative_to(cwd)}")
    for d in moves:
        new_rel = d.parents[old_package.count(".")].joinpath(*new_package.split("."))
        print(f"move  {d.relative_to(cwd)} -> {new_rel.relative_to(cwd)}")
    if not edits and not moves:
        log.warning("nothing mentions %s under %s", old_package, cwd)
        return
    if args.dry_run:
        log.info("dry run: %d file edit(s), %d dir move(s)", len(edits), len(moves))
        return
    if not args.yes and not yes_no(
        f"apply {len(edits)} file edit(s) and {len(moves)} dir move(s)?", default=True
    ):
        log.warning("cancelled")
        return

    apply_text_edits(edits, old_package, new_package)
    failed = [d for d in moves if not move_package_dir(d, old_package, new_package)]
    if failed:
        sys.exit(1)
    log.success("done")


if __name__ == "__main__":
    main()
