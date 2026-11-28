"""Curses log viewer shared by ``android-log`` and ``ios-log``.

This is a justified custom curses loop per AGENTS.md §6: rows update live
from a background reader thread (the child's stdout), which the shared
pickers in ``core.ui_curses`` do not model. Everything platform-specific is
passed in — the level names/letters/colors, the line parser, which entry
fields the ``f`` filter matches, the title — so the commands only build the
command line and the spec::

    from toolscripts.core.log_viewer import CYAN, LevelSpec, LogViewer, ViewerSpec

    spec = ViewerSpec(
        title="android-log · Pixel 8 (emulator-5554)",
        levels=[LevelSpec("Debug", "d", BLUE), LevelSpec("Error", "e", RED)],
        parse_line=parse_logcat_line,            # str -> entry | None
        filter_fields=lambda e: (e.tag, e.message),
    )
    LogViewer(spec, command=["adb", "logcat"]).run()

Entries only need a ``level`` (one of the level names) and a ``raw`` line.
Pass ``lines=`` instead of ``command=`` to feed the viewer from any iterable
of strings (tests do this).

Layout::

    ┌──────────────────────────────────────────────────────────────┐
    │  <title>                                                     │
    ├──────────────┬───────────────────────────────────────────────┤
    │ LEVEL        │                                               │
    │ > d Debug    │            LOG OUTPUT                         │
    │   ...        │                                               │
    │ FILTER       │                                               │
    │ > [MyApp]    │                                               │
    │ SEARCH       │                                               │
    │ > [keyword]  │                                               │
    ├──────────────┴───────────────────────────────────────────────┤
    │ level:d  filter:MyApp  search:keyword  |  f filter | / search│
    └──────────────────────────────────────────────────────────────┘

Keybindings:

- ``f`` Enter filter mode · ``Enter`` Confirm · ``Esc`` Cancel
- ``/`` Enter search mode (vim-like) · ``n``/``N`` next/prev match
- ``-``/``=`` Cycle log level (previous/next)
- ``e`` Freeze/unfreeze log stream
- ``v`` Enter visual select mode (frozen only)
- ``k``/``j`` or arrows scroll · ``u``/``d`` half page · ``g``/``G`` top/bottom
- ``y`` Copy selected (visual) or all visible (normal)
- ``c`` Clear all collected logs
- ``q`` or Ctrl-C Quit
"""

from __future__ import annotations

import contextlib
import queue
import re
import subprocess
import threading
import unicodedata
from collections import deque
from collections.abc import Callable, Iterable, Iterator, Sequence
from dataclasses import dataclass
from typing import IO, Any, Generic, Protocol, TypeVar

from toolscripts.core.clipboard import copy_to_clipboard
from toolscripts.core.log import get_logger
from toolscripts.core.shell import spawn
from toolscripts.core.ui_curses import ensure_curses_available

log = get_logger(__name__)

# Base color pairs; the "selected line" variant of pair N is N + _SELECTED_OFFSET.
RED, GREEN, YELLOW, BLUE, MAGENTA, CYAN = 1, 2, 3, 4, 5, 6
_SELECTED_OFFSET = 9
_SEARCH_INPUT, _SEARCH_CURRENT, _SEARCH_OTHER = 20, 21, 22

_ESC = 27
_ENTER_KEYS = (10, 13)
_BACKSPACE_KEYS = (127, 8)
_FILTER_ROW = 10


class ViewerEntry(Protocol):
    @property
    def level(self) -> str: ...  # one of the ``LevelSpec.name`` values

    @property
    def raw(self) -> str: ...  # the original line, shown and copied verbatim


E = TypeVar("E", bound=ViewerEntry)


@dataclass(frozen=True)
class LevelSpec:
    """One log level, ordered most → least verbose in ``ViewerSpec.levels``."""

    name: str
    key: str  # letter shown in the LEVEL panel and status bar
    color: int  # one of RED/GREEN/YELLOW/BLUE/MAGENTA/CYAN


@dataclass(frozen=True)
class ViewerSpec(Generic[E]):
    title: str
    levels: Sequence[LevelSpec]
    parse_line: Callable[[str], E | None]
    filter_fields: Callable[[E], Iterable[str]]
    waiting_text: str = "Waiting for log output..."
    # Rank used for entries whose level is not in ``levels`` (default: first).
    fallback_level: str | None = None


