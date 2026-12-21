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

Early, but usable for reviewing recreational indoor matches filmed from one fixed phone or camera.

- **One fully labelled recording** (46 rallies, hand-corrected in the editor): the cutter found all 46.
  Counting every edit a person would still make (a missed rally, a start off by more than 1.5 s, an end
  that cuts play short, merged or split rallies, a false clip), it needs 8 fixes over 49 clips, about
  1 in 6. On the second half, which the settings were not tuned on, it needs 4 fixes over 22 clips.
- **Six other gyms** (8 minutes each, different cameras, nets, balls and lighting), spot-checked by hand
  in 14 places: 40 of 41 s of marked play kept, with no check missing most of its play.
- Clips with little fast ball are marked **check** in the editor. On the labelled recording that mark
  covers all 4 false clips while marking 8 of 49 clips; elsewhere it marks about 1 in 4, including real
  failed serves, so it never removes a clip.
- Known gaps: the "ball is high" line is a fixed pixel height, so cameras mounted much higher or lower
  than the tested ones may need `--max-y`; a rally the tracker barely sees can be missed; two rallies a
  few seconds apart can come out as one clip.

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

### Step by step

The bar at the top of the editor walks through a video in the order that gives the best results: fit the court,
check clips, find players, name everyone, check guesses, who won each rally, touches, then stats and export. It says
what to do in the current step and how much is left, and its button goes to the next one. You can call a step done
early, or go to any step by clicking it. For just the cut video, check the clips and export. The video list shows how
far along each video is. **Find players** runs in the background; on the command line it is
`uv run --extra tracking open-volleyball --track-only --work-dir work/my-game`. Everything else is under **More tools**.

### Fixing clips by hand

Open the editor again (`--edit-only`). Start with **Next to check** (`U`), which steps through the clips
the cutter is least sure of; **Looks right** (`L`) marks one reviewed and moves to the next. For a rally
the cutter missed, put the playhead at its start and press **New clip here** (`N`), then set the end
with `O`. Clips you edit, add or mark reviewed keep their reviewed state in `spans.json`. Select any clip
by clicking it on the timeline, or with Prev and Next.
`+1 s start` and `+1 s end` widen it by a second and save straight away. `Adjust` opens a zoomed view
of the clip with 5 to 10 s either side, where its edges can be dragged or nudged by a second. Then
rebuild the video from the edited clips with **Export…** in the editor, or from the command line:

```bash
uv run open-volleyball path/to/match.mp4 --render-only
```

**Export…** asks how to treat dead time between clips (remove it, speed it up by 1.5–16×, or keep it),
how much extra time to add on each side of every clip (up to 3 s; clips that then overlap are joined, so
that gap isn't cut), and the resolution, quality and format (MP4 or WebM). It uses the original video,
with its sound, when it can find it, and saves to `review/exports/`; a download link appears when it's done.

Running the full process again re-cuts the clips and replaces hand edits. Press `?` in the editor for
every keyboard shortcut.

### Fitting the court

Press **Court** (`V`) in the editor to draw the court and net over the video. It jumps to the clearest
moment it can find (fewest people in view, looking first in the parts trimmed off before and after the
match), and the first time it shows a rough guess from the net's top tape. Drag the four court corners
(yellow) onto the court lines, and the net post tops (blue) and post feet (white) onto the posts; the net
is fitted on its own because the posts stand outside the sidelines. The painted lines found in the frame are
drawn in pink, and a court corner dragged near where two of them cross snaps there (hold Alt to place it
freely); **Find lines in this frame** (`J`) looks again after you move the video. The dark area around
the video grows as you drag a point towards its edge. Then **Save court**; corners may sit off the edge of the video, which is common
for the end line nearest the camera. Courts are often not regulation size, so positions are kept as
shares of the court's length and width; fill in the court's size and net height only if you know them.
The court is saved to `review/court.json`, and later steps use it to tell which side of the net, which
zone, and in or out. If the camera was knocked or moved partway through, go to that moment and press **Camera
moved here**: the fit from then on becomes its own, starting as a copy of the one before, and seeking across
the move shows each part's fit. The editor also looks for such moves itself (comparing the still parts of the picture
before and after each moment) and says in the court bar when one has no fit of its own yet.

