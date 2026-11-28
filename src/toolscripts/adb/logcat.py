"""Parse ``adb logcat`` output (``-v threadtime`` and ``-v brief``)."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

LEVELS = ["Verbose", "Debug", "Info", "Warn", "Error", "Fatal"]

_PRIORITY_TO_LEVEL = {
    "V": "Verbose",
    "D": "Debug",
    "I": "Info",
    "W": "Warn",
    "E": "Error",
    "F": "Fatal",
}

_THREADTIME_RE = re.compile(
    r"(\d{2}-\d{2}\s+\d{2}:\d{2}:\d{2}\.\d{3})\s+(\d+)\s+(\d+)\s+([VDIWEF])\s+(\S+?)\s*:\s(.*)"
)
_BRIEF_RE = re.compile(r"([VDIWEF])/(.+?)\(\s*(\d+)\):\s(.*)")


@dataclass
class LogEntry:
    timestamp: str
    pid: int
    tid: int
    priority: str  # one letter: V D I W E F
    tag: str
    message: str
    raw: str = field(repr=False, default="")

    @property
    def level(self) -> str:
        return _PRIORITY_TO_LEVEL.get(self.priority, "Debug")


def parse_logcat_line(line: str) -> LogEntry | None:
    """Parse one logcat line; ``None`` for headers like ``--------- beginning of main``."""
    m = _THREADTIME_RE.match(line)
    if m:
        return LogEntry(
            timestamp=m.group(1),
            pid=int(m.group(2)),
            tid=int(m.group(3)),
            priority=m.group(4),
            tag=m.group(5).strip(),
            message=m.group(6),
            raw=line,
        )
    m = _BRIEF_RE.match(line)
    if m:
        return LogEntry(
            timestamp="",
            pid=int(m.group(3)),
            tid=0,
            priority=m.group(1),
            tag=m.group(2).strip(),
            message=m.group(4),
            raw=line,
        )
    return None
