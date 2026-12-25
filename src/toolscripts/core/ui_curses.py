"""Curses-based interactive selection UIs.

Two reusable pickers cover the vast majority of "let the user pick from a
list" needs in toolscripts. **Use these by default — do not roll your own
curses code** unless your command genuinely needs an application-level TUI
(see "When to roll your own" below).

Public API
----------

``select_one(title, items, *, default_index=None) -> int | None``
    Pick **one** item. Returns the chosen index, or ``None`` if the user
    cancels (``q`` / Esc). Used by e.g. ``aido-models``.

``select_many(title, items, *, preselected=None, disabled=None) -> list[int] | None``
    Pick **zero or more** items. Returns the list of chosen indices (may be
    empty), or ``None`` if the user cancels. Supports preselected items
    (``preselected: list[bool]``) and disabled items
    (``disabled: set[int]`` — rendered dimmed and unselectable). Used by e.g.
    ``agents-setup``.

``browse_commands(...)``
    Two-pane drill-down browser for hierarchies of commands (used by
    ``toolscripts-list -i``). Specialized — most commands won't need this.

Decision tree for new commands
------------------------------

When you need user input from a list:

1. "Pick exactly one of these N options" → ``select_one``
2. "Pick any subset of these N options" → ``select_many``
3. "Pick from a tree of categories → items" → ``browse_commands``
4. None of the above (e.g. live-updating list, background workers, run
   actions and stay in the UI) → see "When to roll your own".

The legacy names ``single_select`` and ``multi_select`` are kept as aliases
for backwards compatibility. New code should use ``select_one`` /
``select_many``.

When to roll your own
---------------------

Write a custom curses loop (like ``commands/ai/npm_tools.py``) only when:

- you need to refresh the screen on a timer (e.g. background worker results),
- you need to invoke external commands without leaving the picker,
- you need a non-list layout (multi-pane, tabular columns, status bars).

Otherwise, please reuse ``select_one`` / ``select_many`` so every command's
picker behaves the same way (same keys: ``j``/``k`` or arrows to move,
``Space`` to toggle in multi-select, ``Enter`` to confirm, ``q``/Esc to
cancel).

Platform notes
--------------

On Windows the standard library does not ship the ``curses`` module; install
``windows-curses`` (e.g. ``pip install windows-curses``) to enable this UI.
"""

from __future__ import annotations

import contextlib
import sys
from collections.abc import Callable
from typing import NamedTuple

from toolscripts.core import colors

colors.enable_windows_ansi()


class BrowseEntry(NamedTuple):
    """A single command exposed to ``browse_commands``."""

    name: str
    group: str
    summary: str


def ensure_curses_available() -> None:
    """Exit with a friendly message when the ``curses`` module is missing.

    Public so that command modules with their own curses loops can reuse
    the same error handling as the shared pickers.
    """
    try:
        import curses  # noqa: F401

        return
    except ImportError:
        from toolscripts.core.log import get_logger

        log = get_logger(__name__)
        if sys.platform == "win32":
            log.error(
                "curses is not available on Windows by default. "
                "Install it with: pip install windows-curses"
            )
        else:
            log.error("curses module is not available on this Python build")
        sys.exit(1)


def stdin_is_terminal(title: str) -> bool:
    """Whether a picker can read keys; logs an error naming ``title`` if not."""
    if sys.stdin.isatty():
        return True
    from toolscripts.core.log import get_logger

    get_logger(__name__).error("cannot show picker %r: stdin is not a terminal", title)
    return False


_ensure_curses_available = ensure_curses_available  # legacy private alias


def select_many(
    title: str,
    items: list[str],
    *,
    preselected: list[bool] | None = None,
    disabled: set[int] | None = None,
    selected_color: int = 5,
) -> list[int] | None:
    """Show a multi-select picker; return the chosen indices, or ``None`` on cancel.

    Keys: ``j``/``k`` or arrows to move, ``Space`` to toggle, ``a`` to select
    all / none, ``Enter`` to confirm, ``q`` or Esc to cancel. Items in
    ``disabled`` are rendered dimmed and cannot be toggled.
    """
    ensure_curses_available()
    import curses

    def _run(stdscr: curses.window) -> list[int] | None:
        return _multi_select_impl(
            stdscr,
            title,
            items,
            preselected,
            disabled,
            selected_color,
        )

    return curses.wrapper(_run)


def select_one(
    title: str,
    items: list[str],
    *,
    default_index: int | None = None,
) -> int | None:
    """Show a single-select picker; return the chosen index, or ``None`` on cancel.

    Keys: ``j``/``k`` or arrows to move, ``Enter`` to confirm, ``q`` or Esc
    to cancel. ``default_index`` highlights one item on entry. Without a
    terminal on stdin (pipe, cron) it logs an error and returns ``None``:
    curses would otherwise spin forever on EOF.
    """
    if not stdin_is_terminal(title):
        return None
    ensure_curses_available()
    import curses

    def _run(stdscr: curses.window) -> int | None:
        return _single_select_impl(stdscr, title, items, default_index)

    return curses.wrapper(_run)


