"""``git-apply-patches`` - extract patches.zip and apply its patches via git am.

The archive is extracted into a private temp dir (only its ``*.patch``
members), so unrelated ``*.patch`` files in the working directory are never
touched. All patches go to a single ``git am`` call: on a conflict git stops
with the series in progress, and the user resolves it with the usual
``git am --continue`` / ``--skip`` / ``--abort``. The zip is deleted only
after every patch applied cleanly.
"""

from __future__ import annotations

import argparse
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path, PurePosixPath

from toolscripts.core.log import add_logging_flags, configure_from_args, get_logger
from toolscripts.core.shell import run
from toolscripts.git_utils import require_git_repo

log = get_logger(__name__)


def extract_patches(archive: Path, dest: Path) -> list[Path]:
    """Extract the ``*.patch`` members of ``archive`` into ``dest`` (flattened, sorted)."""
    out: list[Path] = []
    with zipfile.ZipFile(archive) as zf:
        for info in zf.infolist():
            name = PurePosixPath(info.filename).name
            if info.is_dir() or not name.endswith(".patch"):
                continue
            target = dest / name
            target.write_bytes(zf.read(info))
            out.append(target)
    return sorted(out)


def apply_patches(patches: list[Path], *, cwd: Path | None = None) -> bool:
    """Apply ``patches`` as one ``git am`` series. Returns True on success."""
    try:
        run(["git", "am", *map(str, patches)], cwd=str(cwd) if cwd else None)
    except subprocess.CalledProcessError:
        return False
    return True


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="git-apply-patches",
        description="Unzip patches.zip and apply each .patch with git am.",
    )
    parser.add_argument(
        "-i", "--input", default="patches.zip", help="patch zip file (default: patches.zip)"
    )
    add_logging_flags(parser)
    args = parser.parse_args()
    configure_from_args(args)

    archive = Path(args.input)
    if not archive.is_file():
        log.error("zip not found: %s", archive)
        sys.exit(1)
    require_git_repo()

    with tempfile.TemporaryDirectory(prefix="git-apply-patches-") as tmp:
        patches = extract_patches(archive, Path(tmp))
        if not patches:
            log.warning("no patches found in archive")
            return
        log.info("applying %d patch(es): %s", len(patches), ", ".join(p.name for p in patches))
        ok = apply_patches(patches)

    if not ok:
        log.error(
            "git am stopped on a conflict; %s was kept. Resolve, then run "
            "`git am --continue` (or `--skip` / `--abort`).",
            archive,
        )
        sys.exit(1)

    archive.unlink(missing_ok=True)
    log.success("applied %d patches", len(patches))


if __name__ == "__main__":
    main()
