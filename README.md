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
  that cuts play short, merged or split rallies, a false clip), it needs 9 fixes over 50 clips, about
  1 in 6. On the second half, which the settings were not tuned on, it needs 4 fixes over 22 clips.
- **Six other gyms** (8 minutes each, different cameras, nets, balls and lighting), spot-checked by hand
  in 14 places: 40 of 41 s of marked play kept, with no check missing most of its play.
- Clips with little fast ball are marked **check** in the editor. On the labelled recording that mark
  covers all 5 false clips while marking 14 of 50 clips; elsewhere it marks about 1 in 3, including real
  failed serves, so it never removes a clip.
- Known gaps: the "ball is high" line is a fixed pixel height, so cameras mounted much higher or lower
  than the tested ones may need `--max-y`; a rally the tracker barely sees can be missed; two rallies a
  few seconds apart can come out as one clip.

## One command to rally clips

On a Mac with [Homebrew](https://brew.sh), or on Ubuntu or Debian:

```bash
./clips.sh path/to/match.mp4
```

It installs what is missing (uv, ffmpeg, yt-dlp, the app and the ball model weights), cuts the video, and says where
the rallies-only video is. The first run downloads a lot and takes a while. It never cuts a video again over your
fixes. Windows and Intel Macs aren't covered.

To check or fix the clips, open the editor:

```bash
./clips.sh --editor
```

### Just my rallies

In the editor, work down the steps as far as **Name everyone**, and name yourself. Then open **Players** from the
video list, pick your name, choose **On court**, tick the games and export. You get one video of your clips.

## Install

The steps the script takes, for doing them by hand. You need [uv](https://docs.astral.sh/uv/) and ffmpeg, and yt-dlp
to add videos from a link.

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

### Body poses (optional)

With a pose model, the guess at who touched the ball also looks at whose hand was nearest it:

```bash
uv sync --extra dev --extra tracking --extra poses
uv run open-volleyball-weights --poses
```

Finding players then takes several minutes longer for each match. Everything works without it.

## Run

```bash
# 1. Trim: opens the editor at http://127.0.0.1:8765. Set the match start and end, then Save.
uv run open-volleyball path/to/match.mp4 --edit-only

# 2. Process: rally cutting on the trimmed range. Add --track for player tracking.
uv run open-volleyball path/to/match.mp4
```

### Step by step

The bar at the top of the editor walks through a video in the order that gives the best results: fit the court,
check clips, find players, name everyone, check guesses, label rallies, a final check, then stats and export. It says
what to do in the current step and how much is left, and its button goes to the next one. You can call a step done
early, or go to any step by clicking it. For just the cut video, check the clips and export. The video list shows how
far along each video is. **Find players** runs in the background; on the command line it is
`uv run --extra tracking open-volleyball --track-only --work-dir work/my-game`. For a later set of the same day, `--names-from work/my-first-set --work-dir work/my-game` then names the same players in it as guesses to check. Everything else is under **More tools**.

### Sound

Every video has a speaker in its corner: click it to mute, or point at it for the volume. The level is kept between
steps and videos. The key is `M`, and `V` in Label rallies, where `M` moves a touch. Slow motion is silent, and so is anything faster than 2×.
Videos processed before the editor had sound get it from their originals with
`uv run open-volleyball --library work --add-sound`; their pictures and labels stay as they are.

`⌘ Enter` (`Ctrl Enter` off a Mac) presses **Next** in the bar at the top, on every step and while typing a name. While the step
isn't finished it says what is left.

### Fixing clips by hand

Open the editor again (`--edit-only`). A video already edited down to its rallies is cut at its own edits. **Check clips** goes through every clip in order: **Looks right** (`L`) marks one
reviewed and moves to the next one left, as does **Next to check** (`U`). Orange ones are those the cutter is least sure of. Striped ones marked **weak** were too
short and too close to the next clip to count as rallies: one stays out of every other step and of the export until you press **Looks right**. For a rally
the cutter missed, put the playhead at its start and press **Add rally** (`N`), then set the end
with `O`. When a clip is really two rallies, go to where the first one ends and press **Split here** (`S`), then drag the ends in between
apart. If it was labelled already, touches stay with the part they are in, and the result with the part that has the last named touch.
**Looks right**, **Not a clip** (`X`) and **Next to check** skip straight to the next clip. With **Fast-forward between clips** (`G`) on, they play what lies
between at the speed you pick, to spot a missed rally: `Space` stops, `←` steps back and plays the rest of that gap at normal speed, and
`L`, `X` or `U` skips the rest of it. The choice is kept for the next videos.
**Sure clips look right** (`Shift+L`) settles every clip left at once, except the orange ones, which stay to check. They are listed
as "not looked at" and kept apart from the reviewed ones (`assumed` in `spans.json`), and one `Z` takes them all back.
A clip played from its start to its end is marked reviewed by itself; `Z` takes that back, and it then stays to check until you mark it. Clips you edit, add or mark reviewed keep their reviewed state in `spans.json`. Select any clip
by clicking it on the timeline, or with Prev and Next.
In **Check clips** the timeline shows about a minute, and the thin bar under it the whole match: click that
bar to go somewhere, or drag it to look along. Drag the picked clip's white ends to fix it; letting go saves.
Under **More clip tools**, the `+1 s` buttons widen it by a second and save straight away. **Fix start or end** (`A`) opens a zoomed view
of the clip with 5 to 10 s either side, where its edges can be dragged or nudged by a second. Then
rebuild the video from the edited clips with **Export…** in the editor, or from the command line:

```bash
uv run open-volleyball path/to/match.mp4 --render-only
```

**Export…** asks how to treat dead time between clips (remove it, speed it up by 1.5–16×, or keep it),
how much extra time to add on each side of every clip (up to 3 s; clips that then overlap are joined, so
that gap isn't cut), and the resolution, quality and format (MP4 or WebM). **Highlights only** keeps the best
rallies that fit the minutes you give: longer ones, with more touches and more sends over the net. It uses the
original video, with its sound, when it can find it, and saves to `review/exports/`; a download link appears when
it's done.

**Players** (in the video list) shows each named person across every video, with the clips they touched the ball in
from **Label rallies**. **On court** lists every clip they were seen in as well. Tick the games and export to get one
video of that player's clips, saved to `player_exports/` in the library folder.

Running the full process again re-cuts the clips and replaces hand edits. Press `?` in the editor for
every keyboard shortcut. Undo for clips, names and touches still works after a reload, in the same tab, as long as
nothing else has changed them since.

### Working out the camera (optional)

The near corners are often out of the picture. If you have a program that can work out the camera from the painted lines,
set `OPEN_VOLLEYBALL_CAMERA_SOLVER` to its command. It runs after you save a court, and its court is drawn in green over
the video; the top of `camera_solver.py` says what it is given and what it must write. None is included, and nothing else
needs one.

### Fitting the court

The **Fit the court** step jumps to the clearest moment it can find (fewest people in view, looking first in the parts
trimmed off before and after the match). The court is how players are told from spectators. For a new video, click the top of the net straight above each sideline, then
any four spots painted on the floor. It asks for where the 3 m lines meet the sidelines first: click any other dot on
the small court to use a spot you see better, **Can’t see it** for a hidden one, or **No 3 m lines here** for a court
without them. From those, `court_camera.js` works out
about where the camera stands, and draws a full court and net as it would see them. Then drag any yellow line or dot
onto the paint. The rest of the court follows, so corners outside the picture never need placing. Once three are placed,
only what you drag moves. Click a dot and W, A, S and D move it one pixel at a time, or ten with Shift. The
magnifier stays on it until Esc or a click elsewhere. Put the lines on
the outside edge of the paint, which is what a court is measured to. The saved corners are those of the real court that fits every dot best; a dot that can't be
right together with the others turns red, and a click puts it where they say.
A video filmed from the same spot as one you fitted before starts with that court, turned to match: look, and press Next.
**Start over** places the court again from the net, and keeps the old one until you finish.

If people stand on the lines, press **Hide people** (`H`). It puts many moments of the match together, so nearly everyone
disappears and the floor shows. Place and drag on it as usual. **Show people**, `H` again or moving in the video goes
back to the normal picture. Anyone who stays in one place all match, such as a referee, stays in the picture.

The court sticks to painted lines close to where you drag (hold Alt to place it freely); **Find lines in this frame**
(`J`), under **More**, shows all of them. Changes save by themselves. The court is taken to be 18 by 9 m unless you fill in
its size, also under **More**.
The court is saved to `review/court.json`, and later steps use it to tell which side of the net, which
zone, and in or out. If the camera was knocked or moved partway through, go to that moment and press **Camera
moved here**: the fit from then on becomes its own, placed the same way, and seeking across
the move shows each part's fit. The editor also looks for such moves itself (comparing the still parts of the picture
before and after each moment) and says in the court bar when one has no fit of its own yet.

### Naming players

**Find players** follows everyone through the video. It starts when you go on from the clips, and is only a
wait: the bar shows how far it is. Once players are found the step is passed over, and naming can start while the name
guesses are still being prepared: that page opens by itself if you are waiting for it. **Check guesses** goes on to Label rallies
by itself when there is nothing to check.

**Name everyone** opens on a picture from the start of a rally with a box round each person: green for your side of the
net, orange for the other. With **Just my team** chosen, only your side is asked for; **Both teams** brings back the other
side's boxes, with anything typed in them. Name anyone you know there, and say what position they play if you like:
once only one kind of position is left on a team of six (two outsides, two middles, a setter, an opposite), the rest
show it in italics until you choose otherwise.
The picture is there first, and the names to fill in follow it.
Below it, the page shows one card per person, most seen first, each with pictures from their most different clips.
Once someone is named, the next time the cards are drawn those from across the net go to the end, unless you are
naming both teams.
Type a name and press Enter, and every clip on the card gets it.
Empty the box and press Enter to take it off again. **Other team** sets a card aside with every other
card in the same bright shirt. If a card shows two people, click the other person's pictures and press **Split**: whoever was
taken out gets a guess from the people named so far. Names used before are finished as you type.
Once everyone in one game of a run has a name (six a side, or your six when the other team is set aside), only the
people at that run are offered, in all its games; anyone new can still be typed. Games are the same run when their titles
share a date and name, such as "2026-08-18 · Tuesday run Game 1" and "2026-08-18 · Tuesday run Game 2".
The run's other games then start with a guess for each person, in italics with a "?" on the picture. Nothing is saved until you
press Enter on it. If a card has someone else's pictures on it, click those and press **Split** first. A
card that is mostly someone you've already named offers their name; press Enter if it's right. The pictured clips
count as checked; the rest are accepted guesses. Clips that aren't clearly anyone are left unnamed. Fit the court
first, so spectators get no card.

At the top of that page, tick **who played on your team** and press **Find them**: each card gets the name of the
teammate it looks like in your other videos, or says it looks like nobody on the team, and one button sets all of those
aside. Every name still needs your Enter. Add someone new by name, and the app says when a card may be them. The team is
kept in `review/team.json`.

**Fill in the rest** (on the same page) names everyone's other cards and clips once each person has been named on one
card. It solves the whole video together: nobody can be in two places at once, and each person's look is learned again
from their surest clips. Anyone you didn't name stays unnamed. To take a wrong
name off, use **Fix pictures** in **Edit player list**. **Done**, after the last card, does the same and opens Check
guesses, as soon as the name guesses are ready.

**Check guesses** shows one player's photo beside everyone left to name whose likeliest guess is them, across the
whole video, least sure first. Click the ones that are someone else (Shift+click takes out a run), **Bad box** where the
box misses the person, **Other team** or **Not playing** to set someone aside for good, or "or …" when it's the next
likeliest player instead. Or type who it is: names you already use are offered as you type (arrows and Enter pick one, Esc keeps
what you typed). Enter names the rest. ⤢ shows that stretch bigger, at six moments. Those you took out come
back under their next guess, and that player is never guessed for them again.

Anyone who stays across the net from your team during a rally, or off the court, isn't asked about at all. That needs a fitted court, and
reads your team's side rally by rally from those already named.

**Edit player list** (in this step's More tools) shows everyone named in the video side by side: drag a card onto
another if they're the same person, or change a name and press Enter to rename them (a name someone else already has joins the two).
Someone named only by a letter can get a nickname, like "purple shorts". **Fix pictures** on a card shows one picture of
every stretch named as them, and **Not them** unnames a wrong one. **Change picture** picks their photo. **Undo** (or
Cmd/Ctrl+Z) steps back through every change, newest first, and **Clear all names** starts the video again.

The guesses come from how alike people look (a person re-identification model, OSNet-AIN). Once three players have
three names each, they also learn from the names which differences tell this gym's players apart. With a fitted court,
people who spend most of their time off it are left out, and one name is never put on two people at the same time.
Body outlines are drawn by torchvision's Mask R-CNN v2 (BSD-3 code and COCO weights, downloaded once, about 170 MB).

Steps open in order: each stays shut until the ones before it are complete (80% of time on court named, or nobody left
to name; every rally answered). The button to
the next step stays off until this one is done: the court saved, the trim saved or nothing to trim, no pictures left
in Check guesses. **Match view**, which also exports, opens as soon as the
clips are checked, since exporting needs no labels.

**Match view** is where a labelled match is watched: pick a player, a kind of touch (serves, kills, assists, errors and
so on), who won the point or how it ended, and what matches plays one after another, without the time between rallies.
Each number in its stats plays the moments it counts: what a touch was (receive, set, attack, dig, block) comes from the
order of the touches, and who went up to block, touched or not, from how high hands are at the net.
Kills, blocks and errors go to the last player on the team to touch the ball. A rotation lasts until the next player serves, so its
points include those the other team served after. In the pictures of where everyone played, time on striped floor is missing: the camera doesn't see it. Once every rally is labelled, clicking the video on the home page opens it.

The boxes on the video show who is who (green when named, orange when not); clicking one does nothing. A video opened
from the list goes to the first step left to do, and each step shows only its own controls.

Names are saved to `review/roster.json`, and box by box to `review/player_boxes.json`, which is what the
benchmark scores a tracker against (`"players": {"tracks": ..., "labels": ...}` in the manifest).

With several matches, process each into its own `--work-dir` under one folder, then open them all:

```bash
uv run open-volleyball --library work
```

The home page shows every processed video as a card with a thumbnail, its length, clip count and kept
time; click one to edit it, and use **← Videos** to go back. **Add video** takes a link or a file path
on this computer and cuts it in the background into a new folder under the library, showing progress
on its card.

One long recording with several games in it can become one video per game. List the games in a `games.json`, with
times in seconds, `m:ss` or `h:mm:ss`:

```json
{"games": [{"start": "1:30", "end": "24:10", "title": "Game 1"},
           {"start": "27:00", "end": "49:45", "title": "Game 2"}]}
```

```bash
uv run open-volleyball long.mp4 --games games.json --work-dir work/my-day
```

That makes `work/my-day/game-1`, `game-2` and so on, each trimmed to its game. They share one 1080p copy, and the
recording is not copied, so keep it where it is. Folders already there are never written over. The games show on the
home page with no clips yet; the command prints how to cut each one's rallies.

**Collections** (linked from the video list) keep sets of video links, such as one tournament's games, so they can be
found again before any is downloaded. They live in `collections.json` in the library folder:
`{"collections": [{"name": "...", "date": "YYYY-MM-DD", "videos": [{"label": "Game 1, set 1", "url": "https://youtu.be/..."}]}]}`.
A video already in the library links straight to it.

**Players** (also linked from the video list, and from each name on the stats page) gathers everyone named in any
video, matched by name with case and spacing ignored: games, time on court, rallies, touches and serves, and each
person's page links every touch moment back to the editor.

Outputs go in `work/review/`: `spans.csv` and `spans.json` (rallies), `kept_spans.mp4` (rallies only),
`ball_track.csv` (per-frame ball position), `court_guess.json` (first court guess), `timings.json`, and with `--track`, `tracks.json` and `person_detections.npz`. Footage and outputs in `work/` are git-ignored.

### Labelling rallies

**Label rallies** goes one rally at a time: first who touched the ball, then who won the point. Yellow rings on the
timeline are touches found from the ball's path: the serve (its first sighting, a purple square) and every sharp bend
in its flight, which gravity alone can't make (the top of an arc bends slowly and is left out). Each plays slowly
around its moment. With a fitted court, the ball's fall between touches tells how far away it was, so someone standing in front isn't taken for the player behind. The guess shows on the ball itself, with how often guesses like it have been right: in a yellow box it can be trusted.
Press Enter to take the suggested player, marked ↵, or the key on a player's button: `1` to `6` for the first team listed, `Q` `W` `E` `R` `T` `Y`
for the second, and on along the same row for substitutes. `O` is the other team, and Delete is for when it wasn't a touch. Drag a ring along the timeline to move its touch. Or step
the playhead with `,` and `.`, a twentieth of a second at a time, and press `M` to move the outlined touch
there, or `A` to add a new one. The pink tail (`B`) is where the ball was just seen; it is dashed where the ball was
hidden but its flight or bounce could be worked out, and broken where it couldn't. **Keys and colours**, under the players, lists every key and what each colour means. The timeline gives every second the same room, so a long rally
scrolls; pinch it, or press `-` and `=`, to zoom.

A small dashed grey diamond with a `?` on the timeline is a hint that a touch may have been missed there: the ball seems to
change course between two touches that were found. It was measured on too few rallies of one game to be more than a
hint: it is never a touch, never filled in, and never counted anywhere, and a rally is labelled the same if you ignore it.
Click it, or press `H`, to watch the moment. Then **Add this touch** (`Enter`) adds a touch halfway between the two touches around it, just as `A`
would, for you to name and move to its moment, and undo takes it back; **No touch** (`J`) takes the hint away for good. Hints
need the court to be fitted, as that says where the camera stood, so a video without one shows none. They also need numbers
that aren't part of this project: set `OPEN_VOLLEYBALL_MISSED_TOUCHES` to a JSON file with the fields of `HintNumbers` in
`missed_touches.py`.

**Fill in sure touches** (`P`) is quicker. The rally plays on through the touches we're sure of, fills in their names with a
dashed border, and stops at the rest. When a name is wrong, press the right key before the next touch starts. If you go
back and change or remove an earlier touch, the names filled in after it are worked out again, and it asks where it is no
longer sure; names you gave stay, and one undo puts everything back. On four labelled
games this would take 43% fewer key presses, with 93% of the names filled in right, so watch as it plays. Leave it off for a
game you mean to test the guesses on.
With `OPEN_VOLLEYBALL_NET_SIDE` set (see `net_side.py`), it also stops where the ball's flight puts a touch on the other
side of the net from the guess, and says which side.

When a rally runs on too long, or starts too early or late, **Edit rally** (`X`) opens it with an end to drag on either side. Its named
touches and result stay, and can't be cut off by mistake; guessed touches outside it are left out. When it is really two rallies, go to
where the first one ends (`,` and `.` step a little) and press `S` to split it there; each then has its own ends to drag, to cut out the
time in between. Touches stay with the rally they are in, and the result with the one that has the last named touch. When it isn't a
rally at all, press `X` again there (**Not a clip**): it leaves the list, and `⌘Z` or **Undo** returns it with its labels.

A touch without a name loops until you give it one. Naming, adding or moving a touch lets the rally play on from it; the next
one without a name then loops, and `L` loops any touch.

Once every touch is named (or you press `D` for Done), the rally plays on a loop. Press a number for how it ended: kill, ace,
block, serve error, attack error, other error or not sure. When the touches and the next serve agree on who won, that is all;
otherwise press `N` or `F` for the side of the net, as the camera sees it, that won. `R` is a point stopped and replayed. After the first label it guesses the winner from where the next serve was
tossed, since the team that wins a point serves the next one, and Enter takes the guess. The next rally then starts;
touches still unnamed are dropped. Cmd+Z (or Ctrl+Z) takes back the last change to a touch, a result, or where a rally
starts, ends or splits, even in a rally already finished, and with Shift puts it back.
A finished rally opens on its touches, so number keys name players there; click another ending to change it, or press `D` for its keys.
How it ended and who won can also be clicked before the touches are done (`N` and `F` work too). The touches stay to be named,
and naming the last one, or `D`, then finishes the rally.

Winners are saved to `review/rally_outcomes.json`, matched to clips by their start. Touches go to `review/touches.json`,
with the rallies gone through to the end, so the proposals can be scored (found, missed, wrong) and tuned on them.

Results stay with their rallies when clip edges or the trim move. A trim that would drop or cut a rally with a result asks
first, and widening it again brings those clips back.

### Final check

Once every rally is labelled, **Final check** lists what the rules of volleyball don't allow, or rarely do: too many
touches in a row, someone touching it twice, the wrong side or player serving, or an ending that doesn't fit the last
touch. Each one says what is odd and plays that moment slowly, zoomed in on the ball. Change the ending there, open the
rally to fix its touches, or say it is right as it is.

### Player stats

**Player stats** shows, from the names given so far, each player's time seen during rallies, how many rallies
they appear in, and where their feet were on the fitted court (near end at the bottom). Nothing new to label.

### Checking the recording

`python -m vball_footage.recording_quality work/NAME/review`, after the ball and players are tracked, says whether the
recording is poor and why. Where "poor" starts has to be fitted to real games: set `OPEN_VOLLEYBALL_RECORDING_LIMITS`
to a JSON file with the fields of `Limits` in `recording_quality.py`. Without it you get the measurements and no warning.

### Counting button use

Off unless you ask for it. Start the app with `OPEN_VOLLEYBALL_COUNT_BUTTONS=1` and open `/buttons` (linked from the video
list) to see, step by step, how often each button was clicked or its key pressed, and how long it was on screen, least used
first. The counts stay on this computer, in `button_use.json` in the library folder. Nothing typed, no player names and no
button wording that could hold one is recorded. Delete the file to start again.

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

One factor, `rally_spacing`, marks short clips squeezed in right before another as weak and looks harder in long gaps. It needs
numbers fitted to videos you have checked: set `OPEN_VOLLEYBALL_RALLY_SPACING` to a JSON file with the fields of
`SpacingNumbers` in `src/vball_footage/rally_spacing.py`. Without it, it does nothing.

## Licence

MIT. See [LICENSE](LICENSE). Third-party code and model notices are in
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). Player detection uses torchvision (BSD). It does not use
Ultralytics YOLO, which is AGPL-3.0.
