"""``dec2hex`` / ``hex2dec`` / ``dec2bin`` / ``hex2bin`` - integer base conversion.

One module, four entry points. Each converts the numbers given as
arguments; with none, it reads one number per line from stdin when piped
(printing only results), or prompts interactively on stderr.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from dataclasses import dataclass

from toolscripts.core.log import add_logging_flags, configure_from_args, get_logger

log = get_logger(__name__)


@dataclass(frozen=True)
class Conversion:
    prog: str
    description: str
    from_base: int
    from_name: str
    number_help: str
    out_format: str  # format spec for the result: "x", "b" or "d"


_DEC_HELP = "decimal numbers to convert"
_HEX_HELP = "hex numbers (with or without 0x prefix)"

DEC2HEX = Conversion(
    "dec2hex", "Convert decimal number(s) to hexadecimal.", 10, "decimal", _DEC_HELP, "x"
)
HEX2DEC = Conversion(
    "hex2dec", "Convert hexadecimal number(s) to decimal.", 16, "hex", _HEX_HELP, "d"
)
DEC2BIN = Conversion(
    "dec2bin",
    "Convert decimal number(s) to binary. Reads from args or stdin.",
    10,
    "decimal",
    _DEC_HELP,
    "b",
)
HEX2BIN = Conversion(
    "hex2bin", "Convert hexadecimal number(s) to binary.", 16, "hex", _HEX_HELP, "b"
)


def convert(value: str, conv: Conversion) -> str:
    """Convert one number string; raises ``ValueError`` if it isn't valid input."""
    return format(int(value.strip(), conv.from_base), conv.out_format)


def _is_number(token: str, conv: Conversion) -> bool:
    try:
        convert(token, conv)
    except ValueError:
        return False
    return True


def _split_argv(argv: Sequence[str], conv: Conversion) -> tuple[list[str], list[str]]:
    """Split argv into (options, numbers) so ``-5`` / ``-ff`` count as numbers.

    argparse would otherwise reject a negative hex number (or any ``-x``
    token) as an unknown flag. Everything after ``--`` is a number too.
    """
    options: list[str] = []
    numbers: list[str] = []
    rest = False
    for token in argv:
        if rest:
            numbers.append(token)
        elif token == "--":
            rest = True
        elif token.startswith("-") and token != "-" and not _is_number(token, conv):
            options.append(token)
        else:
            numbers.append(token)
    return options, numbers


def _interactive(conv: Conversion) -> None:
    prompt = f"Please input {conv.from_name} number: "
    while True:
        print(prompt, end="", file=sys.stderr, flush=True)
        try:
            raw = input().strip()
        except (EOFError, KeyboardInterrupt):
            print(file=sys.stderr)
            return
        if not raw:
            return
        try:
            print(convert(raw, conv), flush=True)
        except ValueError:
            log.warning("not a valid %s: %r", conv.from_name, raw)


def _from_pipe(conv: Conversion) -> int:
    status = 0
    for line in sys.stdin:
        raw = line.strip()
        if not raw:
            continue
        try:
            print(convert(raw, conv))
        except ValueError:
            log.error("not a valid %s: %r", conv.from_name, raw)
            status = 1
    return status


def run_conversion(conv: Conversion, argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog=conv.prog, description=conv.description)
    parser.add_argument("numbers", nargs="*", help=conv.number_help)
    add_logging_flags(parser)
    options, numbers = _split_argv(sys.argv[1:] if argv is None else argv, conv)
    args = parser.parse_args(options)
    configure_from_args(args)

    if numbers:
        for value in numbers:
            try:
                print(convert(value, conv))
            except ValueError:
                log.error("not a valid %s: %r", conv.from_name, value)
                sys.exit(1)
        return

    if sys.stdin.isatty():
        _interactive(conv)
    else:
        sys.exit(_from_pipe(conv))


def dec2hex_main() -> None:
    run_conversion(DEC2HEX)


def hex2dec_main() -> None:
    run_conversion(HEX2DEC)


def dec2bin_main() -> None:
    run_conversion(DEC2BIN)


def hex2bin_main() -> None:
    run_conversion(HEX2BIN)
