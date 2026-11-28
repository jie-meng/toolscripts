"""core.log_viewer: pure state logic + real curses runs through a pseudo-terminal."""

from __future__ import annotations

import io
import os
import sys
import textwrap
import time
from dataclasses import dataclass

import pytest

pytest.importorskip("curses")

from toolscripts.adb.logcat import parse_logcat_line  # noqa: E402
from toolscripts.core.log_viewer import (  # noqa: E402
    BLUE,
    RED,
    YELLOW,
    LevelSpec,
    LogViewer,
    ViewerSpec,
    entry_passes,
    iter_lines,
    truncate_to_width,
)


@dataclass
class Entry:
    level: str
    tag: str
    message: str
    raw: str


def _parse(line: str) -> Entry | None:
    # "<L> <tag>: <message>"
    if len(line) < 3 or line[1] != " " or ": " not in line:
        return None
    level = {"d": "Debug", "w": "Warn", "e": "Error"}.get(line[0])
    if level is None:
        return None
    tag, msg = line[2:].split(": ", 1)
    return Entry(level, tag, msg, line)


SPEC = ViewerSpec(
    title="test",
    levels=[
        LevelSpec("Debug", "d", BLUE),
        LevelSpec("Warn", "w", YELLOW),
        LevelSpec("Error", "e", RED),
    ],
    parse_line=_parse,
    filter_fields=lambda e: (e.tag, e.message),
)


def _viewer(lines: list[str], *, max_logs: int = 1000, height: int = 10) -> LogViewer[Entry]:
    v = LogViewer(SPEC, lines=lines, max_logs=max_logs)
    v._read(lines)
    v.process_entries()
    v._visible_log_h = height
    return v


def _lines(n: int, level: str = "d") -> list[str]:
    return [f"{level} App: line {i}" for i in range(n)]


def _key(name: str) -> int:
    import curses

    return getattr(curses, name)


# -- pure helpers -----------------------------------------------------------


def test_entry_passes_level_and_text() -> None:
    assert entry_passes(2, 1, "", ())
    assert not entry_passes(0, 1, "", ("x",))
    assert entry_passes(1, 1, "APP", ("myapp", "msg"))
    assert entry_passes(1, 1, "boom", ("tag", "it went BOOM"))
    assert not entry_passes(1, 1, "nope", ("tag", "msg"))


def test_truncate_to_width_counts_wide_chars_double() -> None:
    assert truncate_to_width("abcdef", 4) == "abcd"
    assert truncate_to_width("日本語", 4) == "日本"
    assert truncate_to_width("日本語", 5) == "日本"
    assert truncate_to_width("ab", 10) == "ab"


def test_iter_lines_reassembles_chunks_and_keeps_tail() -> None:
    data = "first\nsecond 日本\nthird".encode()
    assert list(iter_lines(io.BytesIO(data), chunk_size=3)) == ["first", "second 日本", "third"]


def test_exactly_one_source_required() -> None:
    with pytest.raises(ValueError):
        LogViewer(SPEC)
    with pytest.raises(ValueError):
        LogViewer(SPEC, command=["x"], lines=[])


# -- parsing / filtering / buffer -------------------------------------------


def test_reader_parses_and_skips_unknown_lines() -> None:
    v = _viewer(["d App: hi", "garbage", "e Net: down"])
    assert [e.raw for e in v.logs] == ["d App: hi", "e Net: down"]


def test_ring_buffer_keeps_newest() -> None:
    v = _viewer(_lines(25), max_logs=10)
    assert len(v.logs) == 10
    assert v.logs[0].message == "line 15"


def test_level_cycle_and_text_filter() -> None:
    v = _viewer(["d App: a", "w App: b", "e Net: c"])
    v.handle_key(ord("="))
    assert v.current_level == "Warn"
    assert [e.message for e in v._get_display_list()] == ["b", "c"]
    v.handle_key(ord("-"))
    v.handle_key(ord("-"))  # wraps around to the last level
    assert v.current_level == "Error"

    v.current_level = "Debug"
    for ch in "f" + "net":
        v.handle_key(ord(ch))
    v.handle_key(10)
    assert not v.filter_mode
    assert [e.message for e in v._get_display_list()] == ["c"]
    assert "level:d" in v.status_line()
    assert "filter:net" in v.status_line()


