import hashlib
from pathlib import Path

import pytest

from vball_footage.weights import (
    POSE_MODEL_SHA256,
    ChecksumError,
    download_weights,
    has_pose_model,
)


def _source(tmp_path: Path) -> tuple[str, str]:
    source = tmp_path / "remote.pt"
    source.write_bytes(b"weights")
    return source.as_uri(), hashlib.sha256(b"weights").hexdigest()


def test_download_checks_hash_and_moves_into_place(tmp_path: Path) -> None:
    url, digest = _source(tmp_path)
    dest = tmp_path / "models" / "tracknet_best.pt"
    assert download_weights(dest, url, digest) == dest
    assert dest.read_bytes() == b"weights"
    assert not dest.with_suffix(".pt.partial").exists()


def test_download_with_wrong_hash_keeps_nothing(tmp_path: Path) -> None:
    url, _ = _source(tmp_path)
    dest = tmp_path / "models" / "tracknet_best.pt"
    with pytest.raises(ChecksumError):
        download_weights(dest, url, "0" * 64)
    assert not dest.exists()
    assert not dest.with_suffix(".pt.partial").exists()


def test_the_pose_model_is_ready_only_with_all_its_files(tmp_path: Path) -> None:
    for name in POSE_MODEL_SHA256:
        assert not has_pose_model(tmp_path)
        (tmp_path / name).write_bytes(b"")
    assert has_pose_model(tmp_path)
