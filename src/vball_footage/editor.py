"""Local timeline editor: serves a page on localhost where spans can be trimmed by hand."""

import errno
import json
import logging
import re
import threading
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, replace
from functools import lru_cache, partial
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Protocol
from urllib.parse import SplitResult, parse_qs, quote, unquote, urlsplit

import numpy as np

from vball_footage import team_guess
from vball_footage.app_version import app_version
from vball_footage.ball import (
    BallSample,
    last_fast_ball_times,
    read_ball_track,
)
from vball_footage.ball_path import (
    bend_times,
    contact_at,
    hidden_stretches,
    read_ball_path,
    smoothed,
)
from vball_footage.ball_spots import SPOTS_FILE_NAME
from vball_footage.block_jumps import BlockFinder
from vball_footage.body_outline import Outliner
from vball_footage.body_poses import POSES_FILE_NAME, read_body_poses
from vball_footage.button_report import button_labels, report_page
from vball_footage.button_use import (
    USE_FILE_NAME,
    add_uses,
    is_counting,
    read_uses,
    uses_from,
)
from vball_footage.camera_file import CAMERA_FILE_NAME, read_camera
from vball_footage.camera_moves import camera_moves
from vball_footage.camera_solver import CameraJob, use_found_camera
from vball_footage.card_answers import (
    answer_from,
    apply_answer,
    fill_in,
    ids_in_marks,
    still_filled,
)
from vball_footage.card_order import split_by_team
from vball_footage.clothing import COLOURS_FILE_NAME, Wardrobe, read_colours
from vball_footage.court import (
    COURT_FILE_NAME,
    court_maps_from,
    court_payload,
    court_state,
    frame_at,
    read_court_maps,
    write_court_maps,
)
from vball_footage.court_frame import FRAME_FILE_NAME, court_frame
from vball_footage.court_heat import court_heat
from vball_footage.court_lines import FloorLine, find_floor_lines
from vball_footage.dead_time import Span
from vball_footage.empty_court import empty_court
from vball_footage.ending_guess import guess_endings, guess_winners_by_how
from vball_footage.export import (
    ExportOptions,
    export_file_name,
    has_audio,
    options_from,
    plan_segments,
    render_export,
)
from vball_footage.fill_names import names_to_fill
from vball_footage.find_players_job import FindPlayersJob, SearchInLine
from vball_footage.guide import (
    clips_to_check,
    finish_step,
    guide_state,
    settled_clips,
    unsure_clips,
)
from vball_footage.highlights import highlight_clips
from vball_footage.kept_labels import (
    follow_clips,
    unmatched_outcomes,
    with_unshown_touches,
)
from vball_footage.known_gym import FittedVideo, known_court
from vball_footage.known_looks import (
    guess_on_team,
    known_looks,
    looks_in,
)
from vball_footage.lineup_stills import lineup_stills, still_picture
from vball_footage.match_view import match_view
from vball_footage.missed_touches import dismiss, dismissal_from, read_dismissed
from vball_footage.people import (
    Card,
    Clip,
    card_json,
    cards_by_guess,
    cards_left,
    clips_from,
    person_picture,
)
from vball_footage.player_export import (
    EXPORTS_FOLDER,
    GamePart,
    game_part,
    player_file_name,
    render_games,
)
from vball_footage.player_pages import LibraryVideo, players_across
from vball_footage.player_stats import player_stats
from vball_footage.player_suggest import Suggester, on_court_tracks, split_touched
from vball_footage.rally_checks import answer_doubt, doubts_state
from vball_footage.rally_outcomes import (
    OUTCOMES_FILE_NAME,
    SIDES,
    RallyOutcome,
    outcomes_from,
    outcomes_state,
    read_outcomes,
    set_ending,
    write_outcomes,
)
from vball_footage.rally_sides import (
    our_sides_seen,
    side_of_ours,
    teams_they_stand_with,
)
from vball_footage.reid import (
    EMBEDDINGS_FILE_NAME,
    OUTLINED,
    ReidModel,
    embed_tracks,
    embeddings_preparation,
    has_track_embeddings,
    read_track_embeddings,
    tracks_fingerprint,
)
from vball_footage.render_job import RenderJob
from vball_footage.review import read_trim, write_spans_json, write_trim_json
from vball_footage.roster import (
    BOXES_FILE_NAME,
    ROSTER_FILE_NAME,
    TRACKS_FILE_NAME,
    Roster,
    known_names,
    player_for,
    read_roster,
    roster_from,
    stretches_of,
    write_named_boxes,
    write_roster,
)
from vball_footage.run_guesses import guess_from_game, seen_from_sides
from vball_footage.run_names import NamedGame, named_game, names_to_offer, run_of
from vball_footage.shirts import (
    SHIRT_COLOURS_FILE_NAME,
    ShirtMatch,
    same_shirt,
    shirt_colours,
)
from vball_footage.stretch_cut import cut_times, embed_stretch_ahead
from vball_footage.stretch_strip import STRIP_MOMENTS, stretch_strip
from vball_footage.stretch_vectors import (
    STRETCH_VECTORS_FILE_NAME,
    StretchKey,
    read_stretch_vectors,
    write_stretch_vectors,
)
from vball_footage.touch_checks import CHECKS_FILE_NAME, read_touch_checks
from vball_footage.touch_guesses import TouchGuesser, touches_state
from vball_footage.touches import (
    SAME_TOUCH_SECONDS,
    TOUCHES_FILE_NAME,
    TouchLabels,
    ball_at,
    read_touches,
    sightings_of,
    touches_from,
    write_touches,
)
from vball_footage.tracking import DETECTIONS_FILE_NAME
from vball_footage.two_teams import (
    TEAM_FILE_NAME,
    TeamSheet,
    by_side,
    keep_sides_of_renamed,
    only_our_team,
    opponents_in,
    read_sheet,
    sheet_from,
    write_sheet,
)
from vball_footage.whole_file import all_or_none, version_of, write_whole
from vball_footage.whole_video import Guess, sure_names

STATIC_DIR = Path(__file__).parent / "static"
VERSION_HEADER = "X-Version"  # which version of the labels a page changed: see version_of
STALE = 412
TRIMMED_FILE_NAME = "trimmed_clips.json"  # what the trim dropped or cut, so widening it brings them back
VIDEO_HEADER = "X-Video"  # the id of the video a page is saving for
CHUNK_BYTES = 1024 * 1024
RANGE_PATTERN = re.compile(r"bytes=(\d*)-(\d*)")
FLOOR_TOP = 0.3  # of frame height: the floor is below this in every gym seen so far
MAX_BODY_BYTES = 1024 * 1024
# A clip with less fast, high ball than this is shown as "check": in tests on 7 gyms it caught every
# false clip, and also flagged real failed serves, so it marks clips for review and never removes them.
BALL_LANDS_SECONDS = 1.5  # from the last fast ball to the ball being down


@dataclass(frozen=True)
class EditorFiles:
    video: Path
    proxy: Path
    duration: float
    spans_json: Path
    trim_json: Path
    ball_track: Path | None = None


EXPORTS_DIR_NAME = "exports"


class VideoLibrary(Protocol):
    def listing(self) -> list[dict[str, object]]: ...

    def files_for(self, index: int) -> EditorFiles: ...

    def thumbnail(self, index: int) -> Path | None: ...

    def add(self, source: str) -> str: ...

    def jobs(self) -> list[dict[str, object]]: ...

    def collections(self) -> dict[str, object]: ...

    def set_archived(self, video_id: str, archived: bool) -> bool: ...

    @property
    def root(self) -> Path: ...

    def remembered_video(self) -> str | None: ...

    def remember_video(self, video_id: str) -> None: ...


