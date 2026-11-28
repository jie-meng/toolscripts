"""Uniform handling of uncaught errors for every command.

:func:`install_excepthook` is called from ``core.log.configure_from_args``,
which every command already calls, so no command needs its own boilerplate
to avoid dumping a Python traceback for routine failures:

* ``KeyboardInterrupt``       → one-line "interrupted"; Python still exits 130.
* ``CommandNotFoundError``    → "required command not found on PATH: X".
* ``CalledProcessError``      → "command failed (exit N): <cmd>" plus any
  captured stderr.

Anything else is a real bug and keeps the full traceback. With ``-v`` the
traceback is shown for the handled cases too.
"""

from __future__ import annotations

import shlex
import subprocess
import sys
import traceback
from types import TracebackType

from toolscripts.core.log import get_logger
from toolscripts.core.shell import CommandNotFoundError

log = get_logger(__name__)

_installed = False
_verbose = False


def describe(exc: BaseException) -> str | None:
    """One-line user-facing message for an expected failure, or None for real bugs."""
    if isinstance(exc, KeyboardInterrupt):
        return "interrupted"
    if isinstance(exc, CommandNotFoundError):
        return str(exc)
    if isinstance(exc, subprocess.CalledProcessError):
        cmd = exc.cmd if isinstance(exc.cmd, str) else shlex.join(map(str, exc.cmd))
        msg = f"command failed (exit {exc.returncode}): {cmd}"
        stderr = exc.stderr
        if isinstance(stderr, bytes):
            stderr = stderr.decode(errors="replace")
        if stderr and stderr.strip():
            tail = "\n".join(stderr.strip().splitlines()[-10:])
            msg += f"\n{tail}"
        return msg
    if isinstance(exc, subprocess.TimeoutExpired):
        return f"command timed out after {exc.timeout}s: {exc.cmd}"
    return None


def _hook(exc_type: type[BaseException], exc: BaseException, tb: TracebackType | None) -> None:
    msg = describe(exc)
    if msg is None:
        sys.__excepthook__(exc_type, exc, tb)
        return
    if _verbose:
        traceback.print_exception(exc_type, exc, tb)
    if isinstance(exc, KeyboardInterrupt):
        print(file=sys.stderr)
        log.warning("%s", msg)
    else:
        log.error("%s", msg)


def install_excepthook(*, verbose: bool = False) -> None:
    global _installed, _verbose
    _verbose = verbose
    if not _installed:
        sys.excepthook = _hook
        _installed = True
