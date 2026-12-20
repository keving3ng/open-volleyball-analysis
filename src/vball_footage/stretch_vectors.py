"""Appearance vectors for stretches a split or a × changed, kept on disk beside the tracks.

Working them out reads the video at every sample, which for a few hundred changed stretches takes most of a
minute: without this file every editor start made the first guesses wait that long. Each vector is stored
under its stretch (id, first time, last time, sample count) and the whole file is dropped when tracks.json
changes.

review/stretch_vectors.npz: keys (N x 4), vectors (N x D), tracks_sha256.
"""

from pathlib import Path

import numpy as np

STRETCH_VECTORS_FILE_NAME = "stretch_vectors.npz"
KEY_FIELDS = 4

StretchKey = tuple[int, float, float, int]


def read_stretch_vectors(path: Path, fingerprint: str) -> dict[StretchKey, np.ndarray]:
    """The saved vectors, or none when there is no file or it was made for different tracks."""
    if not path.exists():
        return {}
    data = np.load(path)
    if str(data["tracks_sha256"]) != fingerprint:
        return {}
    return {(int(key[0]), float(key[1]), float(key[2]), int(key[3])): vector
            for key, vector in zip(data["keys"], data["vectors"], strict=True)}


def write_stretch_vectors(path: Path, fingerprint: str, vectors: dict[StretchKey, np.ndarray]) -> None:
    if not vectors:
        return
    keys = np.array([list(key) for key in vectors], dtype=np.float64).reshape(-1, KEY_FIELDS)
    np.savez(path, keys=keys, vectors=np.stack(list(vectors.values())), tracks_sha256=np.array(fingerprint))