class EditorSession:
    """The video being edited. With a library, the editor can switch to another processed video."""

    def __init__(self, files: EditorFiles | None, library: VideoLibrary | None = None) -> None:
        self._lock = threading.Lock()
        self._library = library
        self._files = files
        self._render_job = RenderJob()
        self.player_export_job = RenderJob()  # its own, so it is never offered as the open match's export
        self.player_exported = ""  # whose clips that job was last started for
        self.find_players_job = FindPlayersJob(library.root if library is not None else None)
        self.camera_job = CameraJob()
        self._current_id: str | None = None  # not its place in the list, which changes when videos are added or renamed
        # Reopen the video that was open when the server last stopped, so an editor page left open keeps
        # working across a restart instead of every request failing with "No video open".
        remembered = library.remembered_video() if library is not None else None
        if remembered is not None:
            self.open_by_id(remembered)

    @property
    def files(self) -> EditorFiles | None:
        with self._lock:
            return self._files

    @property
    def render_job(self) -> RenderJob:
        return self._render_job

    def roster_paths(self) -> list[Path]:
        """Every video's roster file: the whole library's, or just this video's."""
        return [review / ROSTER_FILE_NAME for _, _, review in self._reviews()]

    def names_offered(self, files: EditorFiles) -> dict[str, object]:
        """Whose names to offer in this video's name boxes."""
        return asdict(names_to_offer(files.spans_json.parent, self.run_with(files), known_names(self.roster_paths())))

    def run_with(self, files: EditorFiles) -> list[Path]:
        """The review folders of the other games of this video's run."""
        titles = {review: name for _, name, review in self._reviews()}
        review = files.spans_json.parent
        return [other for other, title in titles.items() if other != review and run_of(title) == run_of(titles.get(review, ""))]

    @property
    def has_library(self) -> bool:
        return self._library is not None

    @property
    def library_root(self) -> Path | None:
        return self._library.root if self._library is not None else None

    def library_state(self) -> dict[str, object]:
        if self._library is None:
            return {"library": False, "current": None, "videos": [], "processing": []}
        videos = self._videos_with_steps()
        current = next((index for index, video in enumerate(videos) if video["id"] == self._current_id), None)
        return {"library": True, "current": current, "videos": videos,
                "processing": self._library.jobs()}

    def _videos_with_steps(self) -> list[dict[str, object]]:
        """The library's videos, each with how far through the guide it is."""
        videos = []
        for index, video in enumerate(self._library.listing()):
            files = self._library.files_for(index)
            videos.append(video | {"steps": guide_state(files.spans_json.parent, files.ball_track)})
        return videos

    def guide(self, files: EditorFiles) -> dict[str, object]:
        """The open video's steps, for the bar at the top of every page."""
        review = files.spans_json.parent
        return {"video": self.current_video_id(), "name": self._current_name(), "library": self.has_library, "steps": guide_state(review, files.ball_track),
                "find_players": asdict(self.find_players_job.status(review.parent)),
                "guesses_ready": has_track_embeddings(review / EMBEDDINGS_FILE_NAME, review / "tracks.json")}

    def processing(self) -> list[dict[str, object]]:
        """Everything the computer is working on, for the bar docked on every page: videos being cut, then player searches."""
        cuts = [{"kind": "cut", "video": None, "name": job["source"], "state": job["state"], "message": job["last_line"], "ended_at": None}
                for job in (self._library.jobs() if self._library else [])]
        searches = self.find_players_job.line()
        return cuts + self._named_searches(searches) if searches else cuts

    def _named_searches(self, searches: list[SearchInLine]) -> list[dict[str, object]]:
        videos = {folder: (video_id, name) for video_id, name, folder in self._work_dirs()}
        return [{"kind": "players", "video": videos[search.work_dir][0], "name": videos[search.work_dir][1], **asdict(search.status),
                 "ended_at": search.ended_at} for search in searches if search.work_dir in videos]

    def _work_dirs(self) -> list[tuple[str | None, str, Path]]:
        """Each video's id, name and folder."""
        return [(video_id, name, review.parent) for video_id, name, review in self._reviews()]

    def _reviews(self) -> list[tuple[str | None, str, Path]]:
        """Each video's id, name and review folder: the whole library's, or just this video's."""
        if self._library is None:
            return [(None, "This video", self._files.spans_json.parent)] if self._files else []
        return [(str(video["id"]), str(video["name"]), self._library.files_for(index).spans_json.parent)
                for index, video in enumerate(self._library.listing())]

    def leave_search_line(self, video_id: str) -> bool:
        folder = next((folder for known_id, _, folder in self._work_dirs() if known_id == video_id), None)
        return folder is not None and self.find_players_job.leave_line(folder)

    def _current_name(self) -> str:
        videos = self._library.listing() if self._library else []
        return next((str(video["name"]) for video in videos if video["id"] == self._current_id), "")

    def thumbnail(self, index: int) -> Path | None:
        return self._library.thumbnail(index) if self._library else None

    def collections(self) -> dict[str, object]:
        return self._library.collections() if self._library else {"collections": []}

    def players(self) -> list[dict[str, object]]:
        """Every named person across the library's videos (or the open video alone), with their games."""
        return players_across([LibraryVideo(video_id or "", name, review) for video_id, name, review in self._reviews()])

    def files_of_videos(self) -> dict[str, EditorFiles]:
        """Every library video's files by id, or the open video's alone under the empty id."""
        if self._library is None:
            return {"": self._files} if self._files else {}
        return {str(video["id"]): self._library.files_for(index) for index, video in enumerate(self._library.listing())}

    def player_exports_dir(self) -> Path | None:
        if self._library is not None:
            return self._library.root / EXPORTS_FOLDER
        return self._files.spans_json.parent / EXPORTS_DIR_NAME if self._files else None

    def rendering(self) -> bool:
        return any(job.status().state == "running" for job in (self._render_job, self.player_export_job))

    def other_videos(self) -> list[FittedVideo]:
        """The rest of the library, whose courts may do for this video."""
        if self._library is None:
            return []
        videos = [(video, self._library.files_for(index)) for index, video in enumerate(self._library.listing())]
        return [FittedVideo(str(video["name"]), files.proxy, files.spans_json) for video, files in videos if video["id"] != self._current_id]

    def add(self, source: str) -> str | None:
        """Start cutting a new video. None without a library; ValueError for a bad source."""
        return self._library.add(source) if self._library else None

    def set_archived(self, video_id: str, archived: bool) -> bool:
        return self._library is not None and self._library.set_archived(video_id, archived)

    def current_video_id(self) -> str | None:
        return self._current_id

    def id_of(self, files: EditorFiles) -> str | None:
        """These files' video, or None when another was opened since they were looked up."""
        video_id = self._current_id
        return video_id if self.files == files else None

    def open_by_id(self, video_id: str) -> bool:
        """Switch to the library video with this id. True when it is open now, including when it already was."""
        if self._library is None:
            return False
        ids = [video.get("id") for video in self._library.listing()]
        if video_id not in ids:
            return False
        return video_id == self._current_id or self.open(ids.index(video_id))

    def open(self, index: int) -> bool:
        """Switch to library video `index`. Refused (False) while a render is running or the index is unknown."""
        videos = self._library.listing() if self._library is not None else []
        if self._library is None or not 0 <= index < len(videos):
            return False
        video_id = str(videos[index]["id"])
        with self._lock:
            if self._render_job.status().state == "running":
                return False
            self._files = self._library.files_for(index)
            self._current_id = video_id
        self._library.remember_video(video_id)
        return True


def start_export(files: EditorFiles, job: RenderJob, options: ExportOptions) -> bool | None:
    """Start exporting the saved clips with these options. None when there are no clips to export."""
    saved = json.loads(files.spans_json.read_text()) if files.spans_json.exists() else {"spans": []}
    clips = _spans_from(saved, "spans")
    if not clips and options.dead_time != "keep":
        return None
    trim = read_trim(files.trim_json) or (0.0, files.duration)
    if options.highlight_minutes:
        clips = highlight_clips(files.spans_json.parent, files.ball_track, clips, trim, options)
        if not clips:
            return None
    segments = plan_segments(clips, trim, options)
    out_path = files.spans_json.parent / EXPORTS_DIR_NAME / export_file_name(options)
    return job.start(out_path, len(clips), lambda partial: render_export(files.video, segments, options, partial))


def start_player_export(session: EditorSession, payload: dict[str, object], options: ExportOptions) -> bool | None:
    """Start exporting one player's clips from the chosen games. None when they have no clips there.
    The name and games are looked up in our own list, so nothing from the page is used as a path."""
    person = next((person for person in session.players() if person["key"] == payload.get("player")), None)
    chosen = payload.get("games")
    on_court = payload.get("on_court") is True
    folder = session.player_exports_dir()
    if person is None or folder is None or not isinstance(chosen, list):
        return None
    files_of = session.files_of_videos()
    parts: list[GamePart] = []
    used: list[str] = []
    for video_id, files in files_of.items():
        games = [game for game in person["games"] if game["video_id"] == video_id and video_id in chosen]
        clips = sorted({(clip["start"], clip["end"]) for game in games for clip in game["clips"]
                        if on_court or clip["touches"]})
        if not clips or not files.video.is_file():
            continue
        trim = read_trim(files.trim_json) or (0.0, files.duration)
        part = game_part(files.video, [Span(start, end) for start, end in clips], trim, options)
        if part is not None:
            parts.append(part)
            used.append(video_id)
    if not parts:
        return None
    out_path = folder / player_file_name(str(person["key"]), used, on_court, options)
    count = sum(len(part.segments) for part in parts)
    started = session.player_export_job.start(out_path, count, lambda partial: render_games(parts, options, partial))
    if started:
        session.player_exported = str(person["key"])
    return started


