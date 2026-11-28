"""``ios-log`` - interactive curses-based log viewer for iOS devices.

Provides a real-time log stream with log level filtering, text filtering,
search highlighting, and one-key copy/clear operations. The viewer itself
(layout and keybindings) lives in ``toolscripts.core.log_viewer``; this
module only picks the device and builds the log stream command.

Supports both iOS simulators (via ``xcrun simctl``) and physical devices
(via ``idevicesyslog`` from libimobiledevice).

Levels: ``d`` Debug · ``i`` Info · ``w`` Default · ``e`` Error · ``f`` Fault.
The ``f`` filter matches the process name or the message.

Requirements:

- For physical devices: ``brew install libimobiledevice`` (provides ``idevicesyslog``)
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Iterable

from toolscripts.core.log import add_logging_flags, configure_from_args, get_logger
from toolscripts.core.log_viewer import (
    BLUE,
    CYAN,
    GREEN,
    MAGENTA,
    RED,
    LevelSpec,
    LogViewer,
    ViewerSpec,
)
from toolscripts.core.platform import require_platform
from toolscripts.core.shell import which
from toolscripts.ios.devices import IOSDevice, select_device
from toolscripts.ios.log_parser import LogEntry, parse_log_line

log = get_logger(__name__)

LEVELS = [
    LevelSpec("Debug", "d", BLUE),
    LevelSpec("Info", "i", GREEN),
    LevelSpec("Default", "w", CYAN),
    LevelSpec("Error", "e", RED),
    LevelSpec("Fault", "f", MAGENTA),
]


def make_viewer(
    device: IOSDevice,
    *,
    max_logs: int = 50_000,
    lines: Iterable[str] | None = None,
) -> LogViewer[LogEntry]:
    """Viewer streaming *device*'s log (or *lines*, for tests)."""
    spec = ViewerSpec(
        title=f"ios-log · {device.name} ({device.identifier[:8]}...)",
        levels=LEVELS,
        parse_line=parse_log_line,
        filter_fields=lambda e: (e.process, e.message),
        waiting_text="Waiting for iOS log output...",
        fallback_level="Default",
    )
    command = None if lines is not None else log_stream_command(device)
    return LogViewer(spec, command=command, lines=lines, max_logs=max_logs)


def log_stream_command(device: IOSDevice) -> list[str]:
    """``log stream`` inside a simulator, or ``idevicesyslog`` for a device."""
    if device.type == "simulator":
        return [
            "xcrun",
            "simctl",
            "spawn",
            device.identifier,
            "log",
            "stream",
            "--level",
            "debug",
            "--style",
            "compact",
        ]
    if not which("idevicesyslog"):
        log.error(
            "idevicesyslog not found; install libimobiledevice: brew install libimobiledevice"
        )
        sys.exit(1)
    return ["idevicesyslog", "-u", device.identifier]


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="ios-log",
        description="Interactive curses-based iOS log viewer with level and text filtering.",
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
    require_platform("macos")

    device = select_device()
    max_logs = args.max_logs * 10_000
    log.info("device %s selected, max logs %d", device.name, max_logs)

    make_viewer(device, max_logs=max_logs).run()


if __name__ == "__main__":
    main()
