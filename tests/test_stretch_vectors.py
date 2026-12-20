from pathlib import Path

import numpy as np

from vball_footage.stretch_vectors import read_stretch_vectors, write_stretch_vectors


def test_stretch_vectors_come_back_for_the_same_tracks_only(tmp_path: Path) -> None:
    path = tmp_path / "stretch_vectors.npz"
    vectors = {(12, 3.5, 9.25, 20): np.array([0.6, 0.8], dtype=np.float32)}
    write_stretch_vectors(path, "tracks-a", vectors)
    again = read_stretch_vectors(path, "tracks-a")
    assert list(again) == [(12, 3.5, 9.25, 20)]
    assert np.allclose(again[(12, 3.5, 9.25, 20)], [0.6, 0.8])
    assert read_stretch_vectors(path, "tracks-b") == {}
    assert read_stretch_vectors(tmp_path / "missing.npz", "tracks-a") == {}