### Naming players

Process with `--track` to find people in the rallies. Press **Players** (`P`) in the editor to see a box
around each person: orange with `?` when unnamed, green with a name when named. On a new video, start with **Find new players**: it shows the person least like anyone named so far, each
time you name one, so every player comes up within a few dozen names (on the home gym, all 12 in 29). Once
it only shows people you've named, use **Check guesses by player**, then **Continue naming** for the rest.
Press **Start naming** (**Continue naming** once anyone is named; it goes to the longest stretch left anywhere in
the video, since the longest cover the most time on court, and leaves out stretches under about 2 seconds)
(`H`): it goes rally by rally, pauses on the unnamed person seen longest, highlights them and puts the
cursor in the name box. Type their name and press Enter (as you type, real names from any video are listed, and letters that have a nickname, found by the nickname (typing "set" offers B (setter)); never other
letters; Enter takes the top one, or the one picked with the arrow keys, and Tab fills it in without naming; press Esc
first to name someone new whose name starts like a known one); it then jumps
to the next one.

Once a few people are named, the editor guesses the rest by how alike they look (a person
re-identification model, OSNet-AIN, run by the `recognise_players` step of `--track`). Once three players
have three names each, it also learns from the names which differences tell this gym's players apart, so the
guesses get better as you name. The guess is shown
as `Name?` on the box and filled into the name box, so Enter accepts it; the next two likeliest names are
buttons below, each with a picture of that person from their longest stretch to compare against (the
prefilled one is outlined). **Someone else?** after the guesses lists every other named player, most alike first, with a filter
box. **Check guesses by player** shows one player's photo beside everyone left to name whose likeliest
guess is them, across the whole video, least sure first (the wrong guesses gather at the top, so once the
pictures look right the rest can be trusted): press × on the ones that aren't them (Shift+× takes out a run) or Bad
box where the box misses the person (it comes back later with another of its pictures), or "or …" under a
picture when it's the next likeliest player instead, then Enter names the rest. ⤢ on a picture shows that stretch bigger, at six moments. Those
you took out come back under their next guess, and that player is never guessed for them again. Names given this way count as checked, since each was looked at.
Names accepted in bulk by older versions show with a dashed box and are kept apart from checked names: they
don't teach later guesses and don't count as ground truth (`player_boxes.json` marks each box `verified` or
not) until you name that stretch yourself. **Draw a missed person** is for someone the detector gave no box: drag a box around them on the paused video
and type their name. It's saved as a checked name at that moment (`"drawn": true` in `player_boxes.json`),
so scoring sees the detector's misses; Shift+click a drawn box removes it. A stretch you split gets its own appearance, so neither half inherits the other person. When a court is fitted, people who spend most of their stretch off it (scorekeepers and people waiting
by the sidelines) are drawn faintly and left out of guesses, Continue naming and the progress count; servers behind
the end lines still count. Guesses are limited to people on or near the fitted court when there is one, and
never put one name on two people at the same time. The person meant has a yellow dot at their feet on the video. Above the name box, a strip shows them at six
moments of the stretch with their body outlined in green (torchvision's Mask R-CNN v2, BSD-3 code and COCO
weights, downloaded once, about 170 MB; the box is drawn instead when no body matches it), for when they stand
in front of or behind someone. If one picture in the strip shows someone else (the tracker swapped who it
follows for a while), press the **×** on that picture: it greys out at once, and the editor finds where that person's part starts and
ends by appearance and takes just that part out, so the rest stays one stretch (with its name, if it has one).
The part taken out becomes the other person's own stretch: once you name (or set aside) the person on
screen, the panel moves on to them next.
People seen only after play stops (the last fast ball, plus a moment for it to land), when everyone huddles
and high-fives, are drawn faintly and not offered for naming either. You can also click a
picture to go there and press **Split box here**; the later part stays selected, so you can split again at the
next change. When a strip shows several people, press × on each picture that isn't the person you're naming (Shift+× takes out every picture from the last × up
to that one):
each other person is offered next, one after another, until everyone is named. **Not a player** sets aside
unnamed a real person who isn't playing (a scorekeeper, someone waiting) that the court check let through; it
is never guessed. **Not a person** does the same for a box with
nobody in it (a post, a bag, a shadow), and keeps it as a detector mistake.

