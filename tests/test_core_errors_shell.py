"""core.errors excepthook + core.shell failure translation."""

from __future__ import annotations

import subprocess
import sys
import textwrap

import pytest

from toolscripts.core.errors import describe
from toolscripts.core.shell import CommandNotFoundError, capture, run, try_run

_PRELUDE = textwrap.dedent(
    """
    import argparse
    from toolscripts.core.log import add_logging_flags, configure_from_args
    from toolscripts.core.shell import capture, run
    p = argparse.ArgumentParser(); add_logging_flags(p)
    configure_from_args(p.parse_args())
    """
)


def _py(body: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, "-c", _PRELUDE + body], capture_output=True, text=True)


def test_missing_binary_raises_friendly_error() -> None:
    with pytest.raises(CommandNotFoundError):
        run(["definitely-not-a-real-binary-xyz"])
    with pytest.raises(FileNotFoundError):  # backwards compatible
        capture(["definitely-not-a-real-binary-xyz"])
    assert try_run(["definitely-not-a-real-binary-xyz"]) is False


def test_timeout_and_quiet() -> None:
    with pytest.raises(subprocess.TimeoutExpired):
        run([sys.executable, "-c", "import time; time.sleep(5)"], timeout=0.2)
    assert run([sys.executable, "-c", "print('x')"], quiet=True).stdout is None


def test_describe_includes_captured_stderr() -> None:
    with pytest.raises(subprocess.CalledProcessError) as ei:
        capture([sys.executable, "-c", "import sys; sys.exit('boom')"])
    msg = describe(ei.value)
    assert msg is not None and "exit 1" in msg and "boom" in msg
    assert describe(ValueError("bug")) is None


def test_hook_prints_one_line_not_traceback() -> None:
    res = _py("run(['git', '-C', '/nonexistent-dir-xyz', 'status'])")
    assert res.returncode == 1
    assert "command failed (exit 128): git -C /nonexistent-dir-xyz status" in res.stderr
    assert "Traceback" not in res.stderr

    res = _py("run(['definitely-not-a-real-binary-xyz'])")
    assert "required command not found on PATH: definitely-not-a-real-binary-xyz" in res.stderr
    assert "Traceback" not in res.stderr


def test_hook_keeps_traceback_for_real_bugs() -> None:
    res = _py("raise ValueError('real bug')")
    assert "Traceback" in res.stderr and "ValueError: real bug" in res.stderr
