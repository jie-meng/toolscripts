"""``mermaid`` - friendly wrapper around the mermaid CLI (``mmdc``)."""

from __future__ import annotations

import argparse
import contextlib
import os
import sys
import uuid
from pathlib import Path

from toolscripts.core.log import add_logging_flags, configure_from_args, get_logger
from toolscripts.core.mermaid_options import (
    BACKGROUNDS,
    FORMATS,
    SCALES,
    THEMES,
    build_mmdc_command,
    pick_option,
)
from toolscripts.core.prompts import ask
from toolscripts.core.shell import CommandNotFoundError, require, run

log = get_logger(__name__)


def _pick(title: str, table: dict[str, tuple[str, str]], *, default: str | None = None) -> str:
    value = pick_option(title, table, default=default)
    if value is None:
        log.warning("cancelled")
        sys.exit(130)
    return value


def _run_mmdc(
    input_file: str,
    output_file: str,
    theme: str | None,
    background: str | None,
    scale: str | None = None,
) -> bool:
    cmd = build_mmdc_command(input_file, output_file, theme, background, scale)
    log.info("running: %s", " ".join(cmd))
    try:
        run(cmd)
    except Exception as exc:  # noqa: BLE001
        log.error("mmdc failed: %s", exc)
        return False
    log.success("output: %s", output_file)
    return True


def _interactive(input_file: str) -> bool:
    path = Path(input_file)
    if not path.exists():
        log.error("input file not found: %s", input_file)
        return False
    output_name = ask("\nOutput filename", default=path.stem, on_cancel=None)
    if output_name is None:
        sys.exit(130)
    fmt = _pick("Select output format:", FORMATS)
    output = f"{output_name}.{fmt}"
    theme = _pick("Select theme:", THEMES)
    background = _pick("Select background:", BACKGROUNDS)
    scale = _pick("Select scale (sharpness):", SCALES, default="2")
    return _run_mmdc(input_file, output, theme, background, scale)


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="mermaid",
        description="Interactive wrapper around the Mermaid CLI (`mmdc`).",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("input_file", nargs="?", help="input .mmd file")
    parser.add_argument("-o", "--output", help="output file with extension")
    parser.add_argument(
        "-t",
        "--theme",
        choices=("default", "dark", "forest", "neutral"),
        help="theme",
    )
    parser.add_argument("-b", "--background", help="background color")
    parser.add_argument(
        "-p",
        "--preview",
        action="store_true",
        help="quick preview using imgcat (then deletes the file)",
    )
    add_logging_flags(parser)
    args = parser.parse_args()
    configure_from_args(args)

    if not args.input_file:
        parser.print_help()
        sys.exit(1)

    try:
        require("mmdc")
    except CommandNotFoundError as exc:
        log.error("%s", exc)
        sys.exit(1)

    input_path = Path(args.input_file)
    if not input_path.exists():
        log.error("input file not found: %s", args.input_file)
        sys.exit(1)

    if args.preview:
        output = f"{input_path.stem}_{uuid.uuid4()}.png"
        if not _run_mmdc(args.input_file, output, "default", "white"):
            sys.exit(1)
        try:
            run(["imgcat", output])
            log.success("displayed via imgcat")
        except Exception as exc:  # noqa: BLE001
            log.warning("imgcat failed: %s. Output kept at %s", exc, output)
            return
        with contextlib.suppress(OSError):
            os.remove(output)
        return

    if args.output and args.theme and args.background:
        if not _run_mmdc(args.input_file, args.output, args.theme, args.background):
            sys.exit(1)
        return

    if not _interactive(args.input_file):
        sys.exit(1)


if __name__ == "__main__":
    main()