**Name everyone** (in the Players panel) is the quickest way to label a video: one card per person, most seen
first, each with pictures from their most different clips. Type a name and press Enter, and every clip on the card
gets it. **Other team** sets a card aside with every other card in the same bright shirt. If a card shows two people,
click the other person's pictures and press **Split**. A card that is mostly
someone you've already named offers their name; press Enter if it's right. The pictured clips count as checked; the rest are accepted
guesses. Clips that aren't clearly anyone are left unnamed. Fit the court first, so spectators get no card.

**Fill in the rest** (on the same page) names everyone's other cards and clips once each person has been named on one
card. It solves the whole video together: nobody can be in two places at once, and each person's look is learned again
from their surest clips. Anyone you didn't name stays unnamed. Undo takes the last fill back.

**Other team** is for a match against people you don't need named. Pick one opponent and press it: everyone in the
same shirt across the whole video is shown, least sure first. Click any who are on your team, then press Enter to
set the rest aside. People with a real name are left alone. For an opponent in a different shirt, use **Only this
person**. To leave out spectators, fit the court.

Under each strip picture, **Bad box** marks a moment where the box missed its person (it sits between
people or on empty floor). The stretch keeps its name; the mark is saved in roster.json (`bad_boxes`) as a
label for tuning the detector. Click it again to unmark. When every picture left is a bad box (say a one-picture stretch of two people
overlapping), the stretch is set aside unnamed and the panel moves on.

If you don't know someone, press **Unnamed** (or Enter on an empty box): they get a letter, A, B, C and so on.
The guesses include letters, so the same stranger in a later rally is usually offered as `A?`. At the end,
**Edit player list** shows everyone named in the video side by side, letters first: drag a card onto another if
they're the same person (or press **Merge** on one card and **Into** on the other, or pick two in its Merge
boxes), change a name to rename them, or give a letter a nickname ("purple shorts") that shows
beside it everywhere while you label. Press **Fix pictures** on a card to see one picture of every stretch named as them: **Not them** unnames a
wrong one (it comes up for naming again), and clicking a picture goes there. Press **Change picture** on a card to see pictures from across that person's stretches, and click one to
make it their photo, the picture used on their guesses. **Undo** (or Cmd/Ctrl+Z) steps back through every change in the editor, clips and names alike, newest
first, and **Clear all names**
removes every name, skip and split in the video to start again (Undo brings them back until you reload).
You can also click any box, or click a guess card (or press its number, 1-7; 8 opens Someone else?) instead
of typing. Each name covers one *stretch*: the same person followed until they were lost from view.
Shift+Enter (or Shift with the number) names everyone in the same shirt group at once; shirts are often a
team colour, so check the result and use **Unname** on any box that isn't that person. **Split box here**
cuts a stretch in two at the playhead when it jumps to someone else. **Merge** joins two names for the
same person.

Names are saved to `review/roster.json`, and box by box to `review/player_boxes.json`, which is what the
benchmark scores a tracker against (`"players": {"tracks": ..., "labels": ...}` in the manifest).

With several matches, process each into its own `--work-dir` under one folder, then open them all:

```bash
uv run open-volleyball --library work
```

The home page shows every processed video as a card with a thumbnail, its length, clip count and kept
time; click one to edit it, and use **All videos** to go back. **Add video** takes a link or a file path
on this computer and cuts it in the background into a new folder under the library, showing progress
on its card.

**Collections** (linked from the video list) keep sets of video links, such as one tournament's games, so they can be
found again before any is downloaded. They live in `collections.json` in the library folder:
`{"collections": [{"name": "...", "date": "YYYY-MM-DD", "videos": [{"label": "Game 1, set 1", "url": "https://youtu.be/..."}]}]}`.
A video already in the library links straight to it.