# Legacy aliases — kept so existing imports keep working. New code should use
# ``select_one`` / ``select_many``.
single_select = select_one
multi_select = select_many


# ---------------------------------------------------------------------------
# Multi-select with per-item help footer
# ---------------------------------------------------------------------------


def select_many_help(
    title: str,
    items: list[str],
    helps: list[str],
    *,
    preselected: list[bool] | None = None,
    disabled: set[int] | None = None,
    selected_color: int = 5,
    tags: list[str | None] | None = None,
) -> list[int] | None:
    """Show a multi-select picker with a per-item help footer.

    Behaves like :func:`select_many`, but the ``helps`` entry of the
    highlighted item is word-wrapped and shown at the bottom of the screen.
    Optional ``tags`` are rendered in green in a shared column just past the
    widest item label — use them for
    per-item status such as ``"installed"``. Returns the chosen indices, or
    ``None`` on cancel.
    """
    ensure_curses_available()
    import curses

    def _run(stdscr: curses.window) -> list[int] | None:
        return _multi_select_help_impl(
            stdscr, title, items, helps, preselected, disabled, selected_color, tags
        )

    return curses.wrapper(_run)


def _multi_select_help_impl(
    stdscr,
    title: str,
    items: list[str],
    helps: list[str],
    preselected: list[bool] | None,
    disabled: set[int] | None,
    selected_color: int,
    tags: list[str | None] | None,
) -> list[int] | None:
    import curses

    curses.curs_set(0)
    curses.use_default_colors()
    curses.init_pair(1, curses.COLOR_CYAN, -1)
    curses.init_pair(2, curses.COLOR_RED, -1)
    curses.init_pair(3, curses.COLOR_YELLOW, -1)
    curses.init_pair(4, curses.COLOR_WHITE, -1)
    curses.init_pair(5, curses.COLOR_GREEN, -1)

    disabled = disabled or set()
    selected = list(preselected) if preselected is not None else [False] * len(items)
    for i in disabled:
        selected[i] = False

    cursor = 0
    all_label = "Select All / Deselect All"
    total = 1 + len(items)
    enabled_count = len(items) - len(disabled)

    # Footer layout (from the bottom up): 1 margin, count line, 1 blank,
    # HELP_LINES of help text, 1 blank separating the list.
    HELP_LINES = 3
    FOOTER_ROWS = HELP_LINES + 5
    body_row = 4

    def next_enabled(pos: int, direction: int) -> int:
        candidate = (pos + direction) % total
        for _ in range(total):
            if candidate == 0 or candidate - 1 not in disabled:
                return candidate
            candidate = (candidate + direction) % total
        return 0

    def prev_enabled_tail() -> int:
        return next_enabled(0, -1)

    top = 0

    def draw() -> None:
        nonlocal top
        stdscr.clear()
        height, width = stdscr.getmaxyx()
        stdscr.addstr(0, 0, title, curses.A_BOLD)
        hint = "j/k move | Space toggle | a all/none | gg/G top/bottom | Enter/o confirm | q quit"
        stdscr.addstr(2, 0, hint, curses.color_pair(3))

        list_h = max(1, height - body_row - FOOTER_ROWS)
        if cursor < top:
            top = cursor
        elif cursor >= top + list_h:
            top = cursor - list_h + 1

        visible = range(top, min(top + list_h, total))
        # Tags share one column, just past the widest label.
        tag_col = max((len(f"  [x]  {item}") for item in items), default=0) + 2
        row = body_row
        for idx in visible:
            if idx == 0:
                enabled_sel = [s for i, s in enumerate(selected) if i not in disabled]
                all_selected = bool(enabled_sel) and all(enabled_sel)
                marker = "[x]" if all_selected else "[ ]"
                attr = curses.A_REVERSE if cursor == 0 else 0
                with contextlib.suppress(curses.error):
                    stdscr.addstr(row, 0, f"  {marker}  {all_label}", attr | curses.color_pair(1))
                row += 1
                with contextlib.suppress(curses.error):
                    stdscr.addstr(row, 0, "  " + "-" * min(40, width - 2), curses.color_pair(1))
                row += 1
            else:
                i = idx - 1
                item = items[i]
                tag = (tags or [None] * len(items))[i]
                is_disabled = i in disabled
                if is_disabled:
                    marker = "[-]"
                    attr = curses.A_DIM
                    color = 0
                else:
                    marker = "[x]" if selected[i] else "[ ]"
                    attr = curses.A_REVERSE if cursor == idx else 0
                    color = (
                        curses.color_pair(selected_color) if selected[i] else curses.color_pair(4)
                    )
                label = f"  {marker}  {item}"
                with contextlib.suppress(curses.error):
                    stdscr.addstr(row, 0, label[: width - 1], attr | color)
                if tag:
                    with contextlib.suppress(curses.error):
                        tag_x = min(tag_col, width - 1)
                        max_tag = max(1, width - tag_x - 1)
                        stdscr.addstr(row, tag_x, tag[:max_tag], curses.color_pair(5))
                row += 1

        # Help footer: show the description of the highlighted item.
        help_text = ""
        if 0 <= cursor - 1 < len(helps):
            help_text = helps[cursor - 1]
        wrapped = _wrap_text(help_text, max(1, width - 2))[:HELP_LINES]
        help_top = height - 5 - HELP_LINES
        for i in range(HELP_LINES):
            text = wrapped[i] if i < len(wrapped) else ""
            with contextlib.suppress(curses.error):
                stdscr.addstr(help_top + i, 1, text[: width - 2], curses.color_pair(1))

        count = sum(1 for i, s in enumerate(selected) if s and i not in disabled)
        with contextlib.suppress(curses.error):
            stdscr.addstr(
                height - 2,
                0,
                f"  {count}/{enabled_count} selected",
                curses.color_pair(3),
            )

        stdscr.refresh()

    while True:
        draw()
        key = stdscr.getch()

        if key == curses.KEY_UP or key == ord("k"):
            cursor = next_enabled(cursor, -1)
        elif key == curses.KEY_DOWN or key == ord("j"):
            cursor = next_enabled(cursor, 1)
        elif key == ord("g"):
            key2 = stdscr.getch()
            if key2 == ord("g"):
                cursor = 0
        elif key == ord("G"):
            cursor = prev_enabled_tail()
        elif key == ord(" "):
            if cursor == 0:
                enabled_sel = [s for i, s in enumerate(selected) if i not in disabled]
                new_val = not (bool(enabled_sel) and all(enabled_sel))
                selected = [new_val if i not in disabled else False for i in range(len(items))]
            elif cursor - 1 not in disabled:
                selected[cursor - 1] = not selected[cursor - 1]
        elif key == ord("a"):
            enabled_sel = [s for i, s in enumerate(selected) if i not in disabled]
            new_val = not (bool(enabled_sel) and all(enabled_sel))
            selected = [new_val if i not in disabled else False for i in range(len(items))]
        elif key in (curses.KEY_ENTER, 10, 13) or key == ord("o"):
            return [i for i, s in enumerate(selected) if s and i not in disabled]
        elif key in (ord("q"), 27):
            return None


