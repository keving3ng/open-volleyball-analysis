# open-volleyball-analysis

Open-source tool for analysing volleyball match video, for players, coaches and fans.

Planned pipeline:

1. **Intake**: a local video file or a URL (via yt-dlp).
2. **Dead-time cutting**: remove time between rallies.
3. **Player tracking**: detect and track players across the match. Fragments are grouped by appearance. A person is labelled once by hand and the label carries through the session. One person may have several outfits. There is no face or real-name recognition.

## Hardware

Run it on one machine. A GPU is recommended (CUDA, or Apple MPS). It falls back to CPU, which works but is slow on full-length matches.

## Status

Scaffold only. Intake works. Cutting and tracking are not implemented yet.

## Install and run

```bash
uv sync --extra dev
uv run open-volleyball path/to/match.mp4
```

Downloaded footage goes in `work/`, which is git-ignored.

## Licence

MIT. See [LICENSE](LICENSE). The tracking stage will use a permissively licensed detector (Apache-2.0, such as RT-DETR or YOLOX). It will not use Ultralytics YOLO, which is AGPL-3.0.
