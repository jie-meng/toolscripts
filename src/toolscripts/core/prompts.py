"""Interactive CLI prompts.

Thin wrappers over ``input()`` that handle EOF/Ctrl-C gracefully and apply
consistent formatting via :mod:`toolscripts.core.colors`. To pick from a list,
use the curses pickers in :mod:`toolscripts.core.ui_curses` instead.
"""

from __future__ import annotations

from toolscripts.core import colors

_DEFAULT = object()


def ask(question: str, *, default: str | None = None, on_cancel: object = _DEFAULT) -> str | None:
    """Prompt the user for free-form text.

    Returns ``default`` (or None) on empty input. On Ctrl-C / Ctrl-D it also
    returns ``default`` unless ``on_cancel`` is given — pass
    ``on_cancel=None`` when "cancel" must not mean "accept the default".
    """
    suffix = f" [{default}]" if default is not None else ""
    prompt = colors.colored(f"{question}{suffix}: ", colors.CYAN)
    try:
        value = input(prompt).strip()
    except (EOFError, KeyboardInterrupt):
        print()
        return default if on_cancel is _DEFAULT else on_cancel  # type: ignore[return-value]
    return value or default


def yes_no(question: str, *, default: bool = False) -> bool:
    """Prompt for a yes/no answer. Accepts y/yes/n/no (case-insensitive)."""
    hint = "Y/n" if default else "y/N"
    prompt = colors.colored(f"{question} ({hint}): ", colors.CYAN)
    while True:
        try:
            raw = input(prompt).strip().lower()
        except (EOFError, KeyboardInterrupt):
            print()
            return default
        if not raw:
            return default
        if raw in ("y", "yes"):
            return True
        if raw in ("n", "no"):
            return False
        print(colors.colored("  please answer y or n", colors.YELLOW))


def ask_int(question: str, *, default: int) -> int | None:
    """Prompt for an integer, re-asking on invalid input.

    Empty input returns ``default``; Ctrl-C / Ctrl-D returns None (cancel).
    """
    while True:
        raw = ask(question, default=str(default), on_cancel=None)
        if raw is None:
            return None
        try:
            return int(raw)
        except ValueError:
            print(colors.colored("  please enter a whole number", colors.YELLOW))