def _single_select_impl(
    stdscr,
    title: str,
    items: list[str],
    default_index: int | None,
) -> int | None:
    import curses

    curses.curs_set(0)
    curses.use_default_colors()
    curses.init_pair(1, curses.COLOR_CYAN, -1)
    curses.init_pair(2, curses.COLOR_GREEN, -1)
    curses.init_pair(3, curses.COLOR_YELLOW, -1)
    curses.init_pair(4, curses.COLOR_WHITE, -1)

    cursor = default_index if default_index is not None else 0
    cursor = max(0, min(cursor, len(items) - 1))
    top = 0

    def draw() -> None:
        nonlocal top
        stdscr.clear()
        stdscr.addstr(0, 0, title, curses.A_BOLD)
        hint = "j/k move | gg/G top/bottom | Enter/o confirm | q quit"
        stdscr.addstr(2, 0, hint, curses.color_pair(3))

        height, width = stdscr.getmaxyx()
        body_row = 4
        list_h = height - body_row - 1

        if cursor < top:
            top = cursor
        elif cursor >= top + list_h:
            top = cursor - list_h + 1

        for i in range(min(list_h, len(items) - top)):
            idx = top + i
            item = items[idx]
            marker = ">" if idx == cursor else " "
            attr = curses.A_BOLD | curses.A_REVERSE if idx == cursor else 0
            color = curses.color_pair(2) if idx == cursor else curses.color_pair(4)
            with contextlib.suppress(curses.error):
                text = f"  {marker}  {item}"[: width - 1]
                stdscr.addstr(body_row + i, 0, text, attr | color)

        stdscr.refresh()

    while True:
        draw()
        key = stdscr.getch()

        if key == curses.KEY_UP or key == ord("k"):
            cursor = max(0, cursor - 1)
        elif key == curses.KEY_DOWN or key == ord("j"):
            cursor = min(len(items) - 1, cursor + 1)
        elif key == ord("g"):
            key2 = stdscr.getch()
            if key2 == ord("g"):
                cursor = 0
        elif key == ord("G"):
            cursor = len(items) - 1
        elif key in (curses.KEY_ENTER, 10, 13) or key == ord("o"):
            return cursor
        elif key in (ord("q"), 27):
            return None