**Players** (also linked from the video list, and from each name on the stats page) gathers everyone named in any
video, matched by name with case and spacing ignored: games, time on court, rallies, touches and serves, and each
person's page links every touch moment back to the editor.

Outputs go in `work/review/`: `spans.csv` and `spans.json` (rallies), `kept_spans.mp4` (rallies only),
`ball_track.csv` (per-frame ball position), `court_guess.json` (first court guess), `timings.json`, and with `--track`, `tracks.json` and `person_detections.npz`. Footage and outputs in `work/` are git-ignored.

### Who won each rally

**Rally outcomes** opens a page that goes one rally at a time. It plays the end of the rally and then the next
serve, since the team that wins a point serves the next one. Press `N` or `F` for the side of the net (as the
camera sees it) that won, then a number for how: kill, ace, block, serve error, attack error, other error or
not sure. After the first label it guesses the winner from where the next serve was tossed (the ball's first
sightings fall into two groups, one per end of the court, per camera position), and Enter takes the guess.
`Space` replays, `W` plays the whole rally, and the arrow keys move between rallies. Labels are saved to
`review/rally_outcomes.json`, matched to clips by their start.

### Touches

**Touches** opens a page that goes one rally at a time through the moments the ball was played. Yellow rings
on the bar under the video are touches found from the ball's path: the serve (its first sighting) and every
sharp bend in its flight, which gravity alone can't make (the top of an arc bends slowly and is left out). Each
plays slowly around its moment; press `1` to `3` for the likeliest touchers (the named people whose upper body
is nearest the ball then), `4` for anyone else, `0` when you can't tell who, or `X` when it wasn't a touch.
`,` and `.` move the moment by a twentieth of a second, `T` adds a missed touch at the playhead, and Enter
finishes the rally: anything still unnamed is dropped. Labels go to `review/touches.json`, with the rallies
gone through to the end, so the proposals can be scored (found, missed, wrong) and tuned on them.

### Player stats

**Player stats** shows, from the names given so far, each player's time seen during rallies, how many rallies
they appear in, and where their feet were on the fitted court (near end at the bottom). Nothing new to label.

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

To check that a setting change generalises, tune it on every labelled video but one and score it on that
one, for each video in turn. A change is worth shipping only if no held-out video gets worse, judged in
this order: a rally it used to find is missed (failed serves included), play is cut short, more fixes are
needed. Fewer fixes never make up for a newly missed rally. Extra footage beyond the hand-edited clips is
reported against a 10% target; it overstates dead time, because hand-edited ends run loose.

```bash
open-volleyball-score work/benchmark.json --leave-one-out --grid min_density=0.1,0.15,0.2 --grid min_length_seconds=1,2
```

The app keeps where you are in the address, so reloading, or opening a saved link, comes back to the same
place: the video, the time, whether Players or Court is open, the selected person, the timeline zoom, the trim
panel and its handle, and any open dialog (export, guess check, keys, add video), for example
`/edit?video=…&t=525.00&mode=players&person=444&view=500.0-560.0`. Preferences such as fast-forward speed
and line snapping are remembered by the browser instead.

### Steps and factors

Processing runs as named steps (`track_ball`, `cut_rallies`, `render_kept`, and `track_players` with
`--track`). Each run writes `review/timings.json` with the seconds each step took per minute of video.

The rally decision is a chain of optional **factors**, defined in `src/vball_footage/pipeline.py`: a factor
either filters ball samples before the rally rule or adjusts clips after it. Switch factors per video in
`review/pipeline.json`, for example `{"factors": {"distractor_mask": false}}`. To see whether each factor
earns its place, score every factor with and without it:

```bash
open-volleyball-score work/benchmark.json --ablate
```

## Licence

MIT. See [LICENSE](LICENSE). Third-party code and model notices are in
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). Player detection uses torchvision (BSD). It does not use
Ultralytics YOLO, which is AGPL-3.0.
