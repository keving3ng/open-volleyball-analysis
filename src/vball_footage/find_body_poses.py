"""Find the joints of the people around the ball at each proposed touch, for body_poses.py to read.

ViTPose (Apache-2.0) runs on the people Mask R-CNN finds near the ball. Only a few frames either side of each proposed
touch are looked at, since a whole match would take hours. Needs the `poses` extra and `open-volleyball-weights --poses`.
"""

import importlib.util
import json
from collections.abc import Iterator
from pathlib import Path

import cv2
import numpy as np

from vball_footage.ball import BallSample
from vball_footage.ball_path import read_ball_path
from vball_footage.body_outline import load_outliner
from vball_footage.body_poses import (
    POSES_FILE_NAME,
    BodyPoses,
    read_body_poses,
    write_body_poses,
)
from vball_footage.clothing import COLOURS_FILE_NAME, PARTS, colours_of, write_colours
from vball_footage.court import FRAME_HEIGHT, FRAME_WIDTH
from vball_footage.review import BALL_TRACK_FILE_NAME
from vball_footage.roster import TRACKS_FILE_NAME
from vball_footage.touches import beside_someone, boxes_by_tenth, propose_touches
from vball_footage.tracking import keep_only_above, select_device
from vball_footage.weights import POSE_MODEL_DIR, has_pose_model

NEEDED_PACKAGES = ("transformers", "scipy")
SECONDS_AROUND = 0.25  # looked at either side of each proposed touch
FRAMES_PER_SECOND = 15
CROP_WIDTH, CROP_HEIGHT = 1200, 960
BALL_FROM_TOP = 0.4  # of the crop: people are mostly below the ball
PERSON_LABEL, MIN_SCORE, SHORTEST_PERSON = 1, 0.35, 60
MOST_PEOPLE = 8  # the nearest to the ball
READ_THROUGH = 240  # frames: jumping in the video is slower than reading past fewer than this
JOINTS = 17
PROGRESS_FRAMES = 200


def can_find_poses() -> bool:
    return has_pose_model() and all(importlib.util.find_spec(name) is not None for name in NEEDED_PACKAGES)


def frames_to_look_at(moments: list[float], fps: float) -> list[int]:
    step = max(1, round(fps / FRAMES_PER_SECOND))
    around = {frame for time in moments
              for frame in range(round((time - SECONDS_AROUND) * fps), round((time + SECONDS_AROUND) * fps) + 1)}
    return sorted(frame for frame in around if frame >= 0 and frame % step == 0)


def crop_corner(ball: tuple[float, float]) -> tuple[int, int]:
    """The top left of the part of the frame that is looked at, all of it inside the frame."""
    return (int(np.clip(ball[0] - CROP_WIDTH / 2, 0, FRAME_WIDTH - CROP_WIDTH)),
            int(np.clip(ball[1] - CROP_HEIGHT * BALL_FROM_TOP, 0, FRAME_HEIGHT - CROP_HEIGHT)))


def nearest_people(boxes: np.ndarray, ball: tuple[float, float]) -> np.ndarray:
    """The few tall enough people nearest the ball, nearest first."""
    tall = boxes[boxes[:, 3] - boxes[:, 1] > SHORTEST_PERSON]
    across = np.maximum(np.maximum(tall[:, 0] - ball[0], ball[0] - tall[:, 2]), 0)
    down = np.maximum(np.maximum(tall[:, 1] - ball[1], ball[1] - tall[:, 3]), 0)
    return tall[np.argsort(np.hypot(across, down), kind="stable")[:MOST_PEOPLE]]


