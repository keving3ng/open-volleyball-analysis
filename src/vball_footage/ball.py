"""Ball tracking with TrackNet, and rally detection from the ball track.

A rally is time when the ball is seen high in the frame and moving fast. Short gaps are bridged,
and each rally gets a little pre-roll so the serve toss is kept.
"""

import csv
import subprocess
from collections.abc import Iterator
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np

from vball_footage.ball_spots import Spot, spots_in
from vball_footage.dead_time import Span

INPUT_WIDTH = 512
INPUT_HEIGHT = 288
FRAMES_PER_STEP = 8
HEAT_THRESHOLD = 0.4  # 0.5 missed rallies where the ball is seen only briefly (tested on 7 gyms)
FRAME_WIDTH = 1920
FRAME_HEIGHT = 1080
BACKGROUND_SEGMENT_SECONDS = 120.0
BACKGROUND_SAMPLE_FPS = 0.5
MIN_SEGMENT_SECONDS = 10.0
MAX_LINK_FRAMES_FRACTION = 1 / 3
MAX_TRACKING_FPS = 30000 / 1001  # TrackNet was trained on ~30 fps; at 60 fps the ball barely moves between frames
BYTES_PER_PIXEL = 3


@dataclass(frozen=True)
class BallSample:
    time: float
    x: float
    y: float
    detected: bool


@dataclass(frozen=True)
class BallTrack:
    samples: list[BallSample]  # one per frame, at the network's first choice: what rallies are cut from
    spots: list[Spot]  # everywhere the ball might have been: what its path is worked out from

    def add(self, later: "BallTrack") -> None:
        self.samples.extend(later.samples)
        self.spots.extend(later.spots)


@dataclass(frozen=True)
class RallySettings:
    """Defaults were tuned on one hand-labelled indoor recording (1080p frame coordinates)."""

    min_speed: float = 150.0
    max_y: float = 450.0
    smooth_seconds: float = 1.0
    min_density: float = 0.15
    max_gap_seconds: float = 2.0
    min_length_seconds: float = 1.0
    pre_roll_seconds: float = 2.0
    post_roll_seconds: float = 3.0


def _frames(video: Path, start: float, end: float, fps_filter: str = "") -> Iterator[np.ndarray]:
    """Decode frames between start and end, resized to the network's input size, as RGB arrays."""
    command = ["ffmpeg", "-loglevel", "error", "-ss", f"{start:.3f}", "-to", f"{end:.3f}", "-i", str(video),
               "-vf", f"{fps_filter}scale={INPUT_WIDTH}:{INPUT_HEIGHT}:flags=bilinear",
               "-f", "rawvideo", "-pix_fmt", "rgb24", "-"]
    frame_bytes = INPUT_WIDTH * INPUT_HEIGHT * BYTES_PER_PIXEL
    with subprocess.Popen(command, stdout=subprocess.PIPE) as process:
        if process.stdout is None:
            raise OSError("ffmpeg produced no output stream")
        while len(buffer := process.stdout.read(frame_bytes)) == frame_bytes:
            yield np.frombuffer(buffer, np.uint8).reshape(INPUT_HEIGHT, INPUT_WIDTH, BYTES_PER_PIXEL)


def background_image(video: Path, start: float, end: float) -> np.ndarray:
    """Median of sparse frames: the empty-court background TrackNet compares against."""
    frames = list(_frames(video, start, end, fps_filter=f"fps={BACKGROUND_SAMPLE_FPS},"))
    if not frames:
        raise ValueError(f"No frames decoded between {start:.1f}s and {end:.1f}s")
    return np.median(np.stack(frames), axis=0).astype(np.uint8)


def load_tracknet(weights: Path, device: str):  # noqa: ANN201 - torch types are imported lazily
    """Load TrackNet weights safely: weights_only refuses checkpoints that would run code."""
    import torch

    from vball_footage.tracknet_model import TrackNet

    checkpoint = torch.load(weights, map_location="cpu", weights_only=True)
    model = TrackNet(in_dim=(FRAMES_PER_STEP + 1) * BYTES_PER_PIXEL, out_dim=FRAMES_PER_STEP)
    model.load_state_dict(checkpoint["model"])
    return model.eval().to(device)


