"""Curses "action browser": a list of runnable actions with a preview pane.

Used by ``uvcmd``, ``llamacmd``, ``graphifycmd`` and ``dockercmd``, which
used to carry four drifting copies of the same loop. Each action carries its
own handler, so there is no index- or name-based dispatch to get out of sync.

    from toolscripts.core.ui_actions import BrowserAction, action_browser

    action_browser(
        "dockercmd - docker command browser",
        [
            BrowserAction(
                name="List containers",
                handler=lambda: run(["docker", "container", "ls", "-a"]),
                command="docker container ls -a",
                description="Lists all containers.",
                examples=["docker ps -a"],
            ),
        ],
    )

Keys: ``j``/``k`` or arrows to move, ``gg``/``G`` top/bottom, PgUp/PgDn,
Enter to run, ``q``/Esc to quit. On Enter the TUI is suspended, the handler
runs in the normal terminal (so it may print, prompt, or open its own
``select_one``/``select_many`` picker), then "Press Enter to return" brings
the browser back. A handler exception is printed, Ctrl-C inside a handler
returns to the browser, and Ctrl-C in the browser itself quits it.
"""

from __future__ import annotations

import contextlib
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field

from toolscripts.core.ui_curses import _wrap_text, ensure_curses_available, stdin_is_terminal

_MAX_DESC_LINES = 5
_MAX_EXAMPLES = 3


@dataclass
class BrowserAction:
    name: str
    handler: Callable[[], object]
    command: str = ""
    description: str = ""
    examples: Sequence[str] = field(default_factory=tuple)
    group: str | None = None


@dataclass(frozen=True)
class Row:
    """One list row: a group header (``action is None``) or an action."""

    text: str
    action: int | None


def build_rows(actions: Sequence[BrowserAction]) -> list[Row]:
    """Flatten actions into rows, inserting a header before each new group.

    Groups appear in order of first use; ungrouped actions get no header.
    """
    order: list[str | None] = []
    for a in actions:
        if a.group not in order:
            order.append(a.group)
    rows: list[Row] = []
    for g in order:
        if g is not None:
            rows.append(Row(g, None))
        indent = "  " if g is not None else ""
        rows.extend(Row(f"{indent}{a.name}", i) for i, a in enumerate(actions) if a.group == g)
    return rows


def preview_lines(action: BrowserAction, width: int) -> list[tuple[str, str]]:
    """Preview pane content as ``(style, text)`` pairs; style is a color role."""
    inner = max(1, width - 6)
    out: list[tuple[str, str]] = []
    if action.command:
        out += [("label", "Command:"), ("command", f"  {action.command}")]
    if action.description:
        if out:
            out.append(("text", ""))
        desc = _wrap_text(action.description, inner)
        if len(desc) > _MAX_DESC_LINES:
            desc = desc[: _MAX_DESC_LINES - 1] + [desc[_MAX_DESC_LINES - 1].rstrip() + " …"]
        out.append(("label", "Description:"))
        out += [("text", f"  {line}") for line in desc]
    if action.examples:
        if out:
            out.append(("text", ""))
        out.append(("label", "Examples:"))
        out += [("example", f"    $ {ex}") for ex in list(action.examples)[:_MAX_EXAMPLES]]
    return out


