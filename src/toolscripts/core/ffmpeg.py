"""ffmpeg / ffprobe plumbing shared by the media commands.

Every media command used to repeat "require ffmpeg, check the input exists,
probe it, run it"; this module is the one place that knows how::

    from toolscripts.core.ffmpeg import require_ffmpeg, require_input_file, probe_duration

    require_ffmpeg(ffprobe=True)
    src = require_input_file(args.input)
    seconds = probe_duration(src)

It also owns the libx264 quality presets used by ``mp4-compress``,
``mov-to-mp4`` and ``video-remove-black-bars``.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from toolscripts.core.log import get_logger
from toolscripts.core.shell import CommandNotFoundError, capture, require, run
from toolscripts.core.ui_curses import select_one

log = get_logger(__name__)


def require_ffmpeg(*, ffprobe: bool = False) -> None:
    """Raise ``CommandNotFoundError`` unless ffmpeg (and optionally ffprobe) is on PATH."""
    require("ffmpeg")
    if ffprobe:
        require("ffprobe")


def require_input_file(raw: str | Path, *, suffix: str | None = None) -> Path:
    """Return ``raw`` as an expanded ``Path``; log and exit 1 if it isn't a file.

    With ``suffix`` (e.g. ``".mp4"``), also require that extension (case-insensitive).
    """
    path = Path(raw).expanduser()
    if not path.is_file():
        log.error("file not found: %s", path)
        sys.exit(1)
    if suffix is not None and path.suffix.lower() != suffix.lower():
        log.error("input must be a %s file", suffix)
        sys.exit(1)
    return path


def _ffprobe(path: Path, *args: str) -> str:
    return capture(["ffprobe", "-v", "error", *args, str(path)])


def probe_duration(path: Path) -> float:
    """Container duration in seconds.

    Raises ``CalledProcessError`` if ffprobe fails and ``ValueError`` if it
    reports no usable duration.
    """
    out = _ffprobe(path, "-show_entries", "format=duration", "-of", "csv=p=0")
    try:
        return float(out.strip())
    except ValueError:
        raise ValueError(f"could not read duration of {path} (ffprobe said {out!r})") from None


def probe_video(path: Path) -> tuple[int, int, float]:
    """Return ``(width, height, duration_seconds)`` of the first video stream.

    Raises ``ValueError`` / ``KeyError`` on unexpected ffprobe output.
    """
    out = _ffprobe(
        path,
        "-select_streams",
        "v:0",
        "-show_entries",
        "stream=width,height:format=duration",
        "-of",
        "json",
    )
    data = json.loads(out)
    stream = data["streams"][0]
    width, height = int(stream["width"]), int(stream["height"])
    duration = float(data.get("format", {}).get("duration") or stream.get("duration") or 0.0)
    return width, height, duration


def probe_audio_codec(path: Path) -> str | None:
    """Codec name of the first audio stream, or ``None`` when there is none."""
    out = capture(
        [
            "ffprobe",
            "-v",
            "error",
            "-select_streams",
            "a:0",
            "-show_entries",
            "stream=codec_name",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            str(path),
        ],
        check=False,
    )
    return out or None


# quality key -> (libx264 crf, preset, menu label)
QUALITY_PRESETS: dict[str, tuple[str, str, str]] = {
    "1": ("28", "fast", "Low (smallest size, lower quality)"),
    "2": ("23", "medium", "Medium (balanced)"),
    "3": ("18", "slow", "High (larger size, best quality)"),
}
QUALITY_CHOICES: tuple[str, ...] = tuple(QUALITY_PRESETS)


def prompt_quality(*, default: str = "1") -> str:
    """Pick a quality key (``"1"``-``"3"``); cancelling exits 130.

    Without a terminal on stdin, returns ``default`` so scripted runs keep working.
    """
    if not sys.stdin.isatty():
        return default
    keys = list(QUALITY_PRESETS)
    labels = [
        f"{label} [Default]" if key == default else label
        for key, (_, _, label) in QUALITY_PRESETS.items()
    ]
    idx = select_one("Select compression quality:", labels, default_index=keys.index(default))
    if idx is None:
        log.warning("cancelled")
        sys.exit(130)
    return keys[idx]


def encode_h264(
    input_file: Path,
    output_file: Path,
    *,
    quality: str | int,
    video_filter: str | None = None,
    audio_copy: bool = False,
) -> bool:
    """Encode with libx264 (+ aac or copied audio). Returns True on success.

    ``quality`` must be one of :data:`QUALITY_CHOICES`; anything else raises
    ``ValueError`` instead of silently picking a preset.
    """
    key = str(quality)
    if key not in QUALITY_PRESETS:
        raise ValueError(
            f"unknown quality {quality!r} (expected one of {', '.join(QUALITY_CHOICES)})"
        )
    try:
        require_ffmpeg()
    except CommandNotFoundError as exc:
        log.error("%s", exc)
        return False

    crf, preset, _ = QUALITY_PRESETS[key]
    cmd = ["ffmpeg", "-i", str(input_file)]
    if video_filter:
        cmd += ["-vf", video_filter]
    cmd += ["-c:v", "libx264", "-crf", crf, "-preset", preset]
    cmd += ["-c:a", "copy" if audio_copy else "aac"]
    cmd += ["-movflags", "+faststart", str(output_file)]
    log.info("running: %s", " ".join(cmd))
    try:
        run(cmd)
    except Exception as exc:  # noqa: BLE001
        log.error("ffmpeg failed: %s", exc)
        return False
    return True