def _locate(heatmap: np.ndarray) -> tuple[float, float] | None:
    """Centre of the largest above-threshold blob, in full-frame pixels."""
    mask = (heatmap > HEAT_THRESHOLD).astype(np.uint8)
    count, _, stats, centroids = cv2.connectedComponentsWithStats(mask)
    if count <= 1:
        return None
    largest = 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
    x, y = centroids[largest]
    return x * FRAME_WIDTH / INPUT_WIDTH, y * FRAME_HEIGHT / INPUT_HEIGHT


def _heatmaps(model, device: str, background: np.ndarray, frames: list[np.ndarray]) -> np.ndarray:  # noqa: ANN001
    import torch

    padded = frames + [frames[-1]] * (FRAMES_PER_STEP - len(frames))
    stack = np.stack([background, *padded])
    tensor = torch.from_numpy(stack).permute(0, 3, 1, 2).float().div(255)
    batch = tensor.reshape(1, (FRAMES_PER_STEP + 1) * BYTES_PER_PIXEL, INPUT_HEIGHT, INPUT_WIDTH).to(device)
    with torch.no_grad():
        return model(batch)[0].cpu().numpy()


def _track_segment(model, device: str, video: Path, start: float, end: float, fps: float) -> BallTrack:  # noqa: ANN001
    background = background_image(video, start, end)
    track = BallTrack([], [])
    pending: list[np.ndarray] = []
    fps_filter = f"fps={fps}," if fps < source_fps(video) else ""
    for frame in _frames(video, start, end, fps_filter=fps_filter):
        pending.append(frame)
        if len(pending) == FRAMES_PER_STEP:
            track.add(_track_frames(model, device, background, pending, start + len(track.samples) / fps, fps))
            pending = []
    if pending:
        track.add(_track_frames(model, device, background, pending, start + len(track.samples) / fps, fps))
    return track


def _track_frames(model, device: str, background: np.ndarray, frames: list[np.ndarray],  # noqa: ANN001
                  first_time: float, fps: float) -> BallTrack:
    heatmaps = _heatmaps(model, device, background, frames)
    samples: list[BallSample] = []
    spots: list[Spot] = []
    for index in range(len(frames)):
        position = _locate(heatmaps[index])
        time = first_time + index / fps
        spots.extend(spots_in(heatmaps[index], time, (FRAME_WIDTH / INPUT_WIDTH, FRAME_HEIGHT / INPUT_HEIGHT)))
        if position is None:
            samples.append(BallSample(time, -1.0, -1.0, detected=False))
        else:
            samples.append(BallSample(time, position[0], position[1], detected=True))
    return BallTrack(samples, spots)


def track_ball(video: Path, window: tuple[float, float], weights: Path, device: str) -> BallTrack:
    """Track the ball over the window. Each segment gets its own background, so camera bumps recover."""
    fps = tracking_fps(source_fps(video))
    model = load_tracknet(weights, device)
    track = BallTrack([], [])
    for segment_start, segment_end in background_segments(window):
        track.add(_track_segment(model, device, video, segment_start, segment_end, fps))
        done, total = segment_end - window[0], window[1] - window[0]
        print(f"tracking the ball: {done / total:.0%} of {total / 60:.0f} min", flush=True)
    return track


def source_fps(video: Path) -> float:
    capture = cv2.VideoCapture(str(video))
    fps = capture.get(cv2.CAP_PROP_FPS) or MAX_TRACKING_FPS
    capture.release()
    return fps


def tracking_fps(video_fps: float) -> float:
    """High-frame-rate video is tracked at about 30 fps, the rate the network expects."""
    return min(video_fps, MAX_TRACKING_FPS)


def background_segments(window: tuple[float, float]) -> list[tuple[float, float]]:
    """Split the window into stretches that each get their own background image.

    A short leftover at the end joins the previous stretch: too few frames for a background median.
    """
    segments: list[tuple[float, float]] = []
    start = window[0]
    while start < window[1]:
        end = min(window[1], start + BACKGROUND_SEGMENT_SECONDS)
        if window[1] - end < MIN_SEGMENT_SECONDS:
            end = window[1]
        segments.append((start, end))
        start = end
    return segments


