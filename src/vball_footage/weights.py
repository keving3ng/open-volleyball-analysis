"""Download the ball-tracking weights and check them against a known SHA-256 before use."""

import argparse
import hashlib
import sys
import urllib.request
from pathlib import Path

WEIGHTS_URL = "https://huggingface.co/deadfast/beach-volley-vision-models/resolve/main/tracknet_best.pt"
WEIGHTS_SHA256 = "95f52d4c4e9c30c987f82a97cf1a869549db9916a8eb82d335b57e99d11739eb"
DEFAULT_WEIGHTS_PATH = Path("work/models/tracknet_best.pt")
CHUNK_BYTES = 1024 * 1024


class ChecksumError(ValueError):
    pass


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(CHUNK_BYTES):
            digest.update(chunk)
    return digest.hexdigest()


def download_weights(dest: Path, url: str = WEIGHTS_URL, expected_sha256: str = WEIGHTS_SHA256) -> Path:
    """Download to a temporary file, check the hash, then move into place. A bad download is deleted."""
    if dest.exists() and sha256_of(dest) == expected_sha256:
        return dest
    dest.parent.mkdir(parents=True, exist_ok=True)
    partial = dest.with_suffix(dest.suffix + ".partial")
    with urllib.request.urlopen(url) as response, partial.open("wb") as handle:  # noqa: S310 - fixed https URL
        while chunk := response.read(CHUNK_BYTES):
            handle.write(chunk)
    actual = sha256_of(partial)
    if actual != expected_sha256:
        partial.unlink()
        raise ChecksumError(f"Downloaded weights have SHA-256 {actual}, expected {expected_sha256}; not used.")
    partial.replace(dest)
    return dest


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="open-volleyball-weights", description="Download the ball-tracking weights.")
    parser.add_argument("--dest", type=Path, default=DEFAULT_WEIGHTS_PATH, help="where to save the weights")
    args = parser.parse_args(argv)
    print(f"downloading ball weights (about 130 MB) to {args.dest}", flush=True)
    try:
        path = download_weights(args.dest)
    except ChecksumError as error:
        print(error, file=sys.stderr)
        return 1
    print(f"weights ready: {path}", flush=True)
    return 0
