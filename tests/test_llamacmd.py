from __future__ import annotations

import io
from pathlib import Path
from types import SimpleNamespace

import pytest

from toolscripts.commands.ai import llamacmd


def _hf_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "models--org--m"
    (repo / "blobs").mkdir(parents=True)
    return repo


def _link(repo: Path, rev: str, name: str, blob: Path) -> Path:
    d = repo / "snapshots" / rev
    d.mkdir(parents=True, exist_ok=True)
    link = d / name
    link.symlink_to(blob)
    return link


def test_delete_hf_snapshot_removes_blob(tmp_path: Path) -> None:
    repo = _hf_repo(tmp_path)
    blob = repo / "blobs" / "abc"
    blob.write_bytes(b"x" * 100)
    link = _link(repo, "r1", "m.gguf", blob)

    assert llamacmd._delete_model_file(link) == 100
    assert not link.exists() and not link.is_symlink()
    assert not blob.exists()


def test_delete_hf_snapshot_keeps_shared_blob(tmp_path: Path) -> None:
    repo = _hf_repo(tmp_path)
    blob = repo / "blobs" / "abc"
    blob.write_bytes(b"x" * 100)
    link = _link(repo, "r1", "m.gguf", blob)
    _link(repo, "r2", "m.gguf", blob)

    assert llamacmd._delete_model_file(link) == 0
    assert blob.exists()


def test_delete_plain_file(tmp_path: Path) -> None:
    f = tmp_path / "m.gguf"
    f.write_bytes(b"x" * 10)
    assert llamacmd._delete_model_file(f) == 10
    assert not f.exists()


def test_download_success_renames_part(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import urllib.request

    monkeypatch.setattr(urllib.request, "urlopen", lambda url, timeout: io.BytesIO(b"data"))
    dest = tmp_path / "m.gguf"
    llamacmd._download("http://example/m.gguf", dest)
    assert dest.read_bytes() == b"data"
    assert not (tmp_path / "m.gguf.part").exists()


def test_download_failure_removes_part(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import urllib.request

    class Boom(io.BytesIO):
        def read(self, *a: object) -> bytes:
            raise KeyboardInterrupt

    monkeypatch.setattr(urllib.request, "urlopen", lambda url, timeout: Boom(b""))
    dest = tmp_path / "m.gguf"
    with pytest.raises(KeyboardInterrupt):
        llamacmd._download("http://example/m.gguf", dest)
    assert not dest.exists()
    assert not (tmp_path / "m.gguf.part").exists()


def test_orphan_revisions_only_detached_gguf() -> None:
    gguf = SimpleNamespace(file_name="m.gguf")
    other = SimpleNamespace(file_name="config.json")
    detached = SimpleNamespace(refs=frozenset(), files=[gguf], commit_hash="a")
    main = SimpleNamespace(refs=frozenset({"main"}), files=[gguf], commit_hash="b")
    no_gguf = SimpleNamespace(refs=frozenset(), files=[other], commit_hash="c")
    cache = SimpleNamespace(
        repos=[
            SimpleNamespace(repo_type="model", revisions=[detached, main, no_gguf]),
            SimpleNamespace(repo_type="dataset", revisions=[detached]),
        ]
    )
    assert [r.commit_hash for r in llamacmd._orphan_revisions(cache)] == ["a"]