def test_unknown_level_uses_fallback_rank() -> None:
    spec = ViewerSpec(
        title="t",
        levels=SPEC.levels,
        parse_line=lambda s: Entry("Weird", "t", s, s),
        filter_fields=lambda e: (e.message,),
        fallback_level="Warn",
    )
    v = LogViewer(spec, lines=["x"])
    v._read(["x"])
    v.process_entries()
    v.current_level = "Warn"
    assert len(v._get_display_list()) == 1
    v.current_level = "Error"
    assert v._get_display_list() == []


def test_clear_empties_buffer() -> None:
    v = _viewer(_lines(5))
    v.handle_key(ord("c"))
    assert not v.logs
    assert v.status_msg.strip() == "Logs cleared"


# -- scrolling --------------------------------------------------------------


def test_j_scrolls_one_line_instead_of_jumping_to_bottom() -> None:
    v = _viewer(_lines(50), height=10)
    v.handle_key(ord("g"))
    assert (v.log_top, v.auto_scroll) == (0, False)
    v.handle_key(ord("j"))
    assert (v.log_top, v.auto_scroll) == (1, False)
    v.handle_key(_key("KEY_DOWN"))
    assert v.log_top == 2
    v.handle_key(ord("k"))
    assert v.log_top == 1


def test_page_down_and_half_page_reach_bottom_and_follow() -> None:
    v = _viewer(_lines(50), height=10)
    v.handle_key(ord("g"))
    v.handle_key(_key("KEY_NPAGE"))
    assert (v.log_top, v.auto_scroll) == (10, False)
    v.handle_key(ord("d"))
    assert v.log_top == 15
    for _ in range(5):
        v.handle_key(_key("KEY_NPAGE"))
    assert (v.log_top, v.auto_scroll) == (40, True)
    v.handle_key(ord("u"))
    assert (v.log_top, v.auto_scroll) == (35, False)
    v.handle_key(_key("KEY_PPAGE"))
    assert v.log_top == 25
    v.handle_key(ord("G"))
    assert (v.log_top, v.auto_scroll) == (40, True)


# -- freeze / visual --------------------------------------------------------


def test_freeze_ignores_new_lines_and_reapplies_filter() -> None:
    v = _viewer(["d App: a", "e Net: b", "d App: c"], height=10)
    v.handle_key(ord("e"))
    assert v.frozen
    v._read(["e App: late"])
    v.process_entries()
    assert len(v._get_display_list()) == 3

    for ch in "fnet":
        v.handle_key(ord(ch))
    assert [e.message for e in v._get_display_list()] == ["b"]
    for _ in range(3):
        v.handle_key(127)
    assert len(v._get_display_list()) == 3
    v.handle_key(27)

    v.handle_key(ord("="))
    v.handle_key(ord("="))
    assert [e.message for e in v._get_display_list()] == ["b"]
    assert v.cursor == 0

    v.handle_key(ord("e"))
    assert not v.frozen
    assert [e.message for e in v._get_display_list()] == ["b", "late"]


def test_frozen_cursor_moves_and_scrolls() -> None:
    v = _viewer(_lines(30), height=10)
    v.handle_key(ord("e"))
    v.handle_key(ord("g"))
    assert (v.cursor, v.log_top) == (0, 0)
    for _ in range(12):
        v.handle_key(ord("j"))
    assert v.cursor == 12
    assert v.log_top == 3  # cursor kept on the last visible row
    v.handle_key(ord("G"))
    assert v.cursor == 29
    v.handle_key(ord("u"))
    assert v.cursor == 24


def test_visual_selection_tracks_anchor_and_cursor() -> None:
    v = _viewer(_lines(30), height=10)
    v.handle_key(ord("e"))
    v.handle_key(ord("g"))
    v.handle_key(ord("j"))
    v.handle_key(ord("v"))
    assert v.visual_mode and v.selected == {1}
    v.handle_key(ord("j"))
    v.handle_key(ord("j"))
    assert v.selected == {1, 2, 3}
    v.handle_key(ord("k"))
    v.handle_key(ord("k"))
    v.handle_key(ord("k"))
    assert v.selected == {0, 1}
    assert "selected:2" in v.status_line()
    v.handle_key(27)
    assert not v.visual_mode and v.frozen and not v.selected


def test_copy_visual_selection(monkeypatch: pytest.MonkeyPatch) -> None:
    copied: list[str] = []
    monkeypatch.setattr(
        "toolscripts.core.log_viewer.copy_to_clipboard", lambda t: copied.append(t) or True
    )
    v = _viewer(_lines(5), height=10)
    v.handle_key(ord("e"))
    v.handle_key(ord("g"))
    v.handle_key(ord("v"))
    v.handle_key(ord("j"))
    v.handle_key(ord("y"))
    assert copied == ["d App: line 0\nd App: line 1"]
    assert not v.visual_mode


