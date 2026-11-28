"""Quoting for arguments passed through ``adb shell``.

``adb shell a b c`` joins its arguments with spaces and hands the string to
the device's ``sh``, so anything with shell metacharacters (``&``, ``;``,
spaces, quotes) must be quoted on the host side:

    from toolscripts.adb import shell_quote, input_text_arg

    ["adb", "-s", serial, "shell", "am", "start", "-d", shell_quote(url)]
    ["adb", "-s", serial, "shell", "input", "text", input_text_arg(text)]
"""

from __future__ import annotations

import shlex


def shell_quote(arg: str) -> str:
    """Quote ``arg`` so the device shell sees it as one literal word."""
    return shlex.quote(arg)


def input_text_arg(text: str) -> str:
    """Encode ``text`` for ``input text``: spaces become ``%s``, then shell-quote.

    ``%s`` is the portable way to type a space: ``input`` decodes it back, while
    a raw space is mishandled on many Android versions.
    """
    return shell_quote(text.replace(" ", "%s"))