def make_handler(session: EditorSession, port: int) -> type[BaseHTTPRequestHandler]:
    allowed_hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}
    allowed_origins = {f"http://127.0.0.1:{port}", f"http://localhost:{port}"}

    class EditorHandler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802 - http.server naming
            if not self._host_allowed():
                self.send_error(403)
                return
            route = urlsplit(self.path)
            if route.path == "/" and session.has_library:
                self._send_page("library.html")
            elif route.path == "/edit" and session.has_library:
                self._edit_library_video(parse_qs(route.query).get("video", [""])[0])
            elif route.path in ("/outcomes", "/touches"):  # two pages before they became one
                self.send_response(302)
                self.send_header("Location", "/rallies?step=rallies")
                self.end_headers()
            elif route.path in ("/rallies", "/check", "/stats", "/people"):
                self._send_step_page(route)
            elif route.path in ("/loading.js", "/guide.js", "/newer_version.js", "/dock.js", "/teams.js", "/court_camera.js", "/lineup.js", "/positions.js", "/sound.js"):
                self._send_bytes((STATIC_DIR / route.path.removeprefix("/")).read_bytes(), "text/javascript; charset=utf-8")
            elif route.path in ("/button_use.js", "/buttons") and self._use_path() is not None:
                self._send_button_use(route.path)
            elif route.path == "/api/version":
                self._send_bytes(json.dumps({"version": app_version(), "video": session.current_video_id()}).encode(), "application/json")
            elif route.path in ("/", "/edit"):  # the editor keeps its view in the query string
                self._send_page("editor.html")
            elif self.path.startswith("/api/thumb/"):
                self._send_thumbnail(self.path.removeprefix("/api/thumb/").split("?")[0])
            elif route.path == "/collections" and session.has_library:
                self._send_page("collections.html")
            elif route.path in ("/players", "/player"):
                self._send_page("players.html")
            elif self.path == "/api/players":
                self._send_bytes(json.dumps({"players": session.players()}).encode(), "application/json")
            elif self.path == "/api/player_export":
                status = asdict(session.player_export_job.status()) | {"player": session.player_exported}
                self._send_bytes(json.dumps(status).encode(), "application/json")
            elif self.path == "/api/player_export/download":
                self._send_download(session.player_export_job.output)
            elif self.path == "/api/collections":
                self._send_bytes(json.dumps(session.collections()).encode(), "application/json")
            elif self.path == "/api/library":
                self._send_bytes(json.dumps(session.library_state()).encode(), "application/json")
            elif self.path == "/api/processing":
                self._send_bytes(json.dumps({"jobs": session.processing()}).encode(), "application/json")
            elif self.path == "/api/render":
                self._send_bytes(json.dumps(asdict(session.render_job.status())).encode(), "application/json")
            elif self.path == "/api/export/download":
                self._send_download(session.render_job.output)
            elif session.files is None:
                self.send_error(409, "No video open")
            else:
                self._get_video_route(session.files)

        def _get_video_route(self, files: EditorFiles) -> None:
            if self.path == "/api/spans":
                self._send_saved([files.spans_json, files.trim_json], lambda: json.loads(_read_state(files)))
            elif self.path == "/api/guide":
                self._send_bytes(json.dumps(session.guide(files)).encode(), "application/json")
            elif self.path == "/api/tracks":
                self._send_file_json(files.spans_json.parent / TRACKS_FILE_NAME)
            elif self.path == "/api/known_names":
                self._send_bytes(json.dumps(session.names_offered(files) | {"video": session.id_of(files)}).encode(), "application/json")
            elif self.path.startswith("/api/person_picture"):
                self._send_person_picture(files, parse_qs(urlsplit(self.path).query))
            elif self.path == "/api/teams":
                self._send_bytes(json.dumps(_teams_page(files)).encode(), "application/json")
            elif self.path == "/api/people/stills":
                self._send_bytes(json.dumps({"stills": _lineup(files, session.run_with(files))}).encode(), "application/json")
            elif self.path.startswith("/api/people/still?"):
                self._send_still(files, parse_qs(urlsplit(self.path).query).get("t", [""])[0])
            elif self.path == "/api/people":
                self._send_saved([files.spans_json.parent / ROSTER_FILE_NAME], lambda: _people_state(files, session.roster_paths(), session.run_with(files))
                                 | session.names_offered(files) | {"video": session.id_of(files)})
            elif self.path == "/api/roster":
                path = files.spans_json.parent / ROSTER_FILE_NAME
                self._send_saved([path], lambda: _roster_page(files))
            elif self.path.startswith("/api/cut"):
                self._send_cut(files, parse_qs(urlsplit(self.path).query))
            elif self.path.startswith("/api/stretch"):
                query = parse_qs(urlsplit(self.path).query)
                self._send_stretch(files, query)
            elif self.path.startswith("/api/suggestions"):
                self._send_suggestions(files, parse_qs(urlsplit(self.path).query))
            elif self.path.startswith("/api/same_shirt"):
                self._send_same_shirt(files, parse_qs(urlsplit(self.path).query).get("track", [""])[0])
            elif self.path.startswith("/api/court/lines"):
                self._send_court_lines(files, parse_qs(urlsplit(self.path).query).get("t", ["0"])[0])
            elif self.path == "/api/camera":
                self._send_bytes(json.dumps(session.camera_job.state(files.spans_json.parent)).encode(), "application/json")
            elif self.path == "/api/camera_moves":
                moves = camera_moves(files.proxy, files.spans_json.parent)
                body = {"moves": [{"start": start, "end": end} for start, end in moves]}
                self._send_bytes(json.dumps(body).encode(), "application/json")
            elif self.path == "/api/match":
                self._send_bytes(json.dumps(_match_page(files)).encode(), "application/json")
            elif self.path == "/api/stats":
                self._send_bytes(json.dumps(_stats_page(files)).encode(), "application/json")
            elif self.path == "/api/doubts":
                self._send_bytes(json.dumps(doubts_state(files.spans_json.parent, _saved_spans(files))).encode(), "application/json")
            elif self.path == "/api/touches":
                self._send_saved([files.spans_json.parent / TOUCHES_FILE_NAME], lambda: _touches_page(files))
            elif self.path.startswith("/api/touches/choices"):
                time = _float_or_none(parse_qs(urlsplit(self.path).query).get("t", [""])[0])
                guess = _touchers_at(files, time) if time is not None else {"choices": [], "chance": None}
                place = _ball_place(files, time) if time is not None else {"ball": None, "is_estimate": True}
                self._send_bytes(json.dumps({**guess, **place}).encode(), "application/json")
            elif self.path.startswith("/api/ball_path"):
                query = parse_qs(urlsplit(self.path).query)
                start, end = (_float_or_none(query.get(name, [""])[0]) for name in ("start", "end"))
                path, hidden = _ball_path(files, start, end) if start is not None and end is not None else ([], [])
                self._send_bytes(json.dumps({"path": path, "hidden": hidden}).encode(), "application/json")
            elif self.path == "/api/outcomes":
                self._send_saved([files.spans_json.parent / OUTCOMES_FILE_NAME], lambda: _outcomes_page(files))
            elif self.path.startswith("/api/court/empty"):
                self._send_empty_court(files, parse_qs(urlsplit(self.path).query).get("t", [""])[0])
            elif self.path == "/api/court/frame":
                self._send_bytes(json.dumps(_court_frame(files)).encode(), "application/json")
            elif self.path in ("/api/court", "/api/court?guess=1"):
                trim = read_trim(files.trim_json)
                fresh = self.path.endswith("?guess=1")
                start = trim[0] if trim else 0.0
                self._send_saved([_court_path(files)], lambda: _court_page(files, start, fresh, session))
            elif self.path == "/api/sound":
                heard = [path for path, video in (("/video", files.video), ("/proxy", files.proxy)) if has_audio(video)]
                self._send_bytes(json.dumps({"with_sound": heard}).encode(), "application/json")
            elif self.path == "/video":
                self._send_video(files.video)
            elif self.path == "/proxy":
                self._send_video(files.proxy)
            else:
                self.send_error(404)

        def do_PUT(self) -> None:  # noqa: N802 - http.server naming
            if not self._host_allowed() or not self._origin_allowed():
                self.send_error(403)
                return
            files = session.files
            if self._is_for_another_video():
                self.send_error(409, "Another video is open")
                return
            if self.path == "/api/court" and files is not None:
                self._put_court(files)
                return
            if self.path == "/api/roster" and files is not None:
                self._put_roster(files)
                return
            if self.path == "/api/people" and files is not None:
                self._put_card_answer(files)
                return
            if self.path == "/api/people/team" and files is not None:
                self._put_team(files)
                return
            if self.path == "/api/people/fill" and files is not None:
                self._change_names(files, lambda: {"filled": _fill_in_names(files)})
                return
            if self.path == "/api/touches" and files is not None:
                self._put_touches(files)
                return
            if self.path == "/api/touches/hints" and files is not None:
                self._put_hint_answer(files)
                return
            if self.path == "/api/doubts" and files is not None:
                self._put_doubt_answer(files)
                return
            if self.path == "/api/outcomes" and files is not None:
                self._put_outcomes(files)
                return
            if self.path == "/api/rallies" and files is not None:
                self._put_rallies(files)
                return
            if self.path != "/api/spans" or files is None:
                self.send_error(404)
                return
            payload = self._read_payload() if self._is_json() else None
            if payload is None:
                self.send_error(400)
                return
            self._save_labels([files.spans_json, files.trim_json], partial(_write_moved_clips, files, payload))

        def do_POST(self) -> None:  # noqa: N802 - http.server naming
            """POST /api/render renders the clips as last saved; POST /api/open switches library video."""
            if not self._host_allowed() or not self._origin_allowed():
                self.send_error(403)
                return
            if self.path == "/api/button_use":
                self._count_buttons()
                return
            if self.path == "/api/open":
                self._open_video()
                return
            if self.path == "/api/add":
                self._add_video()
                return
            if self.path == "/api/archive":
                self._archive_video()
                return
            if self.path == "/api/find_players/leave":  # from any page, about any video
                self._leave_search_line()
                return
            if self.path == "/api/player_export":  # from the players page, about any videos
                self._export_player()
                return
            files = session.files
            if self._is_for_another_video():
                self.send_error(409, "Another video is open")
                return
            if self.path == "/api/find_players" and files is not None:
                self._find_players(files)
                return
            if self.path == "/api/camera/find" and files is not None:
                self._find_camera(files)
                return
            if self.path == "/api/camera/use" and files is not None:
                self._use_camera(files)
                return
            if self.path == "/api/guide/finish" and files is not None:
                self._finish_step(files)
                return
            if self.path != "/api/render" or files is None:
                self.send_error(404)
                return
            options = options_from(self._read_json()) if self._is_json() else None
            if options is None:
                self.send_error(400, "Bad export options")
                return
            if session.player_export_job.status().state == "running":
                self.send_error(409, "A player's clips are being exported")
                return
            started = start_export(files, session.render_job, options)
            if started is None:
                self.send_error(409, "No clips to export")
                return
            self._send_bytes(json.dumps({"started": started}).encode(), "application/json")

        def _export_player(self) -> None:
            payload = self._read_json() if self._is_json() else None
            options = options_from(payload) if payload is not None else None
            if not isinstance(payload, dict) or options is None:
                self.send_error(400, "Bad export options")
                return
            if session.rendering():
                self.send_error(409, "Another export is running")
                return
            started = start_player_export(session, payload, replace(options, dead_time="remove"))
            if started is None:
                self.send_error(409, "No clips to export")
                return
            self._send_bytes(json.dumps({"started": started}).encode(), "application/json")

        def _find_players(self, files: EditorFiles) -> None:
            if not self._is_json():
                self.send_error(415)
                return
            if not session.find_players_job.start(files.spans_json.parent.parent):
                self.send_error(409, "Already finding players")
                return
            self._send_bytes(b'{"started": true}', "application/json")

        def _leave_search_line(self) -> None:
            body = self._read_json() if self._is_json() else None
            video = body.get("video") if isinstance(body, dict) else None
            if not isinstance(video, str) or not session.leave_search_line(video):
                self.send_error(400, "Not waiting in line")
                return
            self._send_bytes(b'{"left": true}', "application/json")

        def _find_camera(self, files: EditorFiles) -> None:
            if not self._is_json():
                self.send_error(415)
                return
            trim, maps = read_trim(files.trim_json), read_court_maps(_court_path(files))
            at = max(trim[0] if trim else 0.0, maps[0].valid_from if maps else 0.0)
            started = session.camera_job.start(files.spans_json.parent, files.proxy, at)
            self._send_bytes(json.dumps({"started": started}).encode(), "application/json")

        def _use_camera(self, files: EditorFiles) -> None:
            body = self._read_json() if self._is_json() else None
            wanted = body.get("use") if isinstance(body, dict) else None
            if not isinstance(wanted, bool) or not use_found_camera(files.spans_json.parent, wanted):
                self.send_error(400, "No camera to use")
                return
            self._send_bytes(json.dumps(session.camera_job.state(files.spans_json.parent)).encode(), "application/json")

        def _archive_video(self) -> None:
            body = self._read_json() if self._is_json() else None
            wanted = (body.get("id"), body.get("archived")) if isinstance(body, dict) else (None, None)
            if not isinstance(wanted[0], str) or not isinstance(wanted[1], bool) or not session.set_archived(*wanted):
                self.send_error(400, "No such video")
                return
            self._send_bytes(b'{"saved": true}', "application/json")

        def _finish_step(self, files: EditorFiles) -> None:
            body = self._read_json() if self._is_json() else None
            name = body.get("step") if isinstance(body, dict) else None
            if not isinstance(name, str) or not finish_step(files.spans_json.parent, name):
                self.send_error(400, "No such step")
                return
            self._send_bytes(b'{"saved": true}', "application/json")

        def _read_json(self) -> object:
            length = int(self.headers.get("Content-Length", "0"))
            if length <= 0 or length > MAX_BODY_BYTES:
                return None
            try:
                return json.loads(self.rfile.read(length))
            except json.JSONDecodeError:
                return None

        def _send_download(self, path: Path | None) -> None:
            if path is None or not path.exists():
                self.send_error(404, "No finished export")
                return
            self.send_response(200)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Content-Disposition", f'attachment; filename="{path.name}"')
            self.send_header("Content-Length", str(path.stat().st_size))
            self.end_headers()
            with path.open("rb") as handle:
                while chunk := handle.read(CHUNK_BYTES):
                    self.wfile.write(chunk)

        def _send_thumbnail(self, index_text: str) -> None:
            path = session.thumbnail(int(index_text)) if index_text.isdigit() else None
            if path is None:
                self.send_error(404)
                return
            self._send_bytes(path.read_bytes(), "image/jpeg")

        def _add_video(self) -> None:
            if not self._is_json():
                self.send_error(415)
                return
            length = int(self.headers.get("Content-Length", "0"))
            if length <= 0 or length > MAX_BODY_BYTES:
                self.send_error(400)
                return
            try:
                source = json.loads(self.rfile.read(length)).get("source")
            except (json.JSONDecodeError, AttributeError):
                self.send_error(400)
                return
            if not isinstance(source, str) or not source.strip():
                self.send_error(400, "Give a link or a file path")
                return
            try:
                name = session.add(source.strip())
            except ValueError as error:
                self.send_error(400, str(error))
                return
            if name is None:
                self.send_error(404)
                return
            self._send_bytes(json.dumps({"name": name}).encode(), "application/json")

        def _open_video(self) -> None:
            if not self._is_json():
                self.send_error(415)
                return
            length = int(self.headers.get("Content-Length", "0"))
            if length <= 0 or length > MAX_BODY_BYTES:
                self.send_error(400)
                return
            try:
                index = json.loads(self.rfile.read(length)).get("index")
            except (json.JSONDecodeError, AttributeError):
                self.send_error(400)
                return
            if not isinstance(index, int) or isinstance(index, bool) or not session.open(index):
                self.send_error(409, "Cannot open that video now")
                return
            self._send_bytes(b'{"opened": true}', "application/json")

        def _use_path(self) -> Path | None:
            """Where button use is counted, or None when it isn't."""
            root = session.library_root
            return root / USE_FILE_NAME if root is not None and is_counting() else None

        def _send_button_use(self, asked: str) -> None:
            path = self._use_path()
            if path is None or asked == "/button_use.js":
                self._send_bytes((STATIC_DIR / "button_use.js").read_bytes(), "text/javascript; charset=utf-8")
                return
            page = report_page(*read_uses(path), button_labels(STATIC_DIR))
            self._send_bytes(page.encode(), "text/html; charset=utf-8")

        def _count_buttons(self) -> None:
            path = self._use_path()
            if path is None:
                self.send_error(404)
                return
            uses = uses_from(self._read_json()) if self._is_json() else None
            if uses is None:
                self.send_error(400)
                return
            add_uses(path, uses)
            self._send_bytes(b"{}", "application/json")

        def _read_payload(self) -> dict[str, object] | None:
            length = int(self.headers.get("Content-Length", "0"))
            if length <= 0 or length > MAX_BODY_BYTES:
                return None
            try:
                payload = json.loads(self.rfile.read(length))
            except json.JSONDecodeError:
                return None
            return payload if _valid_payload(payload) else None

        def _put_roster(self, files: EditorFiles) -> None:
            roster = roster_from(self._read_json()) if self._is_json() else None
            if roster is None:
                self.send_error(400, "Bad roster")
                return
            review = files.spans_json.parent

            def write() -> None:
                keep_sides_of_renamed(review, read_roster(review / ROSTER_FILE_NAME), roster)
                write_roster(roster, review / ROSTER_FILE_NAME)
                write_named_boxes(review / TRACKS_FILE_NAME, roster, review / BOXES_FILE_NAME)

            with _ROSTER_LOCK:
                self._save_labels([review / ROSTER_FILE_NAME], write)

        def _put_card_answer(self, files: EditorFiles) -> None:
            answer = answer_from(self._read_json()) if self._is_json() else None
            if answer is None:
                self.send_error(400, "Bad answer")
                return
            touching = _players_touching(files.spans_json.parent)
            self._change_names(files, lambda: _change_roster(files, lambda roster: apply_answer(roster, answer, touching)))

        def _put_team(self, files: EditorFiles) -> None:
            sheet = sheet_from(self._read_json()) if self._is_json() else None
            if sheet is None:
                self.send_error(400, "Bad team")
                return
            write_sheet(files.spans_json.parent, sheet)
            placed = _place_the_rest(files) or sheet
            self._send_bytes(json.dumps({"saved": True, "team": placed.team, "opponents": placed.opponents}).encode(), "application/json")

        def _change_names(self, files: EditorFiles, change: Callable[[], dict[str, object] | None]) -> None:
            with _ROSTER_LOCK:
                self._save_labels([files.spans_json.parent / ROSTER_FILE_NAME], change)

        def _put_touches(self, files: EditorFiles) -> None:
            touches = touches_from(self._read_json()) if self._is_json() else None
            if touches is None:
                self.send_error(400, "Bad touches")
                return
            path = files.spans_json.parent / TOUCHES_FILE_NAME
            self._save_labels([path], partial(_write_shown_touches, files, touches))

        def _put_hint_answer(self, files: EditorFiles) -> None:
            """{"t", "dismissed"} says no to the missed-touch hint at this time, or takes that back. Never changes a label."""
            answer = dismissal_from(self._read_json()) if self._is_json() else None
            if answer is None:
                self.send_error(400, "Bad answer")
                return
            with _LABELS_LOCK:
                dismiss(files.spans_json.parent, *answer)
            self._send_bytes(b'{"saved": true}', "application/json")

        def _send_saved(self, paths: list[Path], read: Callable[[], dict[str, object]]) -> None:
            """What these files hold, with its version, for the page to say what it changed when it saves."""
            version = version_of(*paths)  # first: a save landing in between must make this one out of date
            self._send_bytes(json.dumps(read()).encode(), "application/json", version)

        def _save_labels(self, paths: list[Path], write: Callable[[], dict[str, object] | None]) -> None:
            """What writing returns is the answer. A page saves all of a kind at once, so one that read them before another tab's save would undo that save."""
            read = self.headers.get(VERSION_HEADER)
            with _LABELS_LOCK:
                is_stale = read is not None and read != version_of(*paths)
                answer = None if is_stale else write()
                version = version_of(*paths)
            if is_stale:
                self.send_error(STALE, "Changed in another tab")
                return
            self._send_bytes(json.dumps(answer or {"saved": True}).encode(), "application/json", version)

        def _put_doubt_answer(self, files: EditorFiles) -> None:
            """{"key", "is_right"} says a doubt is right as it is, or not after all; {"start", "how"} changes how a rally ended."""
            body = self._read_json() if self._is_json() else None
            answer = body if isinstance(body, dict) else {}
            review = files.spans_json.parent
            if isinstance(answer.get("key"), str) and isinstance(answer.get("is_right"), bool):
                answer_doubt(review, answer["key"], answer["is_right"])
            elif not _is_number(answer.get("start")) or not _change_ending(review, float(answer["start"]), answer.get("how")):
                self.send_error(400, "Bad answer")
                return
            self._send_bytes(b'{"saved": true}', "application/json")

        def _put_outcomes(self, files: EditorFiles) -> None:
            outcomes = outcomes_from(self._read_json()) if self._is_json() else None
            if outcomes is None:
                self.send_error(400, "Bad rally outcomes")
                return
            path = files.spans_json.parent / OUTCOMES_FILE_NAME
            self._save_labels([path], partial(_write_shown_outcomes, files, outcomes))

        def _put_rallies(self, files: EditorFiles) -> None:
            """{"clips", "touches", "outcomes", "read"}: every clip and label at once, all saved or none, as labels belong to
            clips by their times. "read" says which version of each the page changed."""
            edit = _rallies_edit_from(self._read_json()) if self._is_json() else None
            if edit is None:
                self.send_error(400, "Bad rallies")
                return
            versions = _write_rallies(files, edit)
            if versions is None:
                self.send_error(STALE, "Changed in another tab")
                return
            self._send_bytes(json.dumps({"versions": versions}).encode(), "application/json")

        def _send_file_json(self, path: Path) -> None:
            if not path.exists():
                self.send_error(404, "Not made yet")
                return
            self._send_bytes(path.read_bytes(), "application/json")

        def _put_court(self, files: EditorFiles) -> None:
            maps = court_maps_from(self._read_json()) if self._is_json() else None
            if maps is None:
                self.send_error(400, "Bad court map")
                return
            self._save_labels([_court_path(files)], partial(write_court_maps, maps, _court_path(files)))

        def _is_json(self) -> bool:
            """A cross-site page cannot send application/json without a CORS preflight, which this server refuses."""
            return self.headers.get("Content-Type", "").split(";")[0].strip() == "application/json"

        def _host_allowed(self) -> bool:
            return self.headers.get("Host") in allowed_hosts

        def _origin_allowed(self) -> bool:
            origin = self.headers.get("Origin")
            return origin is None or origin in allowed_origins

        def _send_cut(self, files: EditorFiles, query: dict[str, list[str]]) -> None:
            def index(name: str) -> int | None:
                text = query.get(name, [""])[0]
                return int(text) if text.isdigit() else None

            track, drop = index("track"), index("drop")
            if track is None or drop is None:
                self.send_error(400, "track and drop must be whole numbers")
                return
            review = files.spans_json.parent
            try:
                start, end = cut_times(files.proxy, review / TRACKS_FILE_NAME, read_roster(review / ROSTER_FILE_NAME),
                                       track, (index("before"), drop, index("after")), reid_model())
            except ValueError as error:
                self.send_error(400, str(error))
                return
            self._send_bytes(json.dumps({"start": start, "end": end}).encode(), "application/json")

        def _send_stretch(self, files: EditorFiles, query: dict[str, list[str]]) -> None:
            track_text, moments_text = query.get("track", [""])[0], query.get("moments", [""])[0]
            try:
                at = float(query["at"][0]) if "at" in query else None
            except ValueError:
                at = None
            if not track_text.lstrip("-").isdigit():
                self.send_error(400, "track must be a whole number")
                return
            moments = int(moments_text) if moments_text.isdigit() else STRIP_MOMENTS
            review = files.spans_json.parent
            strip = stretch_strip(files.proxy, review / TRACKS_FILE_NAME, read_roster(review / ROSTER_FILE_NAME),
                                  int(track_text), max(1, min(moments, STRIP_MOMENTS)),
                                  None if "quick" in query else OUTLINER.outline, at)  # finding the body takes most of the time
            if strip is None:
                self.send_error(404, "No such stretch")
                return
            self._send_bytes(strip, "image/jpeg")
            if moments == STRIP_MOMENTS and at is None:  # a strip, where × may come next: compare its samples ahead
                roster = read_roster(review / ROSTER_FILE_NAME)
                AHEAD.submit(embed_stretch_ahead, files.proxy, review / TRACKS_FILE_NAME, roster, int(track_text),
                             reid_model())

        def _send_person_picture(self, files: EditorFiles, query: dict[str, list[str]]) -> None:
            numbers = [_float_or_none(text) for text in [query.get("t", [""])[0], *query.get("box", [""])[0].split(",")]]
            if len(numbers) != 1 + BOX_EDGES or None in numbers:
                self.send_error(400, "t and box must be numbers")
                return
            time, *box = [number for number in numbers if number is not None]
            picture = person_picture(files.proxy, time, box)
            if picture is None:
                self.send_error(404, "No picture there")
                return
            self._send_bytes(picture, "image/jpeg")

        def _send_still(self, files: EditorFiles, time_text: str) -> None:
            time = _float_or_none(time_text)
            picture = still_picture(files.proxy, time) if time is not None else None
            if picture is None:
                self.send_error(404, "No picture there")
                return
            self._send_bytes(picture, "image/jpeg")

        def _send_same_shirt(self, files: EditorFiles, track_text: str) -> None:
            if not track_text.isdigit():
                self.send_error(400, "track must be a whole number")
                return
            matches = [asdict(match) for match in _same_shirt(files, int(track_text))]
            self._send_bytes(json.dumps({"matches": matches}).encode(), "application/json")

        def _send_suggestions(self, files: EditorFiles, query: dict[str, list[str]]) -> None:
            try:
                start, end = float(query.get("start", [""])[0]), float(query.get("end", [""])[0])
            except ValueError:
                self.send_error(400, "start and end must be numbers of seconds")
                return
            self._send_bytes(json.dumps(suggestions_between(files.spans_json.parent, files.proxy, start, end)).encode(),
                             "application/json")

        def _send_court_lines(self, files: EditorFiles, time_text: str) -> None:
            try:
                time = float(time_text)
            except ValueError:
                self.send_error(400, "t must be a number of seconds")
                return
            lines = court_lines_at(files.proxy, time)
            payload = [{"start": list(line.start), "end": list(line.end), "support": line.support} for line in lines]
            self._send_bytes(json.dumps({"time": time, "lines": payload}).encode(), "application/json")

        def _send_empty_court(self, files: EditorFiles, time_text: str) -> None:
            if self._is_for_another_video():
                self.send_error(409, "Another video is open")
                return
            time = _float_or_none(time_text)
            picture = _empty_court(files, time) if time is not None else None
            if picture is None:
                self.send_error(404, "No picture without people there")
                return
            self._send_bytes(picture, "image/jpeg")

        def _edit_library_video(self, video_id: str) -> None:
            """/edit?video=<id> opens that video, so a reload or a saved link comes back to it. A bare /edit
            moves to the open video's link; an unknown id, or a switch refused mid-render, goes home."""
            if not video_id:
                current = session.current_video_id()
                self._redirect(f"/edit?video={quote(current)}" if current else "/")
                return
            if not session.open_by_id(video_id):
                self._redirect("/?cannot_open=1")
                return
            self._send_video_page("editor.html", video_id)

        def _send_step_page(self, route: SplitResult) -> None:
            """Like /edit, these pages say which video they are of, so a reload comes back to it whatever was opened since."""
            asked = parse_qs(route.query).get("video", [""])[0]
            current = session.current_video_id()
            if asked and session.has_library and not session.open_by_id(asked):
                self._redirect("/?cannot_open=1")
            elif current and not asked:
                self._redirect(f"{route.path}?{'&'.join(filter(None, [route.query, f'video={quote(current)}']))}")
            else:
                self._send_video_page(f"{route.path.removeprefix('/')}.html")

        def _send_video_page(self, name: str, video_id: str | None = None) -> None:
            """A page of one video, told which, so its saves can say which video they are for (see guide.js)."""
            shown = video_id or session.current_video_id()
            self._send_page(name, f'data-video="{escape(shown)}" ' if shown else "")

        def _send_page(self, name: str, about_video: str = "") -> None:
            version = app_version()  # first: an update landing in between must make this page out of date
            page = (STATIC_DIR / name).read_text().replace("<html ", f'<html data-version="{version}" {about_video}', 1)
            if self._use_path() is not None:
                page = page.replace("<title>", '<script src="/button_use.js"></script><title>', 1)
            self._send_bytes(page.encode(), "text/html; charset=utf-8")

        def _is_for_another_video(self) -> bool:
            """Whether the page sending this is of a video that is no longer the open one: another tab opened another."""
            video_id = self.headers.get(VIDEO_HEADER)
            return video_id is not None and unquote(video_id) != session.current_video_id()

        def _redirect(self, location: str) -> None:
            self.send_response(303)
            self.send_header("Location", location)
            self.send_header("Content-Length", "0")
            self.end_headers()

        def _send_bytes(self, data: bytes, content_type: str, version: str | None = None) -> None:
            self.send_response(200)
            if version is not None:
                self.send_header(VERSION_HEADER, version)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(data)))
            if "&video=" in self.path:  # says whose picture it is, so one fetched ahead can be kept and shown at once
                self.send_header("Cache-Control", f"private, max-age={PICTURE_KEPT_SECONDS}")
            elif not content_type.startswith("image/"):
                self.send_header("Cache-Control", "no-store")  # or the Back button shows labels as they were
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
    reviewed = payload.get("reviewed", [])
    assumed = payload.get("assumed", [])
    if not all(isinstance(clips, list) for clips in (spans, rejected, reviewed, assumed)):
        return False
    trimmed = payload.get("trimmed", [])
    if not isinstance(trimmed, list) or not all(_valid_trimmed(clip) for clip in trimmed):
        return False
    return all(_valid_span(span) for span in spans + rejected + reviewed + assumed)


