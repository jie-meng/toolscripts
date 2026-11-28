import pytest

from toolscripts.ios.log_parser import LEVELS, parse_log_line, passes_filter

# Real `log stream --style compact` lines: two-column type code, hex tid.
COMPACT = [
    (
        "2024-05-01 10:00:00.123 Df python3.12[48922:1a1aeb] hello world",
        "Default",
        "python3.12",
        48922,
        0x1A1AEB,
        "hello world",
    ),
    (
        "2026-11-28 21:14:50.996 Db kernel[0:1d6ad7] () wlan0: realtime check",
        "Debug",
        "kernel",
        0,
        0x1D6AD7,
        "() wlan0: realtime check",
    ),
    (
        "2026-11-28 21:14:51.000 I  syspolicyd[534:1c1cbc] [com.apple.syspolicy:default] Newer ticket",
        "Info",
        "syspolicyd",
        534,
        0x1C1CBC,
        "[com.apple.syspolicy:default] Newer ticket",
    ),
    (
        "2026-11-28 21:14:50.992 E  kernel[0:1271] (IOSurface) buffer not found",
        "Error",
        "kernel",
        0,
        0x1271,
        "(IOSurface) buffer not found",
    ),
    (
        "2026-11-28 21:14:51.000 F  MyApp[77:abc] crashed: boom",
        "Fault",
        "MyApp",
        77,
        0xABC,
        "crashed: boom",
    ),
    (
        "2026-11-28 21:14:51.000 A  tccd[446:1dfd8b] (Security) SecKeyVerifySignature",
        "Default",
        "tccd",
        446,
        0x1DFD8B,
        "(Security) SecKeyVerifySignature",
    ),
    (
        "2026-11-28 21:14:51.000 Df Google Chrome Helper[901:ff] spaced process",
        "Default",
        "Google Chrome Helper",
        901,
        0xFF,
        "spaced process",
    ),
]


@pytest.mark.parametrize(("line", "level", "process", "pid", "tid", "message"), COMPACT)
def test_parses_real_compact_lines(line, level, process, pid, tid, message):
    entry = parse_log_line(line)

    assert entry is not None
    assert entry.level in LEVELS
    assert (entry.level, entry.process, entry.pid, entry.tid, entry.message) == (
        level,
        process,
        pid,
        tid,
        message,
    )
    assert entry.raw == line


def test_compact_header_line_is_ignored():
    assert parse_log_line("Timestamp               Ty Process[PID:TID]") is None


def test_debug_lines_are_kept_and_filtered_by_level():
    debug = parse_log_line("2024-05-01 10:00:00.123 Db MyApp[1:2] verbose detail")
    error = parse_log_line("2024-05-01 10:00:00.123 E  MyApp[1:2] it broke")

    assert passes_filter(debug, "Debug")
    assert not passes_filter(debug, "Error")
    assert passes_filter(error, "Error")
    assert passes_filter(error, "Debug", "broke")
    assert not passes_filter(error, "Debug", "nomatch")


def test_idevicesyslog_line_still_parses():
    entry = parse_log_line("Jun  9 15:01:59.287776 audiomxd(MediaSafetyNet)[109] <Debug>: started")

    assert entry is not None
    assert (entry.level, entry.pid, entry.message) == ("Debug", 109, "started")
