# open-volleyball-analysis

Open-source tool for analysing volleyball match video, for players, coaches and fans.

Pipeline:

1. **Intake**: a local video file or a URL (via yt-dlp, with audio).
2. **Preprocess**: a 1080p H.264 copy that every later stage reads.
3. **Trim**: set the start and end of the match in the local editor. Later stages only process the trimmed range.
4. **Rally cutting**: find rallies by tracking the ball (TrackNet). A whole-frame motion cutter remains as a fallback.
5. **Player tracking** (experimental): detect and track players. Fragments are grouped by appearance. A person is labelled once by hand and the label carries through the session. There is no face or real-name recognition.

## Hardware

Run it on one machine. A GPU is recommended (CUDA, or Apple MPS). It falls back to CPU, which works but is slow on full-length matches.

## Status

Early proof of concept, tested on one indoor recording. On 15 hand-labelled rallies, the ball cutter kept no dead time and covered about 96% of rally time. It caught 12 of 15 serves; very short rallies can be missed.

## Install

```bash
uv sync --extra dev --extra tracking
```

### Ball model weights

The ball cutter needs TrackNet weights. The defaults are the beach-volleyball fine-tune published at
https://huggingface.co/deadfast/beach-volley-vision-models (`tracknet_best.pt`, about 130 MB). Download
and check them (SHA-256) with:

```bash
uv run open-volleyball-weights
```

They go in `work/models/tracknet_best.pt`; pass `--ball-weights PATH` to use another file. Weights are loaded with PyTorch's
`weights_only` mode, so a checkpoint cannot run code. Without weights, use `--cutter motion`.

## Run

```bash
# 1. Trim: opens the editor at http://127.0.0.1:8765. Set the match start and end, then Save.
uv run open-volleyball path/to/match.mp4 --edit-only

# 2. Process: rally cutting on the trimmed range. Add --track for player tracking.
uv run open-volleyball path/to/match.mp4
```

### Fixing clips by hand

Open the editor again (`--edit-only`). Select a clip by clicking it on the timeline, or with Prev and Next.
`+1 s start` and `+1 s end` widen it by a second and save straight away. `Adjust` opens a zoomed view
of the clip with 5 to 10 s either side, where its edges can be dragged or nudged by a second. Then
rebuild the video from the edited clips with **Render cut video** in the editor, or from the command line:

```bash
uv run open-volleyball path/to/match.mp4 --render-only
```

Running the full process again re-cuts the clips and replaces hand edits.

With several matches, process each into its own `--work-dir` under one folder, then open them all:

```bash
uv run open-volleyball --library work
```

The start page lists every processed video with its clip count and kept time; click one to edit it, and
use **All videos** to go back.

Outputs go in `work/review/`: `spans.csv` and `spans.json` (rallies), `kept_spans.mp4` (rallies only),
`ball_track.csv` (per-frame ball position). Footage and outputs in `work/` are git-ignored.

### Scoring against hand labels

Put rallies in `work/review/labels.csv` (`start_seconds,end_seconds,note`, original video clock) and use
`vball_footage.evaluate.score_spans` to compare. Scoring ignores 1.5 s around each labelled boundary,
because hand timestamps are rough.

To score the rally rule on several labelled videos at once, list them in a manifest (format in
`src/vball_footage/benchmark.py`) and run:

```bash
open-volleyball-score work/benchmark.json
```

It re-cuts each video from its saved `ball_track.csv` and prints, per video, the fixes a person would
make in the editor per clip (missed rallies, starts off by more than 1.5 s, ends that cut play short,
merged or split rallies, false clips), plus play and dead time kept in spot-checked windows. A clip
that has been fixed in the editor is ground truth: copy its `spans.json` and list it in the manifest.
`--min-density` and `--max-y` try other rule settings without re-tracking.

## Licence

MIT. See [LICENSE](LICENSE). Third-party code and model notices are in
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). Player detection uses torchvision (BSD). It does not use
Ultralytics YOLO, which is AGPL-3.0.
