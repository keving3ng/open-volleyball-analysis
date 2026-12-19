"""Local timeline editor: serves a page on localhost where spans can be trimmed by hand."""

import json
import re
from dataclasses import asdict, dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from vball_footage.dead_time import Span
from vball_footage.render_job import RenderJob
from vball_footage.review import read_trim, write_spans_json, write_trim_json

STATIC_DIR = Path(__file__).parent / "static"
CHUNK_BYTES = 1024 * 1024
RANGE_PATTERN = re.compile(r"bytes=(\d*)-(\d*)")
MAX_BODY_BYTES = 1024 * 1024


@dataclass(frozen=True)
class EditorFiles:
    video: Path
    proxy: Path
    duration: float
    spans_json: Path
    trim_json: Path


KEPT_VIDEO_NAME = "kept_spans.mp4"


def make_handler(files: EditorFiles, port: int) -> type[BaseHTTPRequestHandler]:
    render_job = RenderJob(files.proxy, files.spans_json.parent / KEPT_VIDEO_NAME)
    allowed_hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}
    allowed_origins = {f"http://127.0.0.1:{port}", f"http://localhost:{port}"}

    class EditorHandler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802 - http.server naming
            if not self._host_allowed():
                self.send_error(403)
                return
            if self.path == "/":
                self._send_bytes((STATIC_DIR / "editor.html").read_bytes(), "text/html; charset=utf-8")
            elif self.path == "/api/spans":
                self._send_bytes(_read_state(files).encode(), "application/json")
            elif self.path == "/video":
                self._send_video(files.video)
            elif self.path == "/proxy":
                self._send_video(files.proxy)
            elif self.path == "/api/render":
                self._send_bytes(json.dumps(asdict(render_job.status())).encode(), "application/json")
            else:
                self.send_error(404)

        def do_PUT(self) -> None:  # noqa: N802 - http.server naming
            if not self._host_allowed() or not self._origin_allowed():
                self.send_error(403)
                return
            if self.path != "/api/spans":
                self.send_error(404)
                return
            payload = self._read_payload()
            if payload is None:
                self.send_error(400)
                return
            duration = float(payload["duration"])
            write_trim_json(duration, float(payload["trim_start"]), float(payload["trim_end"]), files.trim_json)
            write_spans_json(_spans_from(payload, "spans"), duration, files.spans_json,
                             rejected=_spans_from(payload, "rejected"))
            self._send_bytes(b'{"saved": true}', "application/json")

        def do_POST(self) -> None:  # noqa: N802 - http.server naming
            """POST /api/render renders the clips as last saved."""
            if not self._host_allowed() or not self._origin_allowed():
                self.send_error(403)
                return
            if self.path != "/api/render":
                self.send_error(404)
                return
            saved = json.loads(files.spans_json.read_text()) if files.spans_json.exists() else {"spans": []}
            spans = _spans_from(saved, "spans")
            if not spans:
                self.send_error(409, "No clips to render")
                return
            started = render_job.start(spans)
            self._send_bytes(json.dumps({"started": started}).encode(), "application/json")

        def _read_payload(self) -> dict[str, object] | None:
            length = int(self.headers.get("Content-Length", "0"))
            if length <= 0 or length > MAX_BODY_BYTES:
                return None
            try:
                payload = json.loads(self.rfile.read(length))
            except json.JSONDecodeError:
                return None
            return payload if _valid_payload(payload) else None

        def _host_allowed(self) -> bool:
            return self.headers.get("Host") in allowed_hosts

        def _origin_allowed(self) -> bool:
            origin = self.headers.get("Origin")
            return origin is None or origin in allowed_origins

        def _send_bytes(self, data: bytes, content_type: str) -> None:
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def _send_video(self, path: Path) -> None:
            size = path.stat().st_size
            match = RANGE_PATTERN.match(self.headers.get("Range", ""))
            start, end = _byte_range(match, size)
            self.send_response(206 if match else 200)
            self.send_header("Content-Type", "video/mp4")
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
            self.send_header("Content-Length", str(end - start + 1))
            self.end_headers()
            with path.open("rb") as handle:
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


def _valid_payload(payload: object) -> bool:
    """Accept only {"duration", "trim_start", "trim_end" numbers and "spans": [{"start", "end"}, ...]}."""
    if not isinstance(payload, dict) or not _is_number(payload.get("duration")):
        return False
    if not _is_number(payload.get("trim_start", 0)) or not _is_number(payload.get("trim_end", 0)):
        return False
    spans = payload.get("spans")
    rejected = payload.get("rejected", [])
    if not isinstance(spans, list) or not isinstance(rejected, list):
        return False
    return all(_valid_span(span) for span in spans + rejected)


def _valid_span(span: object) -> bool:
    """A span needs numeric start and end, not negative, with start before end."""
    if not isinstance(span, dict):
        return False
    start, end = span.get("start"), span.get("end")
    return _is_number(start) and _is_number(end) and 0 <= start < end


def _spans_from(payload: dict[str, object], key: str) -> list[Span]:
    raw = payload.get(key, [])
    if not isinstance(raw, list):
        raise TypeError(f"{key} must be a list")
    spans = [Span(float(item["start"]), float(item["end"])) for item in raw]
    return sorted(spans, key=lambda span: span.start)


def _is_number(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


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


def _read_state(files: EditorFiles) -> str:
    """Editor state: the source duration, the saved trim (or the full length), and any cutter spans."""
    trim = read_trim(files.trim_json) or (0.0, files.duration)
    saved = json.loads(files.spans_json.read_text()) if files.spans_json.exists() else {}
    return json.dumps({
        "duration": files.duration,
        "trim_start": trim[0],
        "trim_end": trim[1],
        "spans": saved.get("spans", []),
        "rejected": saved.get("rejected", []),
    })


def serve(files: EditorFiles, port: int) -> None:
    server = ThreadingHTTPServer(("127.0.0.1", port), make_handler(files, port))
    print(f"Editor at http://127.0.0.1:{port}  (Ctrl-C to stop)", flush=True)
    server.serve_forever()
