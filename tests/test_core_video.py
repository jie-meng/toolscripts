from pathlib import Path

import pytest

from toolscripts.core import video


@pytest.mark.parametrize(
    ("answer", "quality"),
    [("", 1), ("y", 1), ("YES", 1), ("1", 1), ("2", 2), (" 3 ", 3), ("n", None), ("x", None)],
)
def test_parse_compress_answer(answer, quality):
    assert video.parse_compress_answer(answer) == quality


def test_offer_compression_cancel_skips(monkeypatch):
    def eof(prompt=""):
        raise EOFError

    calls = []
    monkeypatch.setattr("builtins.input", eof)
    monkeypatch.setattr(video, "compress_video", lambda p, quality: calls.append(quality))

    assert video.offer_compression(Path("clip.mp4")) is None

    assert calls == []


def test_offer_compression_skips_on_no(monkeypatch):
    calls = []
    monkeypatch.setattr("builtins.input", lambda prompt="": "n")
    monkeypatch.setattr(video, "compress_video", lambda p, quality: calls.append(quality))

    assert video.offer_compression(Path("clip.mp4")) is None
    assert calls == []