def entry_passes(rank: int, min_rank: int, filter_text: str, fields: Iterable[str]) -> bool:
    """Level threshold plus case-insensitive substring match on any field."""
    if rank < min_rank:
        return False
    if filter_text:
        needle = filter_text.lower()
        return any(needle in f.lower() for f in fields)
    return True


def truncate_to_width(s: str, max_width: int) -> str:
    """Truncate *s* to fit within *max_width* display columns (CJK = 2)."""
    w = 0
    for i, ch in enumerate(s):
        cw = 2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1
        if w + cw > max_width:
            return s[:i]
        w += cw
    return s


def iter_lines(stream: IO[bytes], chunk_size: int = 4096) -> Iterator[str]:
    """Yield decoded lines from a binary stream as soon as each ``\\n`` arrives."""
    buf = b""
    while True:
        chunk = stream.read(chunk_size)
        if not chunk:
            break
        buf += chunk
        while b"\n" in buf:
            line, buf = buf.split(b"\n", 1)
            yield line.decode("utf-8", errors="replace")
    if buf:
        yield buf.decode("utf-8", errors="replace")


def _curses() -> Any:
    import curses

    return curses


class LogViewer(Generic[E]):
    """Live log viewer with level, text filtering, search, freeze and visual select."""

    def __init__(
        self,
        spec: ViewerSpec[E],
        *,
        command: Sequence[str] | None = None,
        lines: Iterable[str] | None = None,
        max_logs: int = 50_000,
    ) -> None:
        if (command is None) == (lines is None):
            raise ValueError("pass exactly one of command= or lines=")
        self.spec = spec
        self.command = list(command) if command is not None else None
        self._lines = lines

        self.levels = list(spec.levels)
        self._rank = {lv.name: i for i, lv in enumerate(self.levels)}
        self._fallback_rank = self._rank.get(spec.fallback_level or "", 0)
        self._level_spec = {lv.name: lv for lv in self.levels}

        self.logs: deque[E] = deque(maxlen=max_logs)
        self.current_level = self.levels[0].name
        self.log_top = 0
        self.auto_scroll = True

        self.filter_text = ""
        self.filter_mode = False

        self.search_text = ""
        self.search_mode = False
        self.search_match_idx = -1  # global match index
        self.search_total = 0

        self.frozen = False
        self._snapshot: list[E] | None = None  # filtered view while frozen
        self._frozen_all: list[E] = []  # every entry at freeze time, unfiltered
        self.cursor = 0

        self.visual_mode = False
        self.selected: set[int] = set()
        self.visual_anchor = 0

        self.status_msg = ""

        self._log_lock = threading.Lock()
        self._entry_queue: queue.Queue[E | None] = queue.Queue()
        self._stop_event = threading.Event()
        self._process: subprocess.Popen[bytes] | None = None
        self._visible_log_h = 21

        self._search_cache: list[int] = []  # match count per display line
        self._search_prefix: list[int] = []  # prefix sum of match counts

    # ------------------------------------------------------------------
    # Filtering / data
    # ------------------------------------------------------------------

    def passes(self, entry: E) -> bool:
        rank = self._rank.get(entry.level, self._fallback_rank)
        return entry_passes(
            rank,
            self._rank[self.current_level],
            self.filter_text,
            self.spec.filter_fields(entry),
        )

    def _filtered(self) -> list[E]:
        with self._log_lock:
            return [e for e in self.logs if self.passes(e)]

    def _get_display_list(self) -> list[E]:
        if self._snapshot is not None:
            return self._snapshot
        return self._filtered()

    def _bottom(self) -> int:
        return max(0, len(self._get_display_list()) - self._visible_log_h)

    def _find_search_matches(self, entry: E) -> list[re.Match[str]]:
        if not self.search_text:
            return []
        return list(re.finditer(re.escape(self.search_text), entry.raw, re.IGNORECASE))

    def _rebuild_search_cache(self, display: list[E]) -> None:
        if not self.search_text:
            self._search_cache = []
            self._search_prefix = []
            return
        self._search_cache = [len(self._find_search_matches(e)) for e in display]
        total = 0
        self._search_prefix = []
        for c in self._search_cache:
            total += c
            self._search_prefix.append(total)

    def _cycle_level(self, step: int) -> None:
        idx = self._rank[self.current_level]
        self.current_level = self.levels[(idx + step) % len(self.levels)].name
        self.status_msg = f"  Level: {self.current_level}"
        self._refresh_snapshot()

    def _clear_logs(self) -> None:
        with self._log_lock:
            self.logs.clear()
        self.log_top = 0
        self.selected.clear()

    # ------------------------------------------------------------------
    # Drawing
    # ------------------------------------------------------------------

    def _init_colors(self) -> None:
        curses = _curses()
        curses.use_default_colors()
        base = (
            curses.COLOR_RED,
            curses.COLOR_GREEN,
            curses.COLOR_YELLOW,
            curses.COLOR_BLUE,
            curses.COLOR_MAGENTA,
            curses.COLOR_CYAN,
        )
        sel_bg = 237 if curses.COLORS >= 256 else curses.COLOR_WHITE
        for pair, fg in enumerate(base, start=1):
            curses.init_pair(pair, fg, -1)
            curses.init_pair(pair + _SELECTED_OFFSET, fg, sel_bg)
        with contextlib.suppress(curses.error):
            curses.init_pair(_SEARCH_INPUT, 94, -1)  # brown
            curses.init_pair(_SEARCH_CURRENT, 94, 228)  # brown on light yellow
            curses.init_pair(_SEARCH_OTHER, -1, 237)  # default fg on dark gray
        self._search_cur_attr = curses.color_pair(_SEARCH_CURRENT) | curses.A_BOLD
        self._search_oth_attr = curses.color_pair(_SEARCH_OTHER)

    def _cp(self, n: int) -> int:
        return _curses().color_pair(n)

    def _level_color(self, level: str) -> int:
        spec = self._level_spec.get(level)
        return spec.color if spec else BLUE

    def _put(self, stdscr: Any, y: int, x: int, text: str, n: int, attr: int = 0) -> None:
        with contextlib.suppress(_curses().error):
            stdscr.addnstr(y, x, text, n, attr)

    def _draw_header(self, stdscr: Any) -> None:
        _, w = stdscr.getmaxyx()
        self._put(stdscr, 0, 0, self.spec.title, w - 1, _curses().A_BOLD | self._cp(CYAN))

    def _draw_level_panel(self, stdscr: Any, pw: int) -> None:
        self._put(stdscr, 2, 0, "LEVEL", pw - 1, _curses().A_BOLD)
        for i, level in enumerate(self.levels):
            current = level.name == self.current_level
            marker = "> " if current else "  "
            color = self._cp(level.color) if current else 0
            self._put(stdscr, 3 + i, 0, f"{marker}  {level.key} {level.name}", pw - 1, color)

    def _draw_input_panel(
        self, stdscr: Any, pw: int, row: int, label: str, text: str, editing: bool, colors: tuple
    ) -> None:
        curses = _curses()
        self._put(stdscr, row, 0, label, pw - 1, curses.A_BOLD)
        if editing:
            display, color = f"> [{text}█]", colors[0]
        elif text:
            display, color = f"> [{text}]", colors[1]
        else:
            display, color = "> [_]", BLUE
        self._put(stdscr, row + 1, 0, display, pw - 1, self._cp(color) | curses.A_UNDERLINE)

    def _draw_log_area(self, stdscr: Any, panel_w: int) -> None:
        curses = _curses()
        h, w = stdscr.getmaxyx()
        log_w = w - panel_w - 2
        if log_w <= 0:
            return
        log_h = h - 3
        self._visible_log_h = log_h
        log_x = panel_w + 1

        with contextlib.suppress(curses.error):
            stdscr.vline(2, panel_w, curses.ACS_VLINE, log_h)

        display = self._get_display_list()
        if self.search_text:
            self._rebuild_search_cache(display)

        if self.auto_scroll and display and not self.frozen:
            self.log_top = max(0, len(display) - log_h)
        self.log_top = max(0, self.log_top)
        if display and self.log_top > len(display) - log_h:
            self.log_top = max(0, len(display) - log_h)

        visible = display[self.log_top : self.log_top + log_h]
        for i, entry in enumerate(visible):
            line_idx = self.log_top + i
            base = self._level_color(entry.level)
            color = self._cp(base)
            prefix = " "
            if self.frozen:
                is_cursor = line_idx == self.cursor
                is_selected = self.visual_mode and line_idx in self.selected
                sel_color = self._cp(base + _SELECTED_OFFSET)
                if is_cursor and is_selected:
                    prefix, color = ">", curses.A_BOLD | sel_color
                elif is_cursor:
                    prefix, color = ">", curses.A_REVERSE | color | curses.A_BOLD
                elif is_selected:
                    prefix, color = "*", sel_color

            text = truncate_to_width(f"{prefix} {entry.raw.rstrip()}", log_w)
            self._put(stdscr, 2 + i, log_x, text, log_w, color)
            if self.search_text:
                self._apply_search_highlight(stdscr, 2 + i, log_x, log_w, entry, line_idx)

        remaining = len(display) - self.log_top - log_h
        if remaining > 0:
            self._put(stdscr, h - 1, log_x, f"  ...{remaining} more", log_w, self._cp(YELLOW))
        elif not display and self.logs:
            self._put(stdscr, 2, log_x, " (no logs match current filter)", log_w, self._cp(BLUE))
        elif not self.logs:
            self._put(stdscr, 2, log_x, f" {self.spec.waiting_text}", log_w, self._cp(BLUE))

    def _apply_search_highlight(
        self, stdscr: Any, row: int, col: int, width: int, entry: E, entry_idx: int
    ) -> None:
        """Highlight matches via chgat() after the line is drawn."""
        if entry_idx >= len(self._search_cache) or self._search_cache[entry_idx] == 0:
            return
        prefix_len = 2  # "> " / "* " / "  " marker drawn before entry.raw
        global_offset = self._search_prefix[entry_idx - 1] if entry_idx > 0 else 0
        with contextlib.suppress(_curses().error):
            for mi, m in enumerate(self._find_search_matches(entry)):
                is_current = global_offset + mi == self.search_match_idx
                attr = self._search_cur_attr if is_current else self._search_oth_attr
                start = col + prefix_len + m.start()
                if start >= col + width:
                    break
                n = min(col + prefix_len + m.end(), col + width) - start
                if n > 0:
                    stdscr.chgat(row, start, n, attr)

    def status_line(self) -> str:
        parts = [f"level:{self._level_spec[self.current_level].key}"]
        if self.filter_text:
            parts.append(f"filter:{self.filter_text}")
        if self.search_text:
            parts.append(f"search:{self.search_text}")
        if self.selected:
            parts.append(f"selected:{len(self.selected)}")

        if self.filter_mode:
            hints = "type to filter | Enter confirm | Esc cancel"
        elif self.search_mode:
            hints = "type to search | Enter confirm | Esc cancel"
        elif self.visual_mode:
            hints = "k/j/u/d select | g/G top/bottom | y copy | Esc exit visual"
        elif self.frozen:
            hints = "e unfreeze | v select | / search | k/j/u/d scroll | g/G top/bottom | y copy | q quit"
        else:
            hints = "k/j/u/d scroll | g/G top/bottom | f filter | / search | - = level | e freeze | c clear | y copy | q quit"
        return "  ".join(parts) + "  |  " + hints

    def _draw_status_bar(self, stdscr: Any) -> None:
        h, w = stdscr.getmaxyx()
        bar = self.status_msg or self.status_line()
        self.status_msg = ""
        self._put(stdscr, h - 1, 0, bar, w - 1, self._cp(YELLOW))

    def _draw(self, stdscr: Any) -> None:
        stdscr.erase()
        h, w = stdscr.getmaxyx()
        if h < 10 or w < 40:
            self._put(stdscr, 0, 0, "Terminal too small (need 40x10)", w - 1)
            stdscr.refresh()
            return

        panel_w = min(18, w // 5)
        filter_row = max(_FILTER_ROW, 4 + len(self.levels))
        self._draw_header(stdscr)
        self._draw_level_panel(stdscr, panel_w)
        self._draw_input_panel(
            stdscr, panel_w, filter_row, "FILTER", self.filter_text, self.filter_mode, (CYAN, GREEN)
        )
        self._draw_input_panel(
            stdscr,
            panel_w,
            filter_row + 3,
            "SEARCH",
            self.search_text,
            self.search_mode,
            (_SEARCH_INPUT, YELLOW),
        )
        self._draw_log_area(stdscr, panel_w)
        self._draw_status_bar(stdscr)
        stdscr.refresh()

    # ------------------------------------------------------------------
    # Keys
    # ------------------------------------------------------------------

    @staticmethod
    def _show_cursor(visible: bool) -> None:
        curses = _curses()
        with contextlib.suppress(curses.error):
            curses.curs_set(1 if visible else 0)

    def handle_key(self, key: int) -> bool:
        """Apply one key press; return ``False`` to quit."""
        if self.filter_mode:
            return self._handle_filter_key(key)
        if self.search_mode:
            return self._handle_search_key(key)
        if self.visual_mode:
            return self._handle_visual_key(key)
        if key == ord("q"):
            return False
        if self._handle_shared_key(key):
            return True
        if self.frozen:
            self._handle_frozen_key(key)
        else:
            self._handle_live_key(key)
        return True

    def _handle_shared_key(self, key: int) -> bool:
        """Keys that behave the same live and frozen."""
        if key == ord("f"):
            self.filter_mode = True
            self._show_cursor(True)
        elif key == ord("/"):
            self.search_mode = True
            self._show_cursor(True)
        elif key == ord("n") and self.search_text:
            self._search_step(1)
        elif key == ord("N") and self.search_text:
            self._search_step(-1)
        elif key == ord("-"):
            self._cycle_level(-1)
        elif key == ord("="):
            self._cycle_level(1)
        else:
            return False
        return True

    def _handle_live_key(self, key: int) -> None:
        curses = _curses()
        half = self._visible_log_h // 2
        if key == ord("e"):
            self._freeze()
        elif key == ord("c"):
            self._clear_logs()
            self.status_msg = "  Logs cleared"
        elif key == ord("y"):
            self._copy_visible_logs()
        elif key in (curses.KEY_UP, ord("k")):
            self._scroll_up(1)
        elif key in (curses.KEY_DOWN, ord("j")):
            self._scroll_down(1)
        elif key == curses.KEY_PPAGE:
            self._scroll_up(10)
        elif key == curses.KEY_NPAGE:
            self._scroll_down(self._visible_log_h)
        elif key == ord("u"):
            self._scroll_up(half)
        elif key == ord("d"):
            self._scroll_down(half)
        elif key == ord("g"):
            self.log_top = 0
            self.auto_scroll = False
        elif key == ord("G"):
            self.log_top = self._bottom()
            self.auto_scroll = True

    def _scroll_up(self, n: int) -> None:
        self.log_top = max(0, self.log_top - n)
        self.auto_scroll = False

    def _scroll_down(self, n: int) -> None:
        """Move down *n* rows; reaching the bottom re-enables follow mode."""
        bottom = self._bottom()
        self.log_top = min(self.log_top + n, bottom)
        self.auto_scroll = self.log_top >= bottom

    def _handle_frozen_key(self, key: int) -> None:
        curses = _curses()
        last = max(0, len(self._get_display_list()) - 1)
        half = self._visible_log_h // 2
        if key == ord("e"):
            self._unfreeze()
        elif key == ord("v"):
            self._enter_visual_mode()
        elif key == ord("y"):
            self._copy_frozen_at_cursor()
        elif key == ord("c"):
            self._clear_logs()
            self._unfreeze()
            self.status_msg = "  Logs cleared"
        elif key in (curses.KEY_UP, ord("k")):
            self._move_cursor(self.cursor - 1, last)
        elif key in (curses.KEY_DOWN, ord("j")):
            self._move_cursor(self.cursor + 1, last)
        elif key == ord("g"):
            self.cursor = 0
            self.log_top = 0
        elif key == ord("G"):
            self._move_cursor(last, last)
        elif key == ord("u"):
            self._move_cursor(self.cursor - half, last)
        elif key == ord("d"):
            self._move_cursor(self.cursor + half, last)

    def _move_cursor(self, target: int, last: int) -> None:
        self.cursor = max(0, min(target, last))
        self._ensure_cursor_visible()

    def _handle_visual_key(self, key: int) -> bool:
        curses = _curses()
        max_idx = len(self._get_display_list()) - 1
        half = self._visible_log_h // 2

        if key in (_ESC, ord("v")):  # leave visual, stay frozen
            self._exit_visual_mode()
        elif key == ord("e"):  # leave visual AND unfreeze
            self._exit_visual_mode()
            self._unfreeze()
        elif key == ord("f"):
            self._exit_visual_mode()
            self.filter_mode = True
            self._show_cursor(True)
        elif key in (ord("/"), ord("n")) and self.search_text:
            self._search_step(1)
        elif key == ord("N") and self.search_text:
            self._search_step(-1)
        elif key == ord("y"):
            self._copy_selected()
            self._exit_visual_mode()
        else:
            moves = {
                ord("j"): self.cursor + 1,
                curses.KEY_DOWN: self.cursor + 1,
                ord("k"): self.cursor - 1,
                curses.KEY_UP: self.cursor - 1,
                ord("g"): 0,
                ord("G"): max_idx,
                ord("u"): self.cursor - half,
                ord("d"): self.cursor + half,
            }
            if key in moves:
                self.cursor = max(0, min(moves[key], max_idx))
                self._rebuild_selection()

        self._ensure_cursor_visible()
        return True

    def _handle_filter_key(self, key: int) -> bool:
        curses = _curses()
        if key == _ESC:
            self.filter_mode = False
            self._show_cursor(False)
        elif key == curses.KEY_ENTER or key in _ENTER_KEYS:
            self.filter_mode = False
            self._show_cursor(False)
            self._refresh_snapshot()
            self.status_msg = (
                f"  Filter: {self.filter_text}" if self.filter_text else "  Filter cleared"
            )
        elif key == curses.KEY_BACKSPACE or key in _BACKSPACE_KEYS:
            if self.filter_text:
                self.filter_text = self.filter_text[:-1]
                self._refresh_snapshot()
                if not self.filter_text:
                    self.status_msg = "  Filter cleared"
        elif 32 <= key < 127:
            self.filter_text += chr(key)
            self._refresh_snapshot()
        return True

    def _handle_search_key(self, key: int) -> bool:
        curses = _curses()
        if key == _ESC:
            self.search_mode = False
            self.search_match_idx = -1
            self.search_total = 0
            self._show_cursor(False)
        elif key == curses.KEY_ENTER or key in _ENTER_KEYS:
            self.search_mode = False
            self._show_cursor(False)
            self.search_match_idx = -1
            if self.search_text:
                self._search_step(1)
            else:
                self.search_total = 0
        elif key == curses.KEY_BACKSPACE or key in _BACKSPACE_KEYS:
            if self.search_text:
                self.search_text = self.search_text[:-1]
                self.search_match_idx = -1
                self.search_total = 0
                if self.search_text:
                    self._search_step(1)
                else:
                    self.status_msg = "  Search cleared"
        elif 32 <= key < 127:
            self.search_text += chr(key)
            self.search_match_idx = -1
            self.search_total = 0
            self._search_step(1)
        return True

    # ------------------------------------------------------------------
    # Search / freeze / visual
    # ------------------------------------------------------------------

    def _search_step(self, direction: int) -> None:
        """Go to the next (+1) / previous (-1) match, preferring visible ones."""
        display = self._get_display_list()
        if not display or not self.search_text:
            return

        all_matches = [
            li for li, entry in enumerate(display) for _ in self._find_search_matches(entry)
        ]
        if not all_matches:
            self.search_total = 0
            self.status_msg = "  No matches found"
            return

        n = len(all_matches)
        self.search_total = n
        vh = self._visible_log_h
        vis_top, vis_bot = self.log_top, self.log_top + vh
        cur = self.search_match_idx

        # 1) A match inside the visible window, without wrapping around.
        for off in range(1, n):
            idx = (cur + direction * off) % n
            if (idx <= cur) if direction > 0 else (idx >= cur):
                break
            if vis_top <= all_matches[idx] < vis_bot:
                self.search_match_idx = idx
                self.status_msg = f"  Match {idx + 1}/{n}"
                return

        # 2) Otherwise jump to the neighbouring match and centre it.
        idx = (cur + direction) % n
        self.search_match_idx = idx
        self.log_top = max(0, min(all_matches[idx] - vh // 2, len(display) - vh))
        self.auto_scroll = False
        self.status_msg = f"  Match {idx + 1}/{n}"

    def _freeze(self) -> None:
        self.frozen = True
        with self._log_lock:
            self._frozen_all = list(self.logs)
        self._snapshot = [e for e in self._frozen_all if self.passes(e)]
        display = self._snapshot
        vh = self._visible_log_h
        if display:
            self.cursor = min(self.log_top + vh // 2, len(display) - 1)
            self.log_top = max(0, self.cursor - vh // 2)
        else:
            self.cursor = 0
            self.log_top = 0
        self._show_cursor(True)
        self.status_msg = "  [FROZEN]"

    def _unfreeze(self) -> None:
        self.frozen = False
        self._snapshot = None
        self._frozen_all = []
        self.visual_mode = False
        self.selected.clear()
        self._show_cursor(False)
        self.status_msg = "  Resumed live"

    def _enter_visual_mode(self) -> None:
        if not self._get_display_list():
            return
        self.visual_mode = True
        self.visual_anchor = self.cursor
        self.selected = {self.cursor}
        self.status_msg = "  [VISUAL] k/j select lines"

    def _exit_visual_mode(self) -> None:
        self.visual_mode = False
        self.selected.clear()
        self.status_msg = "  Exited visual"

    def _rebuild_selection(self) -> None:
        lo, hi = sorted((self.visual_anchor, self.cursor))
        n = len(self._get_display_list())
        self.selected = {i for i in range(lo, hi + 1) if i < n}

    def _ensure_cursor_visible(self) -> None:
        vh = self._visible_log_h
        if self.cursor < self.log_top:
            self.log_top = self.cursor
        elif self.cursor >= self.log_top + vh:
            self.log_top = self.cursor - vh + 1

    def _refresh_snapshot(self) -> None:
        """Re-apply level/filter to the frozen view (no new lines are pulled in)."""
        if not self.frozen:
            return
        self._snapshot = [e for e in self._frozen_all if self.passes(e)]
        if self.cursor >= len(self._snapshot):
            self.cursor = max(0, len(self._snapshot) - 1)

    # ------------------------------------------------------------------
    # Clipboard
    # ------------------------------------------------------------------

    def _copy(self, lines: list[str], ok: str, empty: str) -> None:
        if not lines:
            self.status_msg = empty
        elif copy_to_clipboard("\n".join(lines)):
            self.status_msg = ok
        else:
            self.status_msg = "  Copy failed"

    def _copy_selected(self) -> None:
        display = self._get_display_list()
        lines = [display[i].raw.rstrip() for i in sorted(self.selected) if i < len(display)]
        self._copy(lines, f"  Copied {len(lines)} lines to clipboard", "  No lines selected")

    def _copy_frozen_at_cursor(self) -> None:
        display = self._get_display_list()
        if self.cursor < len(display):
            self._copy([display[self.cursor].raw.rstrip()], f"  Copied line {self.cursor + 1}", "")

    def _copy_visible_logs(self) -> None:
        lines = [e.raw.rstrip() for e in self._get_display_list()]
        self._copy(lines, f"  Copied {len(lines)} lines to clipboard", "  No logs to copy")

    # ------------------------------------------------------------------
    # Source / lifecycle
    # ------------------------------------------------------------------

    def _open_source(self) -> Iterable[str]:
        if self._lines is not None:
            return self._lines
        assert self.command is not None
        self._process = spawn(
            self.command, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=0
        )
        assert self._process.stdout is not None
        return iter_lines(self._process.stdout)

    def _read(self, lines: Iterable[str]) -> None:
        try:
            for line in lines:
                if self._stop_event.is_set():
                    break
                entry = self.spec.parse_line(line)
                if entry is not None:
                    self._entry_queue.put(entry)
        except Exception:  # noqa: BLE001 - a dying child must not kill the UI
            log.debug("log reader stopped", exc_info=True)
        finally:
            self._entry_queue.put(None)

    def process_entries(self) -> None:
        """Move everything the reader queued into the ring buffer."""
        while True:
            try:
                entry = self._entry_queue.get_nowait()
            except queue.Empty:
                break
            if entry is None:
                break
            with self._log_lock:
                self.logs.append(entry)

    def _stop(self) -> None:
        self._stop_event.set()
        proc = self._process
        if proc is None or proc.poll() is not None:
            return
        proc.terminate()
        try:
            proc.wait(timeout=2)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()

    def run(self) -> None:
        """Start the source, run the UI until ``q``/Ctrl-C, then stop the child."""
        ensure_curses_available()
        curses = _curses()
        source = self._open_source()
        threading.Thread(target=self._read, args=(source,), daemon=True).start()
        try:
            curses.wrapper(self._main_loop)
        except KeyboardInterrupt:
            pass  # wrapper() already restored the terminal
        finally:
            self._stop()

    def _main_loop(self, stdscr: Any) -> None:
        curses = _curses()
        self._show_cursor(False)
        self._init_colors()
        curses.set_escdelay(50)
        stdscr.timeout(100)

        while True:
            self.process_entries()
            self._draw(stdscr)
            try:
                key = stdscr.get_wch()
            except curses.error:
                continue
            if isinstance(key, str):
                key = ord(key)
            if not self.handle_key(key):
                break