def _multi_select_impl(
    stdscr,
    title: str,
    items: list[str],
    preselected: list[bool] | None,
    disabled: set[int] | None,
    selected_color: int,
) -> list[int] | None:
    import curses

    curses.curs_set(0)
    curses.use_default_colors()
    curses.init_pair(1, curses.COLOR_CYAN, -1)
    curses.init_pair(2, curses.COLOR_RED, -1)
    curses.init_pair(3, curses.COLOR_YELLOW, -1)
    curses.init_pair(4, curses.COLOR_WHITE, -1)
    curses.init_pair(5, curses.COLOR_GREEN, -1)

    disabled = disabled or set()
    selected = list(preselected) if preselected is not None else [False] * len(items)
    for i in disabled:
        selected[i] = False

    cursor = 0
    all_label = "Select All / Deselect All"
    total = 1 + len(items)
    enabled_count = len(items) - len(disabled)

    def next_enabled(pos: int, direction: int) -> int:
        candidate = (pos + direction) % total
        for _ in range(total):
            if candidate == 0 or candidate - 1 not in disabled:
                return candidate
            candidate = (candidate + direction) % total
        return 0

    def prev_enabled_tail() -> int:
        return next_enabled(0, -1)

    top = 0

    def draw() -> None:
        nonlocal top
        stdscr.clear()
        stdscr.addstr(0, 0, title, curses.A_BOLD)
        hint = "j/k move | Space toggle | a all/none | gg/G top/bottom | Enter/o confirm | q quit"
        stdscr.addstr(2, 0, hint, curses.color_pair(3))

        height, width = stdscr.getmaxyx()
        body_row = 4
        list_h = height - body_row - 3

        if cursor < top:
            top = cursor
        elif cursor >= top + list_h:
            top = cursor - list_h + 1

        visible = range(top, min(top + list_h, total))
        row = body_row
        for idx in visible:
            if idx == 0:
                enabled_sel = [s for i, s in enumerate(selected) if i not in disabled]
                all_selected = bool(enabled_sel) and all(enabled_sel)
                marker = "[x]" if all_selected else "[ ]"
                attr = curses.A_REVERSE if cursor == 0 else 0
                with contextlib.suppress(curses.error):
                    stdscr.addstr(row, 0, f"  {marker}  {all_label}", attr | curses.color_pair(1))
                row += 1
                with contextlib.suppress(curses.error):
                    stdscr.addstr(row, 0, "  " + "-" * min(40, width - 2), curses.color_pair(1))
                row += 1
            else:
                i = idx - 1
                item = items[i]
                is_disabled = i in disabled
                if is_disabled:
                    marker = "[-]"
                    attr = curses.A_DIM
                    color = 0
                else:
                    marker = "[x]" if selected[i] else "[ ]"
                    attr = curses.A_REVERSE if cursor == idx else 0
                    color = (
                        curses.color_pair(selected_color) if selected[i] else curses.color_pair(4)
                    )
                with contextlib.suppress(curses.error):
                    stdscr.addstr(row, 0, f"  {marker}  {item}"[: width - 1], attr | color)
                row += 1

        count = sum(1 for i, s in enumerate(selected) if s and i not in disabled)
        with contextlib.suppress(curses.error):
            stdscr.addstr(
                height - 2,
                0,
                f"  {count}/{enabled_count} selected",
                curses.color_pair(3),
            )

        stdscr.refresh()

    while True:
        draw()
        key = stdscr.getch()

        if key == curses.KEY_UP or key == ord("k"):
            cursor = next_enabled(cursor, -1)
        elif key == curses.KEY_DOWN or key == ord("j"):
            cursor = next_enabled(cursor, 1)
        elif key == ord("g"):
            key2 = stdscr.getch()
            if key2 == ord("g"):
                cursor = 0
        elif key == ord("G"):
            cursor = prev_enabled_tail()
        elif key == ord(" "):
            if cursor == 0:
                enabled_sel = [s for i, s in enumerate(selected) if i not in disabled]
                new_val = not (bool(enabled_sel) and all(enabled_sel))
                selected = [new_val if i not in disabled else False for i in range(len(items))]
            elif cursor - 1 not in disabled:
                selected[cursor - 1] = not selected[cursor - 1]
        elif key == ord("a"):
            enabled_sel = [s for i, s in enumerate(selected) if i not in disabled]
            new_val = not (bool(enabled_sel) and all(enabled_sel))
            selected = [new_val if i not in disabled else False for i in range(len(items))]
        elif key in (curses.KEY_ENTER, 10, 13) or key == ord("o"):
            return [i for i, s in enumerate(selected) if s and i not in disabled]
        elif key in (ord("q"), 27):
            return None