def _valid_trimmed(clip: object) -> bool:
    """A clip the trim dropped ("now" is null) or cut ("now" is what is left of it)."""
    return _valid_span(clip) and (clip.get("now") is None or _valid_span(clip["now"]))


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


# Per review folder and preparation: the stretch vectors read from (and written back to) its stretch_vectors.npz.
_SPLIT_VECTORS: dict[tuple[Path, str], dict[StretchKey, np.ndarray]] = {}
_SPLIT_LOCK = threading.Lock()
BOX_EDGES = 4
_SHIRT_LOCK = threading.Lock()
_LABELS_LOCK = threading.Lock()  # labels are checked for changes made elsewhere, then written
_ROSTER_LOCK = threading.Lock()  # a card's answer reads the roster and writes it back
_REID_MODEL: list[ReidModel] = []
PICTURE_KEPT_SECONDS = 3600
OUTLINER = Outliner()
# One worker that compares a shown strip's samples ahead of a ×, never holding up a request.
AHEAD = ThreadPoolExecutor(max_workers=1)


_REID_LOCK = threading.Lock()


def reid_model() -> ReidModel:
    """The re-identification network, loaded on first use and kept for the life of the editor."""
    with _REID_LOCK:  # the request threads and the worker comparing ahead may both ask first
        if not _REID_MODEL:
            _REID_MODEL.append(ReidModel())
        return _REID_MODEL[0]


