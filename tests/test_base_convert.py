"""Tests for the dec2hex / hex2dec / dec2bin / hex2bin entry points."""

from __future__ import annotations

import io

import pytest

from toolscripts.commands.calc.base_convert import (
    DEC2BIN,
    DEC2HEX,
    HEX2BIN,
    HEX2DEC,
    Conversion,
    convert,
    run_conversion,
)


@pytest.mark.parametrize(
    ("conv", "value", "expected"),
    [
        (DEC2HEX, "255", "ff"),
        (DEC2HEX, "-5", "-5"),
        (DEC2HEX, "-255", "-ff"),
        (HEX2DEC, "ff", "255"),
        (HEX2DEC, "0xFF", "255"),
        (HEX2DEC, "-ff", "-255"),
        (DEC2BIN, "5", "101"),
        (DEC2BIN, "-5", "-101"),
        (HEX2BIN, "f", "1111"),
        (HEX2BIN, "-0x2", "-10"),
    ],
)
def test_convert(conv: Conversion, value: str, expected: str) -> None:
    assert convert(value, conv) == expected


@pytest.mark.parametrize(("conv", "value"), [(DEC2HEX, "ff"), (DEC2HEX, "0x10"), (HEX2DEC, "zz")])
def test_convert_rejects_invalid(conv: Conversion, value: str) -> None:
    with pytest.raises(ValueError):
        convert(value, conv)


class _Pipe(io.StringIO):
    def isatty(self) -> bool:
        return False


def test_args_including_negatives(capsys: pytest.CaptureFixture[str]) -> None:
    run_conversion(HEX2DEC, ["ff", "-ff", "-1", "-v"])
    assert capsys.readouterr().out == "255\n-255\n-1\n"


def test_double_dash_marks_numbers(capsys: pytest.CaptureFixture[str]) -> None:
    run_conversion(DEC2HEX, ["--", "-16"])
    assert capsys.readouterr().out == "-10\n"


def test_invalid_arg_exits_1(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc:
        run_conversion(DEC2HEX, ["12", "zz"])
    assert exc.value.code == 1
    assert capsys.readouterr().out == "c\n"


def test_unknown_flag_still_rejected() -> None:
    with pytest.raises(SystemExit) as exc:
        run_conversion(DEC2HEX, ["--bogus"])
    assert exc.value.code == 2


def test_piped_stdin_prints_only_results(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr("sys.stdin", _Pipe("ff\n\n10\n"))
    with pytest.raises(SystemExit) as exc:
        run_conversion(HEX2DEC, [])
    assert exc.value.code == 0
    captured = capsys.readouterr()
    assert captured.out == "255\n16\n"
    assert "Please input" not in captured.out + captured.err


def test_piped_stdin_invalid_line_sets_status(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr("sys.stdin", _Pipe("5\nnope\n-3\n"))
    with pytest.raises(SystemExit) as exc:
        run_conversion(DEC2BIN, [])
    assert exc.value.code == 1
    assert capsys.readouterr().out == "101\n-11\n"
