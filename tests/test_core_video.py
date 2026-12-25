from pathlib import Path

import pytest

from toolscripts.core import ffmpeg, ui_curses, video


@pytest.mark.parametrize(("picked", "quality"), [(0, 1), (1, 2), (2, 3), (3, None), (None, None)])
def test_offer_compression_maps_pick_to_quality(monkeypatch, picked, quality):
    calls = []
    monkeypatch.setattr(video, "select_one", lambda *a, **k: picked)
    monkeypatch.setattr(video, "compress_video", lambda p, quality: calls.append(quality))

    video.offer_compression(Path("clip.mp4"))

    assert calls == ([] if quality is None else [quality])


def test_offer_compression_ctrl_c_skips(monkeypatch):
    def interrupt(*a, **k):
        raise KeyboardInterrupt

    monkeypatch.setattr(video, "select_one", interrupt)
    assert video.offer_compression(Path("clip.mp4")) is None


def test_prompt_quality_cancel_exits_instead_of_encoding(monkeypatch):
    monkeypatch.setattr("sys.stdin.isatty", lambda: True, raising=False)
    monkeypatch.setattr(ffmpeg, "select_one", lambda *a, **k: None)
    with pytest.raises(SystemExit) as exc:
        ffmpeg.prompt_quality()
    assert exc.value.code == 130


def test_non_tty_uses_default_quality_and_never_opens_curses(monkeypatch):
    monkeypatch.setattr("sys.stdin.isatty", lambda: False, raising=False)
    assert ffmpeg.prompt_quality(default="2") == "2"
    assert ui_curses.select_one("t", ["a"]) is None