def _split_vectors(review_dir: Path, video: Path, tracks: list[dict], roster: Roster) -> dict[int, np.ndarray]:
    """Fresh appearance vectors for every stretch a split or × changed, so neither part inherits the other
    person. Each is worked out once and kept in the review folder (see stretch_vectors.py), prepared the same
    way as the tracks' own embeddings so the two compare fairly."""
    touched = split_touched(roster)
    stretches = [track for track in stretches_of(tracks, roster) if int(track["id"]) in touched]
    preparation = embeddings_preparation(review_dir / EMBEDDINGS_FILE_NAME)
    path = review_dir / STRETCH_VECTORS_FILE_NAME
    fingerprint = f"{tracks_fingerprint(review_dir / TRACKS_FILE_NAME)}:{preparation}"
    outline_for = OUTLINER.outline if preparation == OUTLINED else None
    with _SPLIT_LOCK:
        known = _SPLIT_VECTORS.setdefault((review_dir, fingerprint), read_stretch_vectors(path, fingerprint))
        missing = [track for track in stretches if _stretch_key(track) not in known]
        if missing:
            fresh = embed_tracks(video, missing, reid_model(), outline_for)
            for track in missing:
                if int(track["id"]) in fresh:
                    known[_stretch_key(track)] = fresh[int(track["id"])]
            write_stretch_vectors(path, fingerprint, known)
        return {int(track["id"]): known[_stretch_key(track)] for track in stretches if _stretch_key(track) in known}


