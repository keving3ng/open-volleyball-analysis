# Data on disk (`work/`, git-ignored): what each file holds

Each processed video has a work dir (the `--work-dir` it was processed with) with a `review/` folder inside.
The library finds every `review/` folder under `work/`:

| File | What it holds |
|---|---|
| `scrub_proxy.mp4` | 1080p H.264 copy, with sound, that the pages play and every analysis step reads |
| `source.txt` | path of the original file |
| `trim.json` | the range of the recording that is a match |
| `ball_track.csv` | `time,x,y,detected` per frame, 1080p pixel coordinates, `-1` when not seen |
| `spans.json` | the clips: `{"duration", "spans": [{"start","end"}], "rejected": [...], "reviewed": [...]}`, and `"assumed": [...]` for clips taken as right together, which nobody looked at one by one; and `"weak": [...]` for clips the cutter left out, which stay listed here whatever a person answers |
| `court.json` / `court_guess.json` | the court a person fitted (see `court.py`), and the first guess |
| `video_id.txt` | the video's lasting id, used in editor links (`/edit?video=<id>`); made on first listing |
| `court_frame.json` | the clearest moment for fitting the court (`court_frame.py`), found again when the trim changes |
| `tracks.json` | player tracks: `{"tracks": [{"id", "group", "samples": [{"t", "box": [x1,y1,x2,y2]}]}]}`; ids change on every tracker run |
| `person_detections.npz` | cached people detections with shirt colours, so linking and grouping can be re-run without the detector (`tracking.load_frames`) |
| `roster.json` | player names by track and shirt group (see `roster.py`); holds real names, never commit or copy out of `work/` |
| `player_boxes.json` | names box by box, rewritten on every roster save; the labels for scoring a tracker (`players_report.py`). Freeze a dated copy before scoring |
| `ground_truth_<labeller>_<date>.json` | a frozen copy of hand-corrected `spans.json`, never edited again |
| `missed_touches.json` | the times of the missed-touch hints a person took away in Label rallies (`missed_touches.py`); holds no touch |
| `title.txt` | library title, `N · name`; N is the labelling order |

Beside the videos, `player_exports/` in the library folder holds the one-player videos the Players page renders.

`work/button_use.json` counts how often each button is used, only with `OPEN_VOLLEYBALL_COUNT_BUTTONS` set (`button_use.py`).

`work/benchmark.json` lists the labelled videos the scoring command reads (format in `benchmark.py`).
New label files follow the same rule as ground truth: a dated file beside the clips, frozen once used for scoring.
