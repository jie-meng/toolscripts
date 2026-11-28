"""``git-make-patches`` - run git format-patch on the last N commits and zip the result."""

from __future__ import annotations

import argparse
import sys
import tempfile
import zipfile
from pathlib import Path

from toolscripts.core.log import add_logging_flags, configure_from_args, get_logger
from toolscripts.core.prompts import ask
from toolscripts.core.shell import run
from toolscripts.git_utils import require_git_repo

log = get_logger(__name__)


def make_patch_zip(count: int, output: Path, *, cwd: Path | None = None) -> int:
    """Write the last ``count`` commits as patches into ``output``; return how many.

    Patches are generated in a private temp dir, so ``*.patch`` files the
    user already has in the working directory are never touched.
    """
    with tempfile.TemporaryDirectory(prefix="git-make-patches-") as tmp:
        run(
            ["git", "format-patch", f"-{count}", "-o", tmp],
            cwd=str(cwd) if cwd else None,
        )
        patches = sorted(Path(tmp).glob("*.patch"))
        if not patches:
            return 0
        with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for p in patches:
                zf.write(p, arcname=p.name)
        return len(patches)


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="git-make-patches",
        description="Generate git patches for the last N commits and zip them as patches.zip.",
    )
    parser.add_argument(
        "-n",
        "--count",
        type=int,
        default=None,
        help="number of commits to patch (prompted if omitted)",
    )
    parser.add_argument(
        "-o", "--output", default="patches.zip", help="output zip file (default: patches.zip)"
    )
    add_logging_flags(parser)
    args = parser.parse_args()
    configure_from_args(args)

    require_git_repo()

    count = args.count
    if count is None:
        raw = ask("How many commits to patch")
        if not raw:
            log.error("count required")
            sys.exit(1)
        try:
            count = int(raw)
        except ValueError:
            log.error("not a valid integer: %r", raw)
            sys.exit(1)
    if count < 1:
        log.error("count must be >= 1")
        sys.exit(1)

    output = Path(args.output).resolve()
    log.info("running: git format-patch -%d", count)
    n = make_patch_zip(count, output)
    if not n:
        log.warning("no patches generated")
        return
    log.success("created %s with %d patches", args.output, n)


if __name__ == "__main__":
    main()