# ---------------------------------------------------------------------------
# Two-pane drill-down browser
# ---------------------------------------------------------------------------


def browse_commands(
    title: str,
    entries: list[BrowseEntry],
    *,
    detail_provider: Callable[[BrowseEntry], str],
) -> BrowseEntry | None:
    """Show a two-pane drill-down browser; return the picked entry or ``None``.

    Layout
    ------
    Left pane shows the currently active list (groups at the top level, then
    commands within a chosen group). Right pane shows the on-demand detail
    text for the highlighted command — typically its ``--help`` output.

    Keys
    ----
    ``j`` / ``Down``     move selection down
    ``k`` / ``Up``       move selection up
    ``g``                jump to first
    ``G``                jump to last
    ``Enter`` / ``l``    drill into group / pick command
    ``h`` / ``Backspace`` / ``Esc``   back to parent (top level: quit)
    ``/``                start a search filter (Enter to apply, Esc to clear)
    ``q``                quit
    """
    ensure_curses_available()
    import curses

    if not entries:
        return None

    def _run(stdscr: curses.window) -> BrowseEntry | None:
        return _browse_commands_impl(stdscr, title, entries, detail_provider)

    return curses.wrapper(_run)


def _wrap_text(text: str, width: int) -> list[str]:
    """Word-wrap ``text`` to ``width``, preserving blank lines."""
    if width <= 0:
        return []
    out: list[str] = []
    for raw_line in text.splitlines():
        if not raw_line.strip():
            out.append("")
            continue
        line = raw_line.rstrip()
        while len(line) > width:
            cut = line.rfind(" ", 0, width)
            if cut <= 0:
                cut = width
            out.append(line[:cut])
            line = line[cut:].lstrip()
        out.append(line)
    return out