def _same_shirt(files: EditorFiles, track_id: int) -> list[ShirtMatch]:
    review = files.spans_json.parent
    tracks_path = review / TRACKS_FILE_NAME
    if not tracks_path.exists():
        return []
    tracks = json.loads(tracks_path.read_text())["tracks"]
    stretches = stretches_of(tracks, read_roster(review / ROSTER_FILE_NAME))
    with _SHIRT_LOCK:  # a second click while the first is measuring waits for it
        colours = shirt_colours(files.proxy, tracks, review / SHIRT_COLOURS_FILE_NAME, tracks_fingerprint(tracks_path))
    return same_shirt(track_id, stretches, tracks, colours)


@dataclass(frozen=True)
class _PeopleFound:
    clips: list[Clip]  # everyone on court
    names: dict[int, str]
    aside: set[int]


_CLIPS_LOCK = threading.Lock()
_LAST_CLIPS: dict[str, tuple[tuple[object, ...], list[Clip]]] = {}  # the last video's, as reading its looks is slow


def _clips_of(stretches: list[dict], tracks_path: Path, detections: Path) -> list[Clip]:
    """As clips_from, kept until the video is tracked again or a stretch is cut: naming someone changes neither."""
    versions = tuple(path.stat().st_mtime_ns for path in (tracks_path, detections))
    moments = tuple((int(stretch["id"]), tuple(sample["t"] for sample in stretch["samples"])) for stretch in stretches)
    made_from = (detections, versions, moments)
    with _CLIPS_LOCK:
        if "last" not in _LAST_CLIPS or _LAST_CLIPS["last"][0] != made_from:
            _LAST_CLIPS["last"] = (made_from, clips_from(stretches, detections))
        return _LAST_CLIPS["last"][1]


def _people_found(files: EditorFiles) -> _PeopleFound | None:
    """None until the video is tracked with looks saved."""
    review = files.spans_json.parent
    tracks_path, detections = review / TRACKS_FILE_NAME, review / DETECTIONS_FILE_NAME
    if not tracks_path.exists() or not detections.exists():
        return None
    tracks = json.loads(tracks_path.read_text())["tracks"]
    roster = read_roster(review / ROSTER_FILE_NAME)
    stretches = stretches_of(tracks, roster)
    clips = _clips_of(stretches, tracks_path, detections)
    if stretches and not clips:
        return None
    aside = {*roster.skipped, *roster.mixed, *roster.not_person, *roster.not_player, *roster.other_team}
    names = {player.id: player.name for player in roster.players}
    name_of = {int(stretch["id"]): names[owner] for stretch in stretches if (owner := player_for(stretch, roster)) is not None}
    maps = read_court_maps(review / COURT_FILE_NAME)
    on_court = on_court_tracks(stretches, maps) if maps else {clip.track for clip in clips}
    return _PeopleFound([clip for clip in clips if clip.track in on_court], name_of, aside)


def _people_state(files: EditorFiles, rosters: list[Path], run: list[Path] | None = None) -> dict[str, object]:
    """Cards for everyone on court not named or set aside yet; not ready until tracked with looks saved."""
    review = files.spans_json.parent
    sheet = read_sheet(review)
    earlier = named_game(run or [])
    from_run = earlier.names if earlier and not earlier.is_both_teams else []  # their looks tell teammates from strangers
    ticked = list(dict.fromkeys([*(sheet.everyone if sheet else []), *from_run]))
    sides = {"team": sheet.team if sheet else None, "opponents": sheet.opponents if sheet else [],
             "positions": sheet.positions if sheet else {}, "knows_both": sheet.knows_both if sheet else bool(earlier and earlier.is_both_teams),
             "run_team": earlier.sheet.team if earlier and earlier.sheet else []}
    found = _people_found(files)
    if found is None:
        return {"ready": False, "cards": [], "named": 0, "filled": 0, "newcomers": []} | sides
    clips = [clip for clip in found.clips if clip.track not in found.aside]
    guesses = sure_names(_run_guesses(found, review, earlier))
    cards = [] if guesses else cards_left(clips, found.names)
    back: list[Card] = []
    if not sides["knows_both"] and not sides["opponents"]:
        maps = read_court_maps(review / COURT_FILE_NAME) or []
        front, back = split_by_team(cards, [clip for clip in clips if clip.track in found.names], maps)
        cards = front + back
    known = known_looks([path.parent for path in rosters if path.parent != review]) if ticked else {}
    if from_run and earlier:
        known |= known_looks([earlier.review])  # the same day and clothes say more than every other game together
    looks = {name: known[name] for name in ticked if name in known}
    return {"ready": True, "cards": [card_json(card) | {"from_other_games": True} for card in cards_by_guess(clips, guesses)]
                                    + [card_json(card) | _team_guess(card, review, looks) for card in cards],
            "named": len(set(found.names.values())),
            "filled": len(still_filled(read_roster(review / ROSTER_FILE_NAME))),
            "newcomers": [name for name in ticked if name not in known],
            "at_back": [clip.track for card in back for clip in card.clips]} | sides


def _lineup(files: EditorFiles, run: list[Path] | None = None) -> list[dict[str, object]]:
    """Stills with both teams in them, and who is named already or looks like someone from the run's other games. Empty until players are found and the court is fitted."""
    review = files.spans_json.parent
    maps = read_court_maps(review / COURT_FILE_NAME)
    found = _people_found(files) if maps else None
    if maps is None or found is None:
        return []
    roster = read_roster(review / ROSTER_FILE_NAME)
    tracks = json.loads((review / TRACKS_FILE_NAME).read_text())["tracks"]
    not_playing = {*roster.not_person, *roster.not_player}
    players = [stretch for stretch in stretches_of(tracks, roster) if int(stretch["id"]) not in not_playing]
    spans = _spans_from(json.loads(files.spans_json.read_text()), "spans")
    guesses = {track: guess.who for track, guess in _run_guesses(found, review, named_game(run or [])).items()}
    return [{"t": still.t, "people": [asdict(person) | {"name": found.names.get(person.track), "guess": guesses.get(person.track)}
                                      for person in still.people]}
            for still in lineup_stills(players, spans, maps)]


def _team_guess(card: Card, review: Path, team: dict[str, np.ndarray]) -> dict[str, object]:
    """Who a card nobody in this video explains yet looks like from other games, or that they look like nobody there."""
    seen = looks_in(review) if team and card.name is None else None
    guess = guess_on_team([clip.track for clip in card.clips], seen, team) if seen else None
    if guess is None:
        return {}
    return {"name": guess.name, "from_other_games": True} if guess.name else {"is_stranger": True}


_RUN_GUESS_LOCK = threading.Lock()
_GUESSER_LOCK = threading.Lock()  # a page asks for touches and results at once: the second waits for the first's guesser


def _run_guesses(found: _PeopleFound, review: Path, earlier: NamedGame | None) -> dict[int, Guess]:
    """Who the clips without a name show, going by a game of the same run where both teams are named."""
    game = seen_from_sides(review) if earlier and earlier.is_both_teams else None
    named = seen_from_sides(earlier.review) if earlier and game else None
    if game is None or named is None:
        return {}
    clips = tuple(clip for clip in found.clips if clip.track not in found.aside)
    with _RUN_GUESS_LOCK:  # the naming page asks for its cards and its picture at once: the second waits for the first's guesses
        return guess_from_game(clips, frozenset(found.names.items()), game, named)


def _roster_page(files: EditorFiles) -> dict[str, object]:
    """The names, with the ids a new player must not get: those of people joined away that a label still has."""
    review = files.spans_json.parent
    roster = read_roster(review / ROSTER_FILE_NAME)
    return asdict(roster) | {"ids_in_labels": sorted(_players_touching(review) | ids_in_marks(roster)),
                             "opponents": sorted(opponents_in(review, roster))}


def _players_touching(review: Path) -> frozenset[str]:
    return frozenset(touch.player for touch in read_touches(review / TOUCHES_FILE_NAME).touches if touch.player)


def _fill_in_names(files: EditorFiles) -> int:
    """Name the clips that surely show someone already named, and save them. Returns how many."""
    review = files.spans_json.parent
    found = _people_found(files)
    if found is None:
        return 0
    before = len(read_roster(review / ROSTER_FILE_NAME).filled)
    _change_roster(files, lambda roster: fill_in(roster, names_to_fill(found.clips, found.names, found.aside)))
    _place_the_rest(files)
    return len(read_roster(review / ROSTER_FILE_NAME).filled) - before


def _place_the_rest(files: EditorFiles) -> TeamSheet | None:
    """With both teams known, put everyone named on neither on the team they stand with. None when nothing can be told."""
    review = files.spans_json.parent
    sheet = read_sheet(review)
    if sheet is None or not sheet.knows_both:
        return None
    placed = _with_the_rest(files, sheet)
    if placed != sheet:
        write_sheet(review, placed)
    return placed


def _with_the_rest(files: EditorFiles, sheet: TeamSheet) -> TeamSheet:
    review = files.spans_json.parent
    maps = read_court_maps(review / COURT_FILE_NAME)
    if not (sheet.team and sheet.opponents and maps) or not (review / TRACKS_FILE_NAME).exists():
        return sheet
    roster = read_roster(review / ROSTER_FILE_NAME)
    names = {player.id: player.name for player in roster.players}
    sides = {name.lower(): name in sheet.team for name in sheet.everyone}
    team, opponents = (frozenset(player for player, name in names.items() if sides.get(name.lower()) is is_ours) for is_ours in (True, False))
    if len(team) + len(opponents) == len(names):
        return sheet
    tracks = json.loads((review / TRACKS_FILE_NAME).read_text())["tracks"]
    stands_with = teams_they_stand_with(_saved_spans(files), sightings_of(tracks, roster), team, opponents, maps)
    return replace(sheet, team=[*sheet.team, *(names[player] for player, is_ours in stands_with.items() if is_ours)],
                   opponents=[*sheet.opponents, *(names[player] for player, is_ours in stands_with.items() if not is_ours)])


def _teams_page(files: EditorFiles) -> dict[str, object]:
    """Everyone named, and their teams: as saved, or while no opponent was named, by the side they stand on."""
    review = files.spans_json.parent
    stills, saved = _lineup(files), read_sheet(review)
    sheet = saved or TeamSheet([])
    if not sheet.opponents:
        standing = [(str(person["name"]), str(person["side"])) for person in _best_named(stills) if person["name"]]
        ours = side_of_ours(standing, frozenset(sheet.team))
        guessed = replace(sheet, team=list(dict.fromkeys(name for name, side in standing if side == ours)),
                          opponents=list(dict.fromkeys(name for name, side in standing if side != ours)))
        sheet = _with_the_rest(files, guessed)
    names = sorted(player.name for player in read_roster(review / ROSTER_FILE_NAME).players)
    return asdict(sheet) | {"players": names, "stills": stills, "is_saved": saved is not None}