# -- search -----------------------------------------------------------------


def test_search_cycles_through_matches_and_scrolls() -> None:
    lines = _lines(40)
    lines[5] = "d App: needle one"
    lines[30] = "d App: needle two needle"
    v = _viewer(lines, height=10)
    v.handle_key(ord("g"))
    for ch in "/needle":
        v.handle_key(ord(ch))
    v.handle_key(10)
    assert (v.search_match_idx, v.search_total) == (0, 3)
    assert v.log_top == 0  # first match already visible

    v.handle_key(ord("n"))
    assert v.search_match_idx == 1
    assert v.log_top <= 30 < v.log_top + 10
    v.handle_key(ord("n"))
    assert v.search_match_idx == 2
    v.handle_key(ord("n"))
    assert v.search_match_idx == 0
    assert v.log_top <= 5 < v.log_top + 10
    v.handle_key(ord("N"))
    assert v.search_match_idx == 2


def test_search_without_matches_reports() -> None:
    v = _viewer(_lines(3))
    for ch in "/zzz":
        v.handle_key(ord(ch))
    assert v.status_msg.strip() == "No matches found"


# -- child process ----------------------------------------------------------


def test_stop_terminates_child() -> None:
    script = "import time; print('d App: hi', flush=True); time.sleep(30)"
    v = LogViewer(SPEC, command=[sys.executable, "-c", script])
    lines = iter(v._open_source())
    assert next(lines) == "d App: hi"
    v._stop()
    assert v._process is not None and v._process.poll() is not None


def test_logcat_parser_wiring() -> None:
    entry = parse_logcat_line("06-08 12:00:01.123  1234  5678 W MyTag   : careful now")
    assert entry is not None
    assert (entry.level, entry.tag, entry.message) == ("Warn", "MyTag", "careful now")
    assert parse_logcat_line("--------- beginning of main") is None


# -- real curses runs -------------------------------------------------------

ANDROID = """
from toolscripts.commands.android.log import make_viewer
make_viewer("emulator-5554", "Pixel", lines=[
    "06-08 12:00:01.123  1234  5678 I MyTag   : hello from android",
    "06-08 12:00:01.124  1234  5678 E MyTag   : boom",
]).run()
"""

IOS = """
from toolscripts.commands.ios.log import make_viewer
from toolscripts.ios.devices import IOSDevice
dev = IOSDevice(name="iPhone 15", identifier="ABCDEF12-3456", type="simulator")
make_viewer(dev, lines=[
    "2026-11-28 21:14:51.000 Df MyApp[77:abc] hello from ios",
    "2026-11-28 21:14:51.000 E  MyApp[77:abc] boom",
]).run()
"""


def _run_in_pty(script: str, keys: bytes) -> tuple[int, str]:
    import pty
    import select

    pid, fd = pty.fork()
    if pid == 0:  # child
        os.environ["TERM"] = "xterm-256color"
        os.environ["LINES"], os.environ["COLUMNS"] = "24", "120"
        os.execv(sys.executable, [sys.executable, "-c", textwrap.dedent(script)])

    out = bytearray()

    def drain(wait: float) -> None:
        end = time.time() + wait
        while time.time() < end:
            if select.select([fd], [], [], 0.05)[0]:
                try:
                    chunk = os.read(fd, 4096)
                except OSError:
                    return
                if not chunk:
                    return
                out.extend(chunk)

    drain(1.5)
    os.write(fd, keys)
    deadline = time.time() + 5
    while time.time() < deadline:
        drain(0.1)
        done, status = os.waitpid(pid, os.WNOHANG)
        if done:
            drain(0.2)
            return os.waitstatus_to_exitcode(status), out.decode("utf-8", "replace")
    os.kill(pid, 9)
    pytest.fail(f"viewer did not exit; output:\n{out.decode('utf-8', 'replace')[-2000:]}")


@pytest.mark.skipif(sys.platform == "win32", reason="needs a POSIX pty")
@pytest.mark.parametrize(
    ("script", "expected"),
    [(ANDROID, "hello from android"), (IOS, "hello from ios")],
    ids=["android", "ios"],
)
@pytest.mark.parametrize("key", [b"q", b"\x03"], ids=["q", "ctrl-c"])
def test_viewer_smoke_run(script: str, expected: str, key: bytes) -> None:
    code, output = _run_in_pty(script, key)
    assert code == 0
    assert expected in output
    assert "Traceback" not in output
