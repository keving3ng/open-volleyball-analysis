"""Local timeline editor: serves a page on localhost where spans can be trimmed by hand."""

import json
import re
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

STATIC_DIR = Path(__file__).parent / "static"
CHUNK_BYTES = 1024 * 1024
RANGE_PATTERN = re.compile(r"bytes=(\d*)-(\d*)")


@dataclass(frozen=True)
class EditorFiles:
    video: Path
    spans_json: Path
    edited_json: Path


def make_handler(files: EditorFiles) -> type[BaseHTTPRequestHandler]:
    class EditorHandler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802 - http.server naming
            if self.path == "/":
                self._send_bytes((STATIC_DIR / "editor.html").read_bytes(), "text/html; charset=utf-8")
            elif self.path == "/api/spans":
                self._send_bytes(_read_spans(files).encode(), "application/json")
            elif self.path == "/video":
                self._send_video()
            else:
                self.send_error(404)

        def do_PUT(self) -> None:  # noqa: N802 - http.server naming
            if self.path != "/api/spans":
                self.send_error(404)
                return
            body = self.rfile.read(int(self.headers["Content-Length"]))
            payload = json.loads(body)
            files.edited_json.write_text(json.dumps(payload, indent=2) + "\n")
            self._send_bytes(b'{"saved": true}', "application/json")

        def _send_bytes(self, data: bytes, content_type: str) -> None:
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def _send_video(self) -> None:
            size = files.video.stat().st_size
            match = RANGE_PATTERN.match(self.headers.get("Range", ""))
            start, end = _byte_range(match, size)
            self.send_response(206 if match else 200)
            self.send_header("Content-Type", "video/mp4")
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
            self.send_header("Content-Length", str(end - start + 1))
            self.end_headers()
            with files.video.open("rb") as handle:
                handle.seek(start)
                remaining = end - start + 1
                while remaining > 0:
                    chunk = handle.read(min(CHUNK_BYTES, remaining))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    remaining -= len(chunk)

        def log_message(self, format: str, *args: object) -> None:  # noqa: A002
            return

    return EditorHandler


def _byte_range(match: re.Match[str] | None, size: int) -> tuple[int, int]:
    if match is None:
        return 0, size - 1
    start_text, end_text = match.groups()
    if start_text == "":
        suffix = int(end_text)
        return max(0, size - suffix), size - 1
    start = int(start_text)
    end = int(end_text) if end_text else size - 1
    return start, min(end, size - 1)


def _read_spans(files: EditorFiles) -> str:
    """Prefer hand-edited spans when they exist, otherwise the cutter's output."""
    if files.edited_json.exists():
        return files.edited_json.read_text()
    return files.spans_json.read_text()


def serve(files: EditorFiles, port: int) -> None:
    server = ThreadingHTTPServer(("127.0.0.1", port), make_handler(files))
    print(f"Editor at http://127.0.0.1:{port}  (Ctrl-C to stop)", flush=True)
    server.serve_forever()