def _best_named(stills: list[dict[str, object]]) -> list[dict[str, object]]:
    """The people in the still where most of them have a name."""
    return max((still["people"] for still in stills), key=lambda people: sum(bool(person["name"]) for person in people), default=[])


def _change_roster(files: EditorFiles, change: Callable[[Roster], Roster]) -> None:
    review = files.spans_json.parent
    roster = change(read_roster(review / ROSTER_FILE_NAME))
    write_roster(roster, review / ROSTER_FILE_NAME)
    write_named_boxes(review / TRACKS_FILE_NAME, roster, review / BOXES_FILE_NAME)


def _stretch_key(track: dict) -> tuple[int, float, float, int]:
    # The sample count changes when a part in the middle is removed, though the first and last times do not.
    samples = track["samples"]
    return int(track["id"]), float(samples[0]["t"]), float(samples[-1]["t"]), len(samples)


def _build_suggester(review_dir: Path, video: Path) -> tuple[Suggester, set[int] | None, list[int]] | None:
    """The video's Suggester, the stretches on court (None when no court is fitted) and those off it; None until
    the tracks have appearance vectors."""
    tracks_path = review_dir / TRACKS_FILE_NAME
    vectors = read_track_embeddings(review_dir / EMBEDDINGS_FILE_NAME, tracks_path)
    if vectors is None:
        return None
    tracks = json.loads(tracks_path.read_text())["tracks"]
    roster = read_roster(review_dir / ROSTER_FILE_NAME)
    vectors = {track_id: vector for track_id, vector in vectors.items() if track_id not in split_touched(roster)}
    vectors.update(_split_vectors(review_dir, video, tracks, roster))
    maps = read_court_maps(review_dir / COURT_FILE_NAME)
    stretches = stretches_of(tracks, roster)
    players_only = on_court_tracks(stretches, maps) if maps else None
    off_court = sorted({int(track["id"]) for track in stretches} - players_only) if players_only is not None else []
    return Suggester(tracks, roster, vectors), players_only, off_court


def suggestions_between(review_dir: Path, video: Path, start: float, end: float) -> dict[str, object]:
    """Name choices for every unnamed track in a time range, plus one name each decided together.
    `ready` is false until the video's tracks have appearance vectors (made by --track)."""
    built = _build_suggester(review_dir, video)
    if built is None:
        return {"ready": False, "choices": {}, "assign": {}}
    suggester, players_only, off_court = built
    # Guesses for everyone unnamed, off the court too: whoever is picked (even before the off-court list reaches
    # the page) always has guesses.
    unnamed = suggester.unnamed_between(start, end)
    choices = {str(track_id): [vars(choice) for choice in suggester.choices(track_id)] for track_id in unnamed}
    ranked = {str(track_id): [vars(choice) for choice in suggester.ranked(track_id)] for track_id in unnamed}
    assign = {str(track_id): owner for track_id, owner in suggester.assign(start, end, players_only).items()}
    return {"ready": True, "choices": choices, "ranked": ranked, "assign": assign, "off_court": off_court}


def court_lines_at(video: Path, time: float) -> list[FloorLine]:
    """Painted floor lines in the frame at `time`, looking below the top part of the frame (walls, lights)."""
    frame = frame_at(video, time)
    if frame is None:
        return []
    return find_floor_lines(frame, frame.shape[0] * FLOOR_TOP)


def _court_frame(files: EditorFiles) -> dict[str, object]:
    cache = files.spans_json.parent / FRAME_FILE_NAME
    return court_frame(files.proxy, read_trim(files.trim_json), _rallies_so_far(files), cache)


def _rallies_so_far(files: EditorFiles) -> list[tuple[float, float]]:
    """When each clip starts and ends; none before the video is cut."""
    saved = json.loads(files.spans_json.read_text()) if files.spans_json.exists() else {"spans": []}
    return [(float(span["start"]), float(span["end"])) for span in saved.get("spans", [])]


def _empty_court(files: EditorFiles, time: float) -> bytes | None:
    """The court without people. The camera moved where we saw it move, and where a person said so by fitting it again."""
    fits = [(court.valid_from, court.valid_from) for court in read_court_maps(_court_path(files)) or [] if court.valid_from > 0]
    moves = sorted([*camera_moves(files.proxy, files.spans_json.parent), *fits])
    return empty_court(files.proxy, time, read_trim(files.trim_json), _rallies_so_far(files), moves)


def _float_or_none(text: str) -> float | None:
    try:
        value = float(text)
    except ValueError:
        return None
    return value if np.isfinite(value) else None


def _clean_ball(files: EditorFiles) -> list[BallSample]:
    """Every sighting of the ball, less the misread ones."""
    return read_ball_path(files.ball_track) if files.ball_track is not None and files.ball_track.exists() else []


def _touch_inputs(files: EditorFiles) -> tuple[list[BallSample], list[dict], Roster]:
    review = files.spans_json.parent
    ball = _clean_ball(files)
    tracks_path = review / TRACKS_FILE_NAME
    tracks = json.loads(tracks_path.read_text())["tracks"] if tracks_path.exists() else []
    return ball, tracks, read_roster(review / ROSTER_FILE_NAME)


def _saved_spans(files: EditorFiles) -> list[tuple[float, float]]:
    saved = json.loads(files.spans_json.read_text()) if files.spans_json.exists() else {}
    return [(float(span["start"]), float(span["end"])) for span in saved.get("spans", [])]


def _change_ending(review: Path, start: float, how: object) -> bool:
    with _LABELS_LOCK:
        return set_ending(review / OUTCOMES_FILE_NAME, start, how)


def _match_page(files: EditorFiles) -> dict[str, object]:
    review = files.spans_json.parent
    roster = read_roster(review / ROSTER_FILE_NAME)
    finder = _block_finder(files)
    return match_view(_saved_spans(files), read_touches(review / TOUCHES_FILE_NAME), read_outcomes(review / OUTCOMES_FILE_NAME),
                      roster, opponents_in(review, roster), finder.blockers if finder is not None else None)


def _block_finder(files: EditorFiles) -> BlockFinder | None:
    """Made once and kept until a file it reads changes. None until people's joints and clothes have been looked at."""
    review = files.spans_json.parent
    paths = [review / TRACKS_FILE_NAME, review / ROSTER_FILE_NAME, _court_path(files), review / CAMERA_FILE_NAME,
             review / POSES_FILE_NAME, review / COLOURS_FILE_NAME, review / TEAM_FILE_NAME]
    return _block_finder_as_of(files, version_of(*(path for path in paths if path is not None)))


@lru_cache(maxsize=2)
def _block_finder_as_of(files: EditorFiles, changed: str) -> BlockFinder | None:  # noqa: ARG001 - only tells versions apart
    review = files.spans_json.parent
    poses = read_body_poses(review / POSES_FILE_NAME)
    colours = read_colours(review / COLOURS_FILE_NAME, poses) if poses is not None else None
    maps = read_court_maps(_court_path(files))
    if poses is None or colours is None or not maps or not len(poses.times):
        return None
    _, tracks, roster = _touch_inputs(files)
    ours = sightings_of(tracks, only_our_team(roster, opponents_in(review, roster)))
    return BlockFinder(poses, tracks, ours, Wardrobe(poses, colours, ours), maps, read_camera(review / CAMERA_FILE_NAME))


def _stats_page(files: EditorFiles) -> dict[str, object]:
    """How long each player was seen, and where on the court. Slow beside /api/match: it reads where everyone was."""
    spans = _saved_spans(files)
    _, tracks, roster = _touch_inputs(files)
    labels = read_touches(files.spans_json.parent / TOUCHES_FILE_NAME)
    return {"players": player_stats(tracks, roster, spans, labels.touches),
            "court": court_heat(tracks, roster, spans, read_court_maps(_court_path(files)), opponents_in(files.spans_json.parent, roster))}


def _guesser(files: EditorFiles) -> TouchGuesser:
    """Made once and kept until a file it reads changes: labelling a rally changes none of them."""
    review = files.spans_json.parent
    paths = [files.spans_json, review / TRACKS_FILE_NAME, review / ROSTER_FILE_NAME, _court_path(files), files.ball_track,
             review / SPOTS_FILE_NAME, review / CAMERA_FILE_NAME, review / POSES_FILE_NAME, review / TEAM_FILE_NAME,
             team_guess.path_near(review)]
    with _GUESSER_LOCK:
        return _guesser_as_of(files, tuple(path.stat().st_mtime_ns if path is not None and path.exists() else None for path in paths))


@lru_cache(maxsize=2)
def _guesser_as_of(files: EditorFiles, changed: tuple[int | None, ...]) -> TouchGuesser:  # noqa: ARG001 - only tells versions apart
    ball, tracks, roster = _touch_inputs(files)
    return TouchGuesser(_saved_spans(files), ball, tracks, roster, read_court_maps(_court_path(files)),
                        read_camera(files.spans_json.parent / CAMERA_FILE_NAME),
                        read_body_poses(files.spans_json.parent / POSES_FILE_NAME), opponents_in(files.spans_json.parent, roster),
                        team_guess.read_team_model(team_guess.path_near(files.spans_json.parent)))


def _checks_beside(review: Path) -> list[dict[str, object]]:
    """Touches to check, or none when their file is malformed: labelling must still work then."""
    try:
        return read_touch_checks(review / CHECKS_FILE_NAME)
    except ValueError:
        logging.getLogger(__name__).exception("Labelling without the touches to check")
        return []


def _hints_dismissed(review: Path) -> list[float]:
    """The hints said no to, or none when their file is malformed: labelling must still work then."""
    try:
        return read_dismissed(review)
    except ValueError:
        logging.getLogger(__name__).exception("Labelling as if no missed-touch hint was dismissed")
        return []


