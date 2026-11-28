"""core.ui_actions: layout logic + a real curses run through a pseudo-terminal."""

from __future__ import annotations

import os
import sys
import textwrap
import time
from pathlib import Path

import pytest

from toolscripts.core.ui_actions import BrowserAction, build_rows, preview_lines, split_height


def _noop() -> None:
    pass


def test_build_rows_groups_in_first_use_order() -> None:
    acts = [
        BrowserAction("a", _noop, group="Setup"),
        BrowserAction("b", _noop, group="Build"),
        BrowserAction("c", _noop, group="Setup"),
    ]
    rows = [(r.text, r.action) for r in build_rows(acts)]
    assert rows == [("Setup", None), ("  a", 0), ("  c", 2), ("Build", None), ("  b", 1)]


def test_build_rows_without_groups_has_no_headers() -> None:
    rows = build_rows([BrowserAction("a", _noop), BrowserAction("b", _noop)])
    assert [r.action for r in rows] == [0, 1]


@pytest.mark.parametrize("height", range(0, 40))
def test_split_height_never_overflows(height: int) -> None:
    list_h, preview_h = split_height(height, 14)
    assert list_h >= 1
    assert preview_h >= 0
    if height >= 4:
        assert 3 + list_h + (1 + preview_h if preview_h else 0) + 1 <= max(height, 5)


def test_preview_truncates_long_description() -> None:
    a = BrowserAction("x", _noop, command="cmd", description="word " * 200, examples=list("abcdef"))
    lines = preview_lines(a, 40)
    assert sum(1 for role, _ in lines if role == "example") == 3
    assert lines[-4] == ("label", "Examples:")


@pytest.mark.skipif(sys.platform == "win32", reason="needs a POSIX pty")
def test_browser_runs_handler_and_quits(tmp_path: Path) -> None:
    import pty

    marker = tmp_path / "ran"
    script = textwrap.dedent(
        f"""
        from pathlib import Path
        from toolscripts.core.ui_actions import BrowserAction, action_browser
        action_browser("t", [
            BrowserAction("first", lambda: None, group="G"),
            BrowserAction("second", lambda: Path({str(marker)!r}).write_text("ok"), group="G"),
        ])
        """
    )
    pid, fd = pty.fork()
    if pid == 0:  # child
        os.environ["TERM"] = "xterm"
        os.environ.setdefault("LINES", "10")
        os.execv(sys.executable, [sys.executable, "-c", script])

    def send(data: bytes) -> None:
        time.sleep(0.4)
        os.write(fd, data)

    def drain() -> None:
        import select

        while select.select([fd], [], [], 0.1)[0]:
            try:
                if not os.read(fd, 4096):
                    return
            except OSError:
                return

    # move to "second", run it, return to the browser, quit
    for keys in (b"j", b"\r", b"\r", b"q"):
        send(keys)
        drain()
    deadline = time.time() + 5
    status = None
    while time.time() < deadline:
        drain()
        done, status = os.waitpid(pid, os.WNOHANG)
        if done:
            break
        time.sleep(0.1)
    else:
        os.kill(pid, 9)
        pytest.fail("browser did not exit")
    assert marker.read_text() == "ok"
    assert os.waitstatus_to_exitcode(status) == 0