def write_ball_track(samples: list[BallSample], out_path: Path) -> None:
    with out_path.open("w", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["time", "x", "y", "detected"])
        for sample in samples:
            writer.writerow([f"{sample.time:.3f}", f"{sample.x:.1f}", f"{sample.y:.1f}", int(sample.detected)])


def read_ball_track(path: Path) -> list[BallSample]:
    """Read once and kept until the file changes: opening and saving the clips needs it several times over."""
    return list(_ball_track_as_of(path, path.stat().st_mtime_ns))


@lru_cache(maxsize=2)
def _ball_track_as_of(path: Path, changed: int) -> list[BallSample]:  # noqa: ARG001 - only tells versions apart
    with path.open() as handle:
        return [
            BallSample(float(row["time"]), float(row["x"]), float(row["y"]), row["detected"] == "1")
            for row in csv.DictReader(handle)
        ]


def _fast_high_ball(samples: list[BallSample], settings: RallySettings, fps: float) -> np.ndarray:
    """True where the ball is high in the frame and moved fast since its previous detection."""
    active = np.zeros(len(samples), dtype=bool)
    previous: int | None = None
    for index, sample in enumerate(samples):
        if not sample.detected:
            continue
        if previous is not None and index - previous <= fps * MAX_LINK_FRAMES_FRACTION:
            earlier = samples[previous]
            speed = float(np.hypot(sample.x - earlier.x, sample.y - earlier.y)) * fps / (index - previous)
            active[index] = speed >= settings.min_speed and sample.y <= settings.max_y
        previous = index
    return active


def rally_spans(samples: list[BallSample], fps: float, settings: RallySettings | None = None) -> list[Span]:
    """Turn a per-frame ball track into rally spans."""
    rules = settings or RallySettings()
    if not samples:
        return []
    active = _fast_high_ball(samples, rules, fps).astype(float)
    window = max(1, int(fps * rules.smooth_seconds))
    density = np.convolve(active, np.ones(window) / window, mode="same")
    times = [sample.time for sample, dense in zip(samples, density, strict=True) if dense >= rules.min_density]
    return _group_times(times, rules)


def track_fps(samples: list[BallSample]) -> float:
    """Frames per second of a saved track, from its sample count and time span."""
    if len(samples) < 2 or samples[-1].time <= samples[0].time:
        return 0.0
    return len(samples) / (samples[-1].time - samples[0].time)


def fast_ball_seconds(samples: list[BallSample], spans: list[Span], settings: RallySettings | None = None) -> list[float]:
    """Seconds of fast, high ball inside each span: the evidence a clip holds real play."""
    rules = settings or RallySettings()
    fps = track_fps(samples)
    if fps == 0.0:
        return [0.0 for _ in spans]
    times = np.array([sample.time for sample in samples])
    active = _fast_high_ball(samples, rules, fps)
    return [float(active[(times >= span.start) & (times <= span.end)].sum()) / fps for span in spans]


def last_fast_ball_times(samples: list[BallSample], spans: list[Span],
                         settings: RallySettings | None = None) -> list[float | None]:
    """The last moment of fast, high ball inside each span (None when there is none): after it, plus a moment
    for the ball to land, play is over and the clip runs on into celebration."""
    rules = settings or RallySettings()
    fps = track_fps(samples)
    if fps == 0.0:
        return [None for _ in spans]
    times = np.array([sample.time for sample in samples])
    active = _fast_high_ball(samples, rules, fps)
    ends: list[float | None] = []
    for span in spans:
        inside = times[active & (times >= span.start) & (times <= span.end)]
        ends.append(float(inside.max()) if inside.size else None)
    return ends


def _group_times(times: list[float], rules: RallySettings) -> list[Span]:
    groups: list[list[float]] = []
    for time in times:
        if groups and time - groups[-1][1] <= rules.max_gap_seconds:
            groups[-1][1] = time
        else:
            groups.append([time, time])
    return [
        Span(start - rules.pre_roll_seconds, end + rules.post_roll_seconds)
        for start, end in groups
        if end - start >= rules.min_length_seconds
    ]