def _touches_page(files: EditorFiles) -> dict[str, object]:
    review = files.spans_json.parent
    guesser, sheet = _guesser(files), read_sheet(review)
    spans = guesser.spans  # not read again: clips saved meanwhile would get each other's touches
    state = touches_state(spans, guesser, read_roster(review / ROSTER_FILE_NAME), read_touches(review / TOUCHES_FILE_NAME),
                          read_outcomes(review / OUTCOMES_FILE_NAME), _hints_dismissed(review))
    turns = {"team_turns": guesser.team_model.turns()} if guesser.team_model is not None else {}
    return state | turns | {"checks": _checks_beside(review), "knows_both": sheet is not None and sheet.knows_both,
                    "our_sides": our_sides_seen(spans, guesser.sightings, guesser.opponents, read_court_maps(_court_path(files)))}


def _outcomes_page(files: EditorFiles) -> dict[str, object]:
    """Every clip's result and guessed winner, with how it likely ended for either winner, and who won if it ended each way."""
    state = outcomes_state(files.spans_json, files.ball_track, _court_path(files))
    review = files.spans_json.parent
    labels = by_side(read_touches(review / TOUCHES_FILE_NAME), opponents_in(review, read_roster(review / ROSTER_FILE_NAME)))
    touches = sorted(labels.touches, key=lambda touch: touch.t)
    rallies = state["rallies"]
    touched = [[touch for touch in touches if rally["start"] <= touch.t <= rally["end"]] for rally in rallies]
    last_gaps = [each[-1].t - each[-2].t if len(each) > 1 else None for each in touched]
    winners = {index: rally["winner"] for index, rally in enumerate(rallies) if rally["winner"] in SIDES}
    touchers = [[touch.player for touch in each] for each in touched]
    guesser = _guesser(files)
    seen = our_sides_seen([(rally["start"], rally["end"]) for rally in rallies], guesser.sightings, guesser.opponents,
                          read_court_maps(_court_path(files)))
    guesses = zip(rallies, guess_endings(touchers, winners, last_gaps, seen), guess_winners_by_how(touchers, winners, seen), strict=True)
    return state | {"rallies": [rally | {"how_guess": how, "winner_by_how": winner_by_how} for rally, how, winner_by_how in guesses]}


def _touchers_at(files: EditorFiles, time: float) -> dict[str, object]:
    return _guesser(files).at(time)


def _ball_place(files: EditorFiles, time: float) -> dict[str, object]:
    """Where the ball was in the frame at this moment, for marking a touch on the video, and whether that was seen."""
    ball = _clean_ball(files)
    contact = contact_at(ball, time)
    if contact is not None:
        return {"ball": [contact.x, contact.y], "is_estimate": contact.is_estimate}
    nearby = ball_at(ball, time)
    return {"ball": list(nearby) if nearby else None, "is_estimate": True}


def _ball_path(files: EditorFiles, start: float, end: float) -> tuple[list[list[float]], list[list[list[float]]]]:
    """The ball's path between two times, as [time, x, y], smoothed between the bends touches are guessed at, and its way
    through the stretches it was hidden for. Those are only for drawing: no touch is guessed from them."""
    seen = [sample for sample in _clean_ball(files) if start <= sample.time <= end]
    path = smoothed(seen, bend_times(seen, SAME_TOUCH_SECONDS))
    return _as_places(path), [_as_places(stretch) for stretch in hidden_stretches(path)]


def _as_places(path: list[BallSample]) -> list[list[float]]:
    return [[round(sample.time, 3), round(sample.x, 1), round(sample.y, 1)] for sample in path]


def _court_page(files: EditorFiles, match_start: float, fresh_guess: bool, session: EditorSession) -> dict[str, object]:
    """The saved court; else one from another video filmed from the same spot, naming it; else a first guess."""
    if not fresh_guess and not _court_path(files).exists():
        known = known_court(files.proxy, files.spans_json, session.other_videos())
        if known:
            court, name = known
            return court_payload([court], saved=False) | {"from_video": name}
    return court_state(files.proxy, _court_path(files), match_start, fresh_guess)


def _court_path(files: EditorFiles) -> Path:
    return files.spans_json.parent / COURT_FILE_NAME


def _write_clips(files: EditorFiles, payload: dict[str, object]) -> None:
    duration = float(payload["duration"])
    write_trim_json(duration, float(payload["trim_start"]), float(payload["trim_end"]), files.trim_json)
    write_spans_json(_spans_from(payload, "spans"), duration, files.spans_json,
                     rejected=_spans_from(payload, "rejected"), reviewed=_spans_from(payload, "reviewed"),
                     assumed=_spans_from(payload, "assumed"))
    if "trimmed" in payload:
        write_whole(files.spans_json.parent / TRIMMED_FILE_NAME, json.dumps(payload["trimmed"]) + "\n")


def _read_trimmed(review: Path) -> list[dict[str, object]]:
    path = review / TRIMMED_FILE_NAME
    return json.loads(path.read_text()) if path.exists() else []


def _write_shown_outcomes(files: EditorFiles, outcomes: list[RallyOutcome]) -> None:
    path = files.spans_json.parent / OUTCOMES_FILE_NAME
    write_outcomes([*outcomes, *unmatched_outcomes(read_outcomes(path), _saved_spans(files))], path)


def _write_shown_touches(files: EditorFiles, touches: TouchLabels) -> None:
    path = files.spans_json.parent / TOUCHES_FILE_NAME
    clips = _saved_spans(files)
    write_touches(with_unshown_touches(touches, read_touches(path), clips, clips), path)


def _write_moved_clips(files: EditorFiles, payload: dict[str, object]) -> None:
    """Saves the clips, and takes the labels of any moved, split or joined along with them."""
    review = files.spans_json.parent
    touches_path, outcomes_path = review / TOUCHES_FILE_NAME, review / OUTCOMES_FILE_NAME
    before = _saved_spans(files)
    with all_or_none(files.spans_json, files.trim_json, review / TRIMMED_FILE_NAME, touches_path, outcomes_path):
        _write_clips(files, payload)
        outcomes, touches = read_outcomes(outcomes_path), read_touches(touches_path)
        followed, marks = follow_clips(outcomes, touches, before, _saved_spans(files))
        if followed != outcomes:
            write_outcomes(followed, outcomes_path)
        if marks != touches:
            write_touches(marks, touches_path)


@dataclass(frozen=True)
class _RalliesEdit:
    clips: dict[str, object]
    touches: TouchLabels
    outcomes: list[RallyOutcome]
    read: dict[str, object]  # the version of each that was changed


def _rallies_edit_from(payload: object) -> _RalliesEdit | None:
    """The clips and labels in a PUT /api/rallies payload, or None if anything is malformed."""
    if not isinstance(payload, dict) or not isinstance(payload.get("read"), dict) or not _valid_payload(payload.get("clips")):
        return None
    touches, outcomes = touches_from(payload.get("touches")), outcomes_from(payload.get("outcomes"))
    if touches is None or outcomes is None:
        return None
    return _RalliesEdit(payload["clips"], touches, outcomes, payload["read"])


def _write_rallies(files: EditorFiles, edit: _RalliesEdit) -> dict[str, str] | None:
    """Saves them together and gives their new versions, or None, with nothing saved, when any has changed since it was read."""
    review = files.spans_json.parent
    touches_path, outcomes_path = review / TOUCHES_FILE_NAME, review / OUTCOMES_FILE_NAME
    paths = {"clips": [files.spans_json, files.trim_json], "touches": [touches_path], "outcomes": [outcomes_path]}
    with _LABELS_LOCK:
        if any(edit.read.get(kind) != version_of(*each) for kind, each in paths.items()):
            return None
        before = _saved_spans(files)
        hidden = unmatched_outcomes(read_outcomes(outcomes_path), before)
        stored = read_touches(touches_path)
        with all_or_none(*(path for each in paths.values() for path in each)):
            _write_clips(files, edit.clips)
            write_touches(with_unshown_touches(edit.touches, stored, before, _saved_spans(files)), touches_path)
            write_outcomes([*edit.outcomes, *unmatched_outcomes(hidden, _saved_spans(files))], outcomes_path)
        return {kind: version_of(*each) for kind, each in paths.items()}


def _read_state(files: EditorFiles) -> str:
    """Editor state: the source duration, the saved trim (or the full length), and any cutter spans."""
    trim = read_trim(files.trim_json) or (0.0, files.duration)
    saved = json.loads(files.spans_json.read_text()) if files.spans_json.exists() else {}
    spans = saved.get("spans", [])
    return json.dumps({
        "duration": files.duration,
        "trim_start": trim[0],
        "trim_end": trim[1],
        "spans": spans,
        "rejected": saved.get("rejected", []),
        "trimmed": _read_trimmed(files.spans_json.parent),
        "reviewed": saved.get("reviewed", []),
        "assumed": saved.get("assumed", []),
        "check": clips_to_check(files.spans_json.parent, files.ball_track, saved),
        "unsure": unsure_clips(files.ball_track, spans, settled_clips(saved)),
        "play": play_windows(files.ball_track, spans),
    })


def play_windows(ball_track: Path | None, spans: list[dict[str, float]]) -> list[dict[str, float]]:
    """The part of each saved clip with play in it: from its start to the last fast ball plus a moment for the
    ball to land. After that people huddle and high-five, so only people seen in play are offered for naming.
    A clip with no fast ball keeps its whole length (a missed serve is still play)."""
    if ball_track is None or not ball_track.exists():
        return [{"start": float(span["start"]), "end": float(span["end"])} for span in spans]
    as_spans = [Span(float(span["start"]), float(span["end"])) for span in spans]
    ends = last_fast_ball_times(read_ball_track(ball_track), as_spans)
    return [{"start": span.start, "end": span.end if end is None else min(span.end, round(end + BALL_LANDS_SECONDS, 2))}
            for span, end in zip(as_spans, ends, strict=True)]


def serve(session: EditorSession, port: int) -> None:
    try:
        server = ThreadingHTTPServer(("127.0.0.1", port), make_handler(session, port))
    except OSError as error:
        if error.errno != errno.EADDRINUSE:
            raise
        raise SystemExit(f"Port {port} is in use. The editor may already be open at http://127.0.0.1:{port}. "
                         f"Otherwise pick another port, such as {port + 1}.") from error
    print(f"Editor at http://127.0.0.1:{port}  (Ctrl-C to stop)", flush=True)
    server.serve_forever()