class PoseFinder:
    def __init__(self, device: str) -> None:
        from transformers import VitPoseForPoseEstimation, VitPoseImageProcessor

        self._device = device
        self._people = load_outliner(device)
        self._people.roi_heads.mask_roi_pool = None  # outlines aren't needed
        keep_only_above(self._people, MIN_SCORE)
        self._prepare = VitPoseImageProcessor.from_pretrained(POSE_MODEL_DIR, local_files_only=True)
        self._pose = VitPoseForPoseEstimation.from_pretrained(POSE_MODEL_DIR, local_files_only=True, use_safetensors=True).eval().to(device)

    def _boxes(self, frame_rgb: np.ndarray, ball: tuple[float, float]) -> np.ndarray:
        import torch

        left, top = crop_corner(ball)
        crop = np.ascontiguousarray(frame_rgb[top:top + CROP_HEIGHT, left:left + CROP_WIDTH])
        with torch.no_grad():
            found = self._people([torch.from_numpy(crop).permute(2, 0, 1).float().div(255).to(self._device)])[0]
        is_person = ((found["labels"] == PERSON_LABEL) & (found["scores"] >= MIN_SCORE)).cpu().numpy()
        return nearest_people(found["boxes"].cpu().numpy()[is_person] + [left, top, left, top], ball)

    def people_at(self, frame_bgr: np.ndarray, ball: tuple[float, float]) -> tuple[np.ndarray, np.ndarray]:
        """Boxes and joints of the people nearest the ball, in frame pixels."""
        import torch

        frame = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2RGB)
        boxes = self._boxes(frame, ball)
        if not len(boxes):
            return np.zeros((0, 4)), np.zeros((0, JOINTS, 3))
        with_sizes = np.column_stack([boxes[:, :2], boxes[:, 2:] - boxes[:, :2]])
        ready = self._prepare(frame, boxes=[with_sizes.tolist()], return_tensors="pt")["pixel_values"].to(self._device)
        with torch.no_grad():
            told = self._pose(pixel_values=ready)
        people = self._prepare.post_process_pose_estimation(told, boxes=[with_sizes])[0]
        return boxes, np.stack([np.column_stack([person["keypoints"].cpu().numpy(), person["scores"].cpu().numpy()]) for person in people])


def _frames(video: Path, wanted: list[int]) -> Iterator[tuple[int, np.ndarray]]:
    reader = cv2.VideoCapture(str(video))
    at = -READ_THROUGH - 1
    for frame in wanted:
        if frame - at > READ_THROUGH:
            reader.set(cv2.CAP_PROP_POS_FRAMES, frame)
            at = frame
        while at < frame:
            reader.grab()
            at += 1
        is_read, image = reader.read()
        at += 1
        if is_read:
            yield frame, cv2.resize(image, (FRAME_WIDTH, FRAME_HEIGHT)) if image.shape[1] != FRAME_WIDTH else image
    reader.release()


def run_find_colours(video: Path, review: Path) -> int:
    """What the people whose joints are already known were wearing. Returns how many were looked at."""
    poses = read_body_poses(review / POSES_FILE_NAME)
    if poses is None:
        return 0
    frames = np.round(poses.times * cv2.VideoCapture(str(video)).get(cv2.CAP_PROP_FPS)).astype(int)
    colours = np.full((len(frames), PARTS, 3), np.nan)
    for frame, image in _frames(video, sorted(set(frames.tolist()))):
        for row in np.flatnonzero(frames == frame):
            colours[row] = colours_of(image, poses.joints[row])
    write_colours(poses, colours, review / COLOURS_FILE_NAME)
    return len(frames)


def _proposed_moments(review: Path, ball: list[BallSample]) -> list[float]:
    spans = json.loads((review / "spans.json").read_text())["spans"]
    everyone = boxes_by_tenth(json.loads((review / TRACKS_FILE_NAME).read_text())["tracks"])
    return [time for span in spans
            for time in beside_someone(propose_touches(ball, float(span["start"]), float(span["end"])), ball, everyone)]


def run_find_poses(video: Path, review: Path) -> int:
    """Writes the joints file and returns how many frames were looked at."""
    ball = read_ball_path(review / BALL_TRACK_FILE_NAME)
    seen = [sample for sample in ball if sample.detected]
    seen_times = [sample.time for sample in seen]
    fps = cv2.VideoCapture(str(video)).get(cv2.CAP_PROP_FPS)
    wanted = frames_to_look_at(_proposed_moments(review, ball), fps)
    finder = PoseFinder(select_device())
    times, boxes, joints, colours = [], [np.zeros((0, 4))], [np.zeros((0, JOINTS, 3))], [np.zeros((0, PARTS, 3))]
    for count, (frame, image) in enumerate(_frames(video, wanted)):
        time = frame / fps
        place = (float(np.interp(time, seen_times, [sample.x for sample in seen])), float(np.interp(time, seen_times, [sample.y for sample in seen])))
        near, theirs = finder.people_at(image, place)
        times += [time] * len(near)
        boxes.append(near)
        joints.append(theirs)
        colours += [colours_of(image, person)[None] for person in theirs]
        if count % PROGRESS_FRAMES == 0:
            print(f"Looking at arms around the touches: {round(100 * count / len(wanted))}%", flush=True)
    poses = BodyPoses(np.array(times), np.concatenate(boxes), np.concatenate(joints))
    write_body_poses(poses, review / POSES_FILE_NAME)
    write_colours(poses, np.concatenate(colours), review / COLOURS_FILE_NAME)
    return len(wanted)
