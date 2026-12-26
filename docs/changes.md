# What else moves: open this before changing something shared

Open only the rows you are touching. Each file's format is described by its owner module's docstring and in
[work-data.md](work-data.md). Modules are in [src/vball_footage](../src/vball_footage/CONTEXT.md).

## Files that several modules share

| File | Format owned by | Also check |
|---|---|---|
| `spans.json` (the clips) | `review` | `editor`, `cli`, `library`, `guide`, `benchmark`, `find_body_poses`, `player_pages`, `touch_report`; labels follow clip times (`kept_labels`) |
| `trim.json` | `review` | `editor`, `cli`, `court_frame` is found again when the trim changes |
| `ball_track.csv` | `ball`, named in `review` | `ball_path`, `cli`, `benchmark`, `find_ball_spots`, `find_body_poses` |
| `court.json` | `court` | `editor`, `cli`, `camera_solver`, `known_gym`, `court_report`; the pages that draw the court |
| `tracks.json` (ids change on every run) | `tracking` | `carry_names`, `roster`, `reid`, `editor`, `cli`, `earlier_names`, `known_looks`, `players_report` |
| `track_embeddings.npz` | `reid` | `player_suggest`, `earlier_names`, `known_looks`, `editor` |
| `roster.json` | `roster` | `editor`, `cli`, `carry_names`, `earlier_names`, `two_teams`, `people.html` |
| `touches.json` (a person's labels) | `touches` | `editor`, `guide`, `touch_report`, everything under stats and match view |
| `rally_outcomes.json` (a person's labels) | `rally_outcomes` | `editor`, `guide`, `match_stats`, `match_view`, `kept_labels` |
| `missed_touches.json` (hints a person said no to; never a label) | `missed_touches` | `editor`, `touch_guesses`, `rallies.html` |
| `team.json` | `two_teams` | `editor`, `touch_guesses`, `match_stats` |

## Changes that reach further than they look

| If you change | Also |
|---|---|
| a route or a saved payload in `editor.py` | the page that calls it, and the payload check and its test |
| a shortcut or a button | `SHORTCUTS` in `editor.html`, [README.md](../README.md), `button_report` |
| a new script in `static/` | the script route list in `editor.py` |
| how touches or players are guessed | score it with `touch_report` and `compare_versions` first ([models.md](models.md)) |
| the rally rule | `open-volleyball-score` on every labelled video |
| the format of any file above | videos already processed must still open, and no label may be lost |

## Finding the rest

This lists the usual places, not every one. `grep -rnE "<name>" src tests` finds them all.
