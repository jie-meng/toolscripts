"""``android-log`` - interactive curses-based logcat viewer for Android devices.

Provides a real-time log stream with log level filtering, text filtering,
search highlighting, and one-key copy/clear operations. The viewer itself
(layout and keybindings) lives in ``toolscripts.core.log_viewer``; this
module only picks the device and builds the ``adb logcat`` command.

Levels: ``v`` Verbose · ``d`` Debug · ``i`` Info · ``w`` Warn · ``e`` Error ·
``f`` Fatal. The ``f`` filter matches the tag or the message.

Requires ``adb`` on PATH.
"""

from __future__ import annotations

import argparse
from collections.abc import Iterable

from toolscripts.adb.devices import get_device_model, select_device
from toolscripts.adb.logcat import LogEntry, parse_logcat_line
from toolscripts.core.log import add_logging_flags, configure_from_args, get_logger
from toolscripts.core.log_viewer import (
    BLUE,
    CYAN,
    GREEN,
    MAGENTA,
    RED,
    YELLOW,
    LevelSpec,
    LogViewer,
    ViewerSpec,
)
from toolscripts.core.shell import require

log = get_logger(__name__)

LEVELS = [
    LevelSpec("Verbose", "v", CYAN),
    LevelSpec("Debug", "d", BLUE),
    LevelSpec("Info", "i", GREEN),
    LevelSpec("Warn", "w", YELLOW),
    LevelSpec("Error", "e", RED),
    LevelSpec("Fatal", "f", MAGENTA),
]


def make_viewer(
    serial: str,
    model: str,
    *,
    max_logs: int = 50_000,
    lines: Iterable[str] | None = None,
) -> LogViewer[LogEntry]:
    """Viewer streaming ``adb logcat`` for *serial* (or *lines*, for tests)."""
    spec = ViewerSpec(
        title=f"android-log · {model} ({serial})",
        levels=LEVELS,
        parse_line=parse_logcat_line,
        filter_fields=lambda e: (e.tag, e.message),
        waiting_text="Waiting for logcat output...",
        fallback_level="Debug",
    )
    command = None if lines is not None else logcat_command(serial)
    return LogViewer(spec, command=command, lines=lines, max_logs=max_logs)


def logcat_command(serial: str) -> list[str]:
    return ["adb", "-s", serial, "logcat", "-v", "threadtime", "-T", "1"]


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="android-log",
        description="Interactive curses-based logcat viewer with level and text filtering.",
    )
    parser.add_argument(
        "-m",
        "--max-logs",
        type=int,
        default=5,
        help="max log entries in units of 10,000 (default: 5, i.e. 50,000)",
    )
    add_logging_flags(parser)
    args = parser.parse_args()
    configure_from_args(args)
    require("adb")

    device = select_device()
    max_logs = args.max_logs * 10_000
    log.info("device %s selected, max logs %d", device, max_logs)

    make_viewer(device, get_device_model(device), max_logs=max_logs).run()


if __name__ == "__main__":
    main()
