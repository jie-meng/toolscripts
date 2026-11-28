"""``mov-to-mp4`` - convert a MOV file to MP4 with selectable quality."""

from __future__ import annotations

import argparse
import sys

from toolscripts.core.ffmpeg import (
    QUALITY_CHOICES,
    encode_h264,
    prompt_quality,
    require_input_file,
)
from toolscripts.core.log import add_logging_flags, configure_from_args, get_logger

log = get_logger(__name__)


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="mov-to-mp4",
        description="Convert a .mov file to .mp4 (libx264) with selectable quality.",
    )
    parser.add_argument("input", help="path to the .mov file")
    parser.add_argument(
        "quality",
        nargs="?",
        choices=QUALITY_CHOICES,
        help="quality preset (will prompt if omitted)",
    )
    add_logging_flags(parser)
    args = parser.parse_args()
    configure_from_args(args)

    input_path = require_input_file(args.input, suffix=".mov")

    quality = args.quality or prompt_quality()
    output = input_path.with_suffix(".mp4")
    if not encode_h264(input_path, output, quality=quality):
        sys.exit(1)
    log.success("output: %s", output)


if __name__ == "__main__":
    main()