def split_height(height: int, preview_needed: int) -> tuple[int, int]:
    """Return ``(list_rows, preview_rows)`` for a terminal ``height`` rows tall.

    Fixed chrome is 3 header rows + 1 status row (+1 separator when a preview
    is shown). The list always keeps at least 3 rows; the preview gets what
    it needs up to half the remaining space and disappears on tiny terminals.
    """
    body = max(0, height - 4)
    if preview_needed <= 0 or body < 3 + 2:
        return max(1, body), 0
    preview = min(preview_needed, (body - 1) // 2)
    if preview < 2:
        return max(1, body), 0
    return body - 1 - preview, preview


def action_browser(
    title: str,
    actions: Sequence[BrowserAction],
    *,
    status: Callable[[BrowserAction], str] | None = None,
    return_prompt: str = "Press Enter to return to the browser...",
) -> None:
    """Run the browser until the user quits. ``status`` adds text to the footer."""
    if not actions or not stdin_is_terminal(title):
        return
    ensure_curses_available()
    import curses

    with contextlib.suppress(KeyboardInterrupt):
        curses.wrapper(_loop, title, list(actions), status, return_prompt)


def _init_colors() -> None:
    import curses

    with contextlib.suppress(curses.error):
        curses.curs_set(0)
    curses.use_default_colors()
    for pair, fg in enumerate(
        (
            curses.COLOR_CYAN,
            curses.COLOR_GREEN,
            curses.COLOR_YELLOW,
            curses.COLOR_WHITE,
            curses.COLOR_MAGENTA,
        ),
        start=1,
    ):
        curses.init_pair(pair, fg, -1)


def _run_suspended(stdscr, action: BrowserAction, return_prompt: str) -> None:  # type: ignore[no-untyped-def]
    import curses

    curses.endwin()
    print(f"\n▶ {action.name}\n")
    try:
        action.handler()
    except KeyboardInterrupt:
        print("\ninterrupted")
    except Exception as exc:  # noqa: BLE001 - show and return to the browser
        print(f"\nError: {exc}")
    with contextlib.suppress(EOFError, KeyboardInterrupt):
        input(f"\n{return_prompt}")
    # Handlers may open their own curses.wrapper (select_one/...), whose
    # initscr()/endwin() clobber our saved mode — re-apply everything.
    curses.noecho()
    curses.cbreak()
    stdscr.keypad(True)
    _init_colors()
    stdscr.clearok(True)
    stdscr.refresh()


def _loop(stdscr, title, actions, status, return_prompt) -> None:  # type: ignore[no-untyped-def]
    import curses

    _init_colors()
    roles = {
        "title": curses.color_pair(1) | curses.A_BOLD,
        "hint": curses.color_pair(3),
        "selected": curses.color_pair(2) | curses.A_REVERSE,
        "item": curses.color_pair(4),
        "header": curses.color_pair(5) | curses.A_BOLD,
        "label": curses.color_pair(5) | curses.A_BOLD,
        "command": curses.color_pair(2),
        "text": curses.color_pair(4),
        "example": curses.color_pair(1),
        "status": curses.color_pair(3),
    }
    rows = build_rows(actions)
    selectable = [i for i, r in enumerate(rows) if r.action is not None]
    pos = 0
    top = 0
    hint = "j/k: move  |  gg/G: top/bottom  |  Enter: run  |  q: quit"

    def put(y: int, x: int, text: str, role: str, width: int) -> None:
        with contextlib.suppress(curses.error):
            stdscr.addnstr(y, x, text, max(0, width - x - 1), roles[role])

    while True:
        stdscr.erase()
        height, width = stdscr.getmaxyx()
        row_idx = selectable[pos]
        action = actions[rows[row_idx].action]

        put(0, 0, f" {title} ".center(width), "title", width + 1)
        put(1, 0, hint, "hint", width)
        with contextlib.suppress(curses.error):
            stdscr.hline(2, 0, curses.ACS_HLINE, width)

        preview = preview_lines(action, width)
        list_h, preview_h = split_height(height, len(preview))

        if row_idx < top:
            top = row_idx
        elif row_idx >= top + list_h:
            top = row_idx - list_h + 1
        # Keep a group header visible when its first action is selected.
        if top > 0 and row_idx == top and rows[top - 1].action is None:
            top -= 1
        top = max(0, min(top, max(0, len(rows) - list_h)))

        for i, r in enumerate(rows[top : top + list_h]):
            y = 3 + i
            if r.action is None:
                put(y, 0, r.text, "header", width)
            elif top + i == row_idx:
                put(y, 0, f" ▶ {r.text}", "selected", width)
            else:
                put(y, 0, f"   {r.text}", "item", width)

        if preview_h:
            sep = 3 + list_h
            with contextlib.suppress(curses.error):
                stdscr.hline(sep, 0, curses.ACS_HLINE, width)
            for i, (role, text) in enumerate(preview[:preview_h]):
                put(sep + 1 + i, 2, text, role, width)

        footer = f"  {pos + 1}/{len(selectable)}"
        if status is not None:
            with contextlib.suppress(Exception):
                footer += "  " + status(action)
        put(height - 1, 0, footer, "status", width)
        stdscr.refresh()

        key = stdscr.getch()
        if key in (curses.KEY_UP, ord("k")):
            pos = max(0, pos - 1)
        elif key in (curses.KEY_DOWN, ord("j")):
            pos = min(len(selectable) - 1, pos + 1)
        elif key == curses.KEY_PPAGE:
            pos = max(0, pos - max(1, list_h - 1))
        elif key == curses.KEY_NPAGE:
            pos = min(len(selectable) - 1, pos + max(1, list_h - 1))
        elif key == ord("g"):
            if stdscr.getch() == ord("g"):
                pos = 0
        elif key in (ord("G"), curses.KEY_END):
            pos = len(selectable) - 1
        elif key == curses.KEY_HOME:
            pos = 0
        elif key in (curses.KEY_ENTER, 10, 13):
            _run_suspended(stdscr, action, return_prompt)
        elif key in (ord("q"), 27):
            return
