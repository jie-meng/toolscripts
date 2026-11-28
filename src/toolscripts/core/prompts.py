"""Interactive CLI prompts.

Thin wrappers over ``input()`` that handle EOF/Ctrl-C gracefully and apply
consistent formatting via :mod:`toolscripts.core.colors`.
"""

from __future__ import annotations

from collections.abc import Sequence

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


def choice(
    question: str,
    options: Sequence[str],
    *,
    default: int | None = None,
    raise_on_interrupt: bool = False,
) -> int | None:
    """Prompt the user to pick one option by number.

    Returns the zero-based index of the chosen option, or ``default``
    (or None) on empty input / cancel. With ``raise_on_interrupt=True``,
    Ctrl-C propagates ``KeyboardInterrupt`` instead of returning ``default``
    -- use it when a default exists but Ctrl-C must still abort.
    """
    if not options:
        return default

    print(colors.colored(question, colors.CYAN))
    for i, opt in enumerate(options, 1):
        print(f"  {i}) {opt}")

    suffix = f" [{default + 1}]" if default is not None else ""
    prompt = colors.colored(f"choose 1-{len(options)}{suffix}: ", colors.CYAN)
    while True:
        try:
            raw = input(prompt).strip()
        except KeyboardInterrupt:
            print()
            if raise_on_interrupt:
                raise
            return default
        except EOFError:
            print()
            return default
        if not raw:
            return default
        try:
            idx = int(raw) - 1
        except ValueError:
            print(colors.colored("  please enter a number", colors.YELLOW))
            continue
        if 0 <= idx < len(options):
            return idx
        print(colors.colored(f"  out of range (1-{len(options)})", colors.YELLOW))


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