def _browse_commands_impl(
    stdscr,
    title: str,
    entries: list[BrowseEntry],
    detail_provider: Callable[[BrowseEntry], str],
) -> BrowseEntry | None:
    import curses

    with contextlib.suppress(curses.error):
        curses.curs_set(0)
    has_color = False
    with contextlib.suppress(curses.error):
        curses.use_default_colors()
        curses.init_pair(1, curses.COLOR_CYAN, -1)
        curses.init_pair(2, curses.COLOR_GREEN, -1)
        curses.init_pair(3, curses.COLOR_YELLOW, -1)
        curses.init_pair(4, -1, -1)
        curses.init_pair(5, curses.COLOR_MAGENTA, -1)
        has_color = True

    def cp(n: int) -> int:
        return curses.color_pair(n) if has_color else 0

    groups: dict[str, list[BrowseEntry]] = {}
    for entry in entries:
        groups.setdefault(entry.group, []).append(entry)
    for items in groups.values():
        items.sort(key=lambda e: e.name)
    group_names = sorted(groups)

    detail_cache: dict[str, list[str]] = {}
    last_detail_width = -1

    def get_detail_lines(entry: BrowseEntry, width: int) -> list[str]:
        nonlocal last_detail_width, detail_cache
        if width != last_detail_width:
            detail_cache = {}
            last_detail_width = width
        cached = detail_cache.get(entry.name)
        if cached is not None:
            return cached
        try:
            raw = detail_provider(entry)
        except Exception as exc:  # noqa: BLE001
            raw = f"(failed to load details: {exc})"
        lines = _wrap_text(raw or "(no details available)", width)
        detail_cache[entry.name] = lines
        return lines

    level = 0  # 0 = groups, 1 = commands within selected group
    cursor = [0, 0]
    top = [0, 0]
    selected_group: str | None = None
    search = ""
    search_active = False

    def current_items() -> list[str]:
        if level == 0:
            base = group_names
        else:
            base = [e.name for e in groups[selected_group]]  # type: ignore[index]
        if search:
            needle = search.lower()
            return [item for item in base if needle in item.lower()]
        return base

    def current_entry() -> BrowseEntry | None:
        if level != 1:
            return None
        items = current_items()
        if not items or cursor[1] >= len(items):
            return None
        name = items[cursor[1]]
        for e in groups[selected_group]:  # type: ignore[index]
            if e.name == name:
                return e
        return None

    def clamp_cursor() -> None:
        items = current_items()
        if not items:
            cursor[level] = 0
            top[level] = 0
            return
        cursor[level] = max(0, min(cursor[level], len(items) - 1))

    def draw() -> None:
        stdscr.erase()
        height, width = stdscr.getmaxyx()
        if height < 6 or width < 40:
            with contextlib.suppress(curses.error):
                stdscr.addstr(0, 0, "terminal too small")
            stdscr.refresh()
            return

        left_w = max(24, min(40, width // 3))
        right_x = left_w + 2
        right_w = width - right_x - 1

        crumbs = title
        if level == 1 and selected_group:
            crumbs = f"{title}  >  {selected_group}"
        with contextlib.suppress(curses.error):
            stdscr.addstr(0, 0, crumbs[: width - 1], curses.A_BOLD | cp(1))

        if search_active:
            hint = f"/search: {search}_  (Enter apply, Esc clear)"
        elif level == 0:
            hint = "j/k move  Enter open  / search  q quit"
        else:
            hint = "j/k move  Enter help  h back  / search  q quit"
        with contextlib.suppress(curses.error):
            stdscr.addstr(1, 0, hint[: width - 1], cp(3))

        with contextlib.suppress(curses.error):
            stdscr.hline(2, 0, curses.ACS_HLINE, width)

        list_top = 3
        list_h = height - list_top - 1
        items = current_items()

        if cursor[level] < top[level]:
            top[level] = cursor[level]
        elif cursor[level] >= top[level] + list_h:
            top[level] = cursor[level] - list_h + 1

        for i in range(list_h):
            idx = top[level] + i
            if idx >= len(items):
                break
            label = items[idx]
            attr = curses.A_REVERSE if idx == cursor[level] else 0
            if level == 0:
                count = len(groups[label])
                text = f"  {label}  ({count})"
                color = cp(5)
            else:
                text = f"  {label}"
                color = cp(2)
            with contextlib.suppress(curses.error):
                stdscr.addstr(list_top + i, 0, text[:left_w].ljust(left_w), attr | color)

        with contextlib.suppress(curses.error):
            stdscr.vline(list_top, left_w + 1, curses.ACS_VLINE, list_h)

        if level == 1:
            entry = current_entry()
            if entry is not None:
                with contextlib.suppress(curses.error):
                    stdscr.addstr(
                        list_top,
                        right_x,
                        entry.name[:right_w],
                        curses.A_BOLD | cp(2),
                    )
                if entry.summary:
                    summary_lines = _wrap_text(entry.summary, right_w)
                    for i, line in enumerate(summary_lines[: max(0, list_h - 3)]):
                        with contextlib.suppress(curses.error):
                            stdscr.addstr(list_top + 1 + i, right_x, line, cp(4))
                    detail_offset = 1 + len(summary_lines[: max(0, list_h - 3)]) + 1
                else:
                    detail_offset = 2
                detail_lines = get_detail_lines(entry, right_w)
                for i, line in enumerate(detail_lines[: list_h - detail_offset]):
                    with contextlib.suppress(curses.error):
                        stdscr.addstr(
                            list_top + detail_offset + i,
                            right_x,
                            line,
                            cp(4),
                        )
        else:
            msg = "Pick a domain on the left, press Enter to drill in."
            with contextlib.suppress(curses.error):
                stdscr.addstr(list_top, right_x, msg[:right_w], cp(3))

        status = f"  {len(items)} item(s)"
        if search:
            status += f"  filter: {search!r}"
        with contextlib.suppress(curses.error):
            stdscr.addstr(height - 1, 0, status[: width - 1], cp(3))

        stdscr.refresh()

    while True:
        clamp_cursor()
        draw()
        key = stdscr.getch()

        if search_active:
            if key in (curses.KEY_ENTER, 10, 13):
                search_active = False
            elif key == 27:  # Esc
                search = ""
                search_active = False
            elif key in (curses.KEY_BACKSPACE, 127, 8):
                search = search[:-1]
            elif 32 <= key < 127:
                search += chr(key)
                cursor[level] = 0
                top[level] = 0
            continue

        if key in (ord("q"),):
            return None
        if key == 27:  # Esc at top level quits, otherwise go up a level
            if level == 0:
                return None
            level = 0
            search = ""
            continue
        if key in (curses.KEY_UP, ord("k")):
            cursor[level] = max(0, cursor[level] - 1)
        elif key in (curses.KEY_DOWN, ord("j")):
            items = current_items()
            cursor[level] = min(max(0, len(items) - 1), cursor[level] + 1)
        elif key in (curses.KEY_PPAGE,):
            cursor[level] = max(0, cursor[level] - 10)
        elif key in (curses.KEY_NPAGE,):
            items = current_items()
            cursor[level] = min(max(0, len(items) - 1), cursor[level] + 10)
        elif key == ord("g"):
            cursor[level] = 0
        elif key == ord("G"):
            items = current_items()
            cursor[level] = max(0, len(items) - 1)
        elif key in (curses.KEY_ENTER, 10, 13, ord("l"), curses.KEY_RIGHT):
            items = current_items()
            if not items:
                continue
            if level == 0:
                selected_group = items[cursor[0]]
                level = 1
                cursor[1] = 0
                top[1] = 0
                search = ""
            else:
                entry = current_entry()
                if entry is not None:
                    return entry
        elif key in (curses.KEY_BACKSPACE, 127, 8, ord("h"), curses.KEY_LEFT):
            if level == 1:
                level = 0
                search = ""
        elif key == ord("/"):
            search_active = True
            search = ""
            cursor[level] = 0
            top[level] = 0


# ---------------------------------------------------------------------------
# Document tree browser with preview
# ---------------------------------------------------------------------------


class DocNode:
    """A node in a document tree (directory or file)."""

    def __init__(
        self,
        name: str,
        *,
        is_dir: bool = False,
        parent: DocNode | None = None,
        content: str = "",
    ) -> None:
        self.name = name
        self.is_dir = is_dir
        self.parent = parent
        self.content = content
        self.children: list[DocNode] = []
        self.expanded = False

    @property
    def display(self) -> str:
        return self.name + ("/" if self.is_dir else "")


def browse_docs(
    title: str,
    root: DocNode,
    *,
    copy_to_clipboard: Callable[[str], bool] | None = None,
) -> DocNode | None:
    """Browse a document tree with a content preview pane.

    Returns the picked file node, or ``None`` on cancel.
    Pressing ``Enter`` on a file copies its content to the clipboard.
    """
    ensure_curses_available()
    import curses

    def _run(stdscr: curses.window) -> DocNode | None:
        return _browse_docs_impl(stdscr, title, root, copy_to_clipboard)

    return curses.wrapper(_run)


def _browse_docs_impl(
    stdscr,
    title: str,
    root: DocNode,
    copy_to_clipboard: Callable[[str], bool] | None,
) -> DocNode | None:
    import curses

    with contextlib.suppress(curses.error):
        curses.curs_set(0)
    has_color = False
    with contextlib.suppress(curses.error):
        curses.use_default_colors()
        curses.init_pair(1, curses.COLOR_CYAN, -1)
        curses.init_pair(2, curses.COLOR_GREEN, -1)
        curses.init_pair(3, curses.COLOR_YELLOW, -1)
        curses.init_pair(4, -1, -1)
        curses.init_pair(5, curses.COLOR_MAGENTA, -1)
        curses.init_pair(6, curses.COLOR_BLUE, -1)
        has_color = True

    def cp(n: int) -> int:
        return curses.color_pair(n) if has_color else 0

    root.expanded = True

    def visible_nodes() -> list[DocNode]:
        out: list[DocNode] = []

        def walk(node: DocNode) -> None:
            for child in node.children:
                out.append(child)
                if child.is_dir and child.expanded:
                    walk(child)

        walk(root)
        return out

    cursor = 0
    top = 0
    preview_scroll = 0
    search = ""
    search_active = False
    clipboard_msg = ""

    def clamp(val: int, lo: int, hi: int) -> int:
        return max(lo, min(val, hi))

    def draw() -> None:
        nonlocal clipboard_msg, cursor, top
        stdscr.erase()
        height, width = stdscr.getmaxyx()
        if height < 6 or width < 40:
            with contextlib.suppress(curses.error):
                stdscr.addstr(0, 0, "terminal too small")
            stdscr.refresh()
            return

        nodes = visible_nodes()
        if search:
            needle = search.lower()
            nodes = [n for n in nodes if needle in n.name.lower()]

        def _label_len(node: DocNode) -> int:
            d = 0
            p = node.parent
            while p is not None and p is not root:
                d += 1
                p = p.parent
            return d * 2 + len(node.display)

        max_label = max((_label_len(n) for n in nodes), default=0)
        left_w = max(24, min(max_label + 2, width - 20))
        right_x = left_w + 2
        right_w = width - right_x - 1

        with contextlib.suppress(curses.error):
            stdscr.addstr(0, 0, title[: width - 1], curses.A_BOLD | cp(1))

        if search_active:
            hint = f"/search: {search}_  (Enter apply, Esc clear)"
        else:
            hint = "j/k move  u/d scroll  Enter/o copy  h collapse  / search  q quit"
        with contextlib.suppress(curses.error):
            stdscr.addstr(1, 0, hint[: width - 1], cp(3))

        with contextlib.suppress(curses.error):
            stdscr.hline(2, 0, curses.ACS_HLINE, width)

        list_top = 3
        list_h = height - list_top - 1

        if nodes:
            cursor = clamp(cursor, 0, len(nodes) - 1)
        else:
            cursor = 0

        if cursor < top:
            top = cursor
        elif cursor >= top + list_h:
            top = cursor - list_h + 1

        for i in range(list_h):
            idx = top + i
            if idx >= len(nodes):
                break
            node = nodes[idx]
            depth = 0
            p = node.parent
            while p is not None and p is not root:
                depth += 1
                p = p.parent
            indent = "  " * depth
            label = f"{indent}{node.display}"
            attr = curses.A_REVERSE if idx == cursor else 0
            color = cp(5) if node.is_dir else cp(2)
            with contextlib.suppress(curses.error):
                stdscr.addstr(list_top + i, 0, label[:left_w].ljust(left_w), attr | color)

        with contextlib.suppress(curses.error):
            stdscr.vline(list_top, left_w + 1, curses.ACS_VLINE, list_h)

        if 0 <= cursor < len(nodes):
            node = nodes[cursor]
            if node.is_dir:
                msg = "Press Enter/l to expand, h to collapse."
                with contextlib.suppress(curses.error):
                    stdscr.addstr(list_top, right_x, msg[:right_w], cp(3))
            else:
                with contextlib.suppress(curses.error):
                    stdscr.addstr(
                        list_top,
                        right_x,
                        node.name[:right_w],
                        curses.A_BOLD | cp(2),
                    )
                content_lines = _wrap_text(node.content or "(empty file)", right_w)
                for i, line in enumerate(
                    content_lines[preview_scroll : preview_scroll + list_h - 1]
                ):
                    with contextlib.suppress(curses.error):
                        stdscr.addstr(list_top + 1 + i, right_x, line, cp(4))
                if len(content_lines) > list_h - 1:
                    pct = 100 * preview_scroll // max(1, len(content_lines) - list_h + 1)
                    scroll_hint = f"[{pct}%]"
                    with contextlib.suppress(curses.error):
                        stdscr.addstr(
                            height - 1,
                            right_x,
                            scroll_hint[:right_w],
                            cp(3),
                        )
        else:
            msg = "Pick a document on the left."
            with contextlib.suppress(curses.error):
                stdscr.addstr(list_top, right_x, msg[:right_w], cp(3))

        if clipboard_msg:
            with contextlib.suppress(curses.error):
                stdscr.addstr(height - 1, 0, clipboard_msg[: width - 1], curses.A_BOLD | cp(2))
            clipboard_msg = ""
        else:
            status = f"  {len(nodes)} item(s)"
            if search:
                status += f"  filter: {search!r}"
            with contextlib.suppress(curses.error):
                stdscr.addstr(height - 1, 0, status[: width - 1], cp(3))

        stdscr.refresh()

    while True:
        draw()
        key = stdscr.getch()

        nodes = visible_nodes()
        if search:
            needle = search.lower()
            nodes = [n for n in nodes if needle in n.name.lower()]

        if search_active:
            if key in (curses.KEY_ENTER, 10, 13):
                search_active = False
            elif key == 27:
                search = ""
                search_active = False
            elif key in (curses.KEY_BACKSPACE, 127, 8):
                search = search[:-1]
            elif 32 <= key < 127:
                search += chr(key)
                cursor = 0
                top = 0
            continue

        if key in (ord("q"),):
            return None
        if key == 27:
            return None
        if key in (curses.KEY_UP, ord("k")):
            cursor = max(0, cursor - 1)
            preview_scroll = 0
        elif key in (curses.KEY_DOWN, ord("j")):
            cursor = min(max(0, len(nodes) - 1), cursor + 1)
            preview_scroll = 0
        elif key in (curses.KEY_PPAGE,):
            cursor = max(0, cursor - 10)
            preview_scroll = 0
        elif key in (curses.KEY_NPAGE,):
            cursor = min(max(0, len(nodes) - 1), cursor + 10)
            preview_scroll = 0
        elif key == ord("u"):
            preview_scroll = max(0, preview_scroll - 3)
        elif key == ord("d"):
            preview_scroll += 3
        elif key == ord("g"):
            cursor = 0
            preview_scroll = 0
        elif key == ord("G"):
            cursor = max(0, len(nodes) - 1)
            preview_scroll = 0
        elif key in (curses.KEY_ENTER, 10, 13, ord("l"), ord("o"), curses.KEY_RIGHT):
            if 0 <= cursor < len(nodes):
                node = nodes[cursor]
                if node.is_dir:
                    node.expanded = not node.expanded
                else:
                    if copy_to_clipboard and node.content:
                        ok = copy_to_clipboard(node.content)
                        if ok:
                            clipboard_msg = f"  Copied: {node.name}"
                        else:
                            clipboard_msg = f"  Copy failed: {node.name}"
        elif key in (curses.KEY_BACKSPACE, 127, 8, ord("h"), curses.KEY_LEFT):
            if 0 <= cursor < len(nodes):
                node = nodes[cursor]
                target = node.parent
                if target is not None and target is not root:
                    if node.is_dir and node.expanded:
                        node.expanded = False
                    else:
                        target.expanded = False
                    visible = visible_nodes()
                    for i, n in enumerate(visible):
                        if n is target:
                            cursor = i
                            break
                    preview_scroll = 0
        elif key == ord("/"):
            search_active = True
            search = ""
            cursor = 0
            top = 0
