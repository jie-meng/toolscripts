"""Look up app processes on an ADB device.

from toolscripts.adb import find_app_pid

pid = find_app_pid(serial, "com.example.app")  # "12345", or None if not running
"""

from __future__ import annotations

from toolscripts.adb.shell import shell_quote
from toolscripts.core.log import get_logger
from toolscripts.core.shell import capture

log = get_logger(__name__)


def find_app_pid(serial: str, package: str) -> str | None:
    """Return the pid of ``package``'s main process on ``serial``, or None.

    Tries ``pidof`` first, then ``ps -A`` (plain ``ps`` on Android 8+ only
    lists the shell's own processes), then plain ``ps`` for pre-8 devices.
    """
    out = capture(["adb", "-s", serial, "shell", "pidof", shell_quote(package)], check=False)
    pids = [tok for tok in out.split() if tok.isdigit()]
    if pids:
        return pids[0]

    for ps in (["ps", "-A"], ["ps"]):
        out = capture(["adb", "-s", serial, "shell", *ps], check=False)
        for line in out.splitlines():
            cols = line.split()
            if len(cols) >= 2 and cols[-1] == package and cols[1].isdigit():
                return cols[1]
    log.debug("no process named %s on %s", package, serial)
    return None
