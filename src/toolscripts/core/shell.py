"""Subprocess wrappers with consistent error handling and logging.

Higher-level than ``subprocess.run`` but still very thin. The goal is to keep
all of the toolscripts commands using the same idioms:

    from toolscripts.core.shell import run, capture, which, CommandNotFoundError

    if not which("adb"):
        raise CommandNotFoundError("adb")

    run(["adb", "devices"])
    output = capture(["git", "rev-parse", "HEAD"])
"""

from __future__ import annotations

import shutil
import subprocess
from collections.abc import Sequence

from toolscripts.core.log import get_logger

log = get_logger(__name__)


class CommandNotFoundError(FileNotFoundError):
    """Raised when an external binary cannot be located on PATH.

    Subclasses ``FileNotFoundError`` so existing ``except FileNotFoundError``
    probes keep working when ``run``/``capture`` translate a missing binary.
    """

    def __init__(self, name: str) -> None:
        super().__init__(f"required command not found on PATH: {name}")
        self.name = name


def which(name: str) -> str | None:
    """Return the absolute path of ``name`` on PATH, or ``None``."""
    return shutil.which(name)


def require(name: str) -> str:
    """Like ``which()`` but raises ``CommandNotFoundError`` if missing."""
    path = shutil.which(name)
    if not path:
        raise CommandNotFoundError(name)
    return path


def _missing(cmd: Sequence[str]) -> CommandNotFoundError:
    return CommandNotFoundError(str(cmd[0]) if cmd else "<empty command>")


def run(
    cmd: Sequence[str],
    *,
    check: bool = True,
    env: dict[str, str] | None = None,
    cwd: str | None = None,
    input: str | None = None,
    timeout: float | None = None,
    quiet: bool = False,
) -> subprocess.CompletedProcess[str]:
    """Run ``cmd`` and stream output to the parent terminal.

    Use this when you want the user to see the command's output live.
    ``quiet=True`` discards stdout/stderr instead (fire-and-forget probes).
    Raises ``CommandNotFoundError`` if the binary does not exist.
    """
    log.debug("run: %s", " ".join(cmd))
    devnull = subprocess.DEVNULL if quiet else None
    try:
        return subprocess.run(
            list(cmd),
            check=check,
            env=env,
            cwd=cwd,
            input=input,
            text=True,
            timeout=timeout,
            stdout=devnull,
            stderr=devnull,
        )
    except FileNotFoundError as exc:
        raise _missing(cmd) from exc


def capture(
    cmd: Sequence[str],
    *,
    check: bool = True,
    env: dict[str, str] | None = None,
    cwd: str | None = None,
    input: str | None = None,
    strip: bool = True,
    merge_stderr: bool = False,
    timeout: float | None = None,
) -> str:
    """Run ``cmd`` and return its stdout as a string.

    With ``merge_stderr=True``, stderr is captured too — handy for tools
    (like ffmpeg filters) that log results to stderr. Otherwise stderr is
    captured separately and available as ``CalledProcessError.stderr``.
    Raises ``CommandNotFoundError`` if the binary does not exist.
    """
    log.debug("capture: %s", " ".join(cmd))
    kwargs: dict[str, object] = dict(
        check=check, env=env, cwd=cwd, input=input, text=True, timeout=timeout
    )
    if merge_stderr:
        kwargs["stdout"] = subprocess.PIPE
        kwargs["stderr"] = subprocess.STDOUT
    else:
        kwargs["capture_output"] = True
    try:
        result = subprocess.run(list(cmd), **kwargs)  # type: ignore[call-overload]
    except FileNotFoundError as exc:
        raise _missing(cmd) from exc
    return result.stdout.strip() if strip else result.stdout


def spawn(cmd: Sequence[str], **popen_kwargs: object) -> subprocess.Popen:  # type: ignore[type-arg]
    """Start ``cmd`` in the background and return the ``Popen`` handle.

    For long-running children the command must manage itself (log tails,
    recorders, servers). Keyword arguments go straight to ``Popen``.
    Raises ``CommandNotFoundError`` if the binary does not exist.
    """
    log.debug("spawn: %s", " ".join(cmd))
    try:
        return subprocess.Popen(list(cmd), **popen_kwargs)  # type: ignore[call-overload]
    except FileNotFoundError as exc:
        raise _missing(cmd) from exc


def try_run(cmd: Sequence[str], **kwargs: object) -> bool:
    """Run ``cmd`` and return True on success, False on any error.

    Useful when the failure case is part of normal flow (e.g. probing).
    """
    try:
        run(cmd, check=True, **kwargs)  # type: ignore[arg-type]
        return True
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired, FileNotFoundError):
        return False
