# The Python package: one concept per module

Inputs: the module you are changing, the modules it imports, and its `../../tests/test_<module>.py`. Do not load the
whole package; `editor.py` is large, so search it for the route or function you need.

To see who depends on a module: `grep -rlwE "<module>" . ../../tests`. Data files shared between modules are listed in
[docs/changes.md](../../docs/changes.md).

## Code rules

- Type annotations everywhere, no `Any`, no bare or swallowed `except`, small flat functions, named
  constants instead of magic numbers, absolute imports.
- Tests go through public functions, one per behaviour, table-driven when only inputs differ. A new test
  must fail without its change.
  First look for a test that would already catch the failure, and add a case to it when one is close. When
  nothing new could break unnoticed, add no test and name the one that covers it. There is no target count.
- Update the README when a user-visible command, key or file changes.

## Where things are

Each line is the start of the module's own docstring. `tests/test_agent_docs.py` fails when a module is missing here.

### Getting a video in

- `cli.py`: Command-line entry point.
- `intake.py`: Intake: turn a local video file or a URL into a local MP4 we can process.
- `add_video.py`: Add a video to the library from the editor: cut it in a background process, one folder per video.
- `games.py`: Split a long recording into games: one library folder per game, all sharing one 1080p copy of the video.
- `library.py`: Find processed videos under a folder, so the editor can list them and open any one.
- `recording_quality.py`: Say before a game is reviewed whether its recording is poor, and why: python -m vball_footage.recording_quality work/review.
- `add_sound.py`: Gives a 1080p copy made before copies kept their sound the sound of its original.
- `edited_video.py`: Clips of a video somebody already edited: the time between rallies is gone, so each piece between two edits is one.
- `video_collections.py`: Collections: named sets of videos, such as one tournament's games, kept as links so they can be found again before any of them is downloaded.

### Cutting rallies

- `pipeline.py`: Processing as named steps with timings, and rally cutting as a chain of switchable factors.
- `ball.py`: Ball tracking with TrackNet, and rally detection from the ball track.
- `tracknet_model.py`: TrackNet network from TrackNetV3 (https://github.com/qaz812345/TrackNetV3).
- `ball_spots.py`: Every spot the ball might be in each frame, and the path through them a ball could most likely have flown.
- `find_ball_spots.py`: Track the ball again in a video processed before every spot was kept: python -m vball_footage.find_ball_spots work/review.
- `rally_spacing.py`: Choose the clips that are spaced the way rallies are.
- `dead_time.py`: Dead-time cutting: find spans of play by measuring frame-to-frame motion.
- `gray_frames.py`: Small grey pictures of a whole video, one after another.
- `review.py`: Review outputs: a CSV of play spans and a trimmed video of only those spans.
- `export.py`: Export the match as a video: clips with padding, and dead time kept, sped up or removed.
- `player_export.py`: One video of a player's clips across games: each game's part rendered to the same size, then joined.
- `highlights.py`: Which rallies make the best highlights: each scored from its length, net crossings and touches.
- `render_job.py`: Render the kept-clips video in the background, so the editor can start it and report progress.

### Court and camera

- `court.py`: Map image points to court positions, and a first guess at the court for a person to correct.
- `court_frame.py`: Find a moment with as few people in view as possible, so the court lines are easy to see when a person fits the court.
- `empty_court.py`: The court with nobody on it, for fitting it: people stand on the lines, but not on the same spot all match.
- `court_lines.py`: Find long painted lines on the floor, to show as guides and to snap court corners to while fitting.
- `known_gym.py`: The court of a video nobody has fitted yet, from another video filmed from the same spot, where a person did fit it.
- `camera_file.py`: A camera worked out from the lines painted on the floor, for videos where the near corners are out of the picture.
- `camera_solver.py`: An optional program, installed separately, that works out where the camera stood from a video and its fitted court.
- `camera_moves.py`: Find when the camera was knocked or moved, so the court can be fitted again from there.

### Finding players

- `tracking.py`: Player tracking: detect people on play spans, link detections over time, group tracks by appearance.
- `find_players_job.py`: Find and follow the players of already cut videos in a background process, one video after another, for the guide's "Find players" step.
- `person_change.py`: Cut a track where its box moves on to someone else, which happens when players cross.
- `carry_names.py`: Keep names when a video is tracked again: new track ids mean nothing to the old roster.
- `reid.py`: Person re-identification: an appearance vector per person crop, close for the same person.
- `osnet.py`: OSNet-AIN x1.0: a person re-identification network (inference only).
- `learned_view.py`: Learn, from the names given so far in a video, which parts of the appearance vectors tell its players apart.
- `clothing.py`: Telling teammates apart by the colours they wear, read at the shirt, shorts, knees and shins.
- `shirts.py`: Find everyone wearing the same shirt as one person, to set a whole opposing team aside at once.
- `stretch_cut.py`: Cut one wrong moment out of a stretch: when the tracker swapped to someone else for a while, find where the other person's part starts and ends by appearance, so it can be split off.
- `stretch_strip.py`: A strip of close-ups of one person at a few moments of their stretch, so the person meant is clear even when, at the moment on screen, they stand in front of or behind someone else.
- `stretch_vectors.py`: Appearance vectors for stretches a split or a × changed, kept on disk beside the tracks.

### Naming players

- `roster.py`: Player names for one video: which tracks and appearance groups belong to which player.
- `people.py`: Group a video's clips into people, so each person is named once instead of clip by clip.
- `card_order.py`: Which of the cards still to name wait at the back: those that mostly stand across the net from the named players.
- `card_answers.py`: Save who a person card is: a name, or one of the set-aside lists, for all of the card's clips at once.
- `fill_names.py`: Fill in the rest: once each person has been named on one card, name their other cards and clips.
- `player_suggest.py`: Who is this? Suggest names for unnamed tracks from how much they look like tracks already named.
- `earlier_names.py`: Name the people in a new set from an earlier set of the same day.
- `run_guesses.py`: Guess who everyone is in a run's next game, from a game of it where everybody has a name.
- `run_names.py`: Whose names to offer while naming a video: everyone ever named, until everybody at its run is known.
- `whole_video.py`: Name everyone in a video from a few names, by solving the whole video at once.
- `known_looks.py`: Name the people on a team from how they looked in other games, once told who is on it.
- `lineup_stills.py`: A few stills with everybody in them, to say at a glance who is who and who plays with whom.
- `two_teams.py`: Who plays for which team in one video, as a person said: their own team, and any opponents they know by name.

### Touches and outcomes

- `touches.py`: Touches: the moments someone plays the ball, labelled by a person, proposed from the ball track.
- `ball_path.py`: The ball's path cleaned up, and where it bends sharply: what touches are worked out from.
- `ball_depth.py`: How far from the camera the ball was at a touch, so the player in front of it isn't taken for the one behind them.
- `body_poses.py`: Whose hand was nearest the ball at a touch, from the joints of the people around it.
- `find_body_poses.py`: Find the joints of the people around the ball at each proposed touch, for body_poses.py to read.
- `body_outline.py`: The outline of the body a box follows, so the person meant is clear where people overlap.
- `team_guess.py`: How likely a touch was on the far side, from the ball and who stood by it, when a private model file is under the work folder.
- `touch_guesses.py`: What the Label rallies page shows: each clip's proposed and labelled touches, with likely touchers for each.
- `turn_rules.py`: What the rules of the game add to a guess at who touched the ball: whose turn it is, and that nobody plays it twice in a row.
- `touch_types.py`: What kind of touch each one was, from the rules: serve, receive, dig, pass, set, attack or block.
- `touch_checks.py`: Touches whose guess another look at the video disagrees with, for the person labelling to check.
- `missed_touches.py`: Where a touch was probably missed: between two proposed touches, the ball's flight turns as only a touch could turn it.
- `block_jumps.py`: Who went up to block each attack, whether or not they touched the ball.
- `servers.py`: A guess at who serves, for when the server stands outside the picture and no box can be nearest the ball.
- `serving_side.py`: Which end a rally was served from, read off the ball alone.
- `rally_sides.py`: Which side of the net each rally's own team is on, from where the people named on either team stand as it starts, and from that, which team someone not on either yet stands with.
- `net_side.py`: Which side of the net the ball's flight puts a touch on, as a second opinion on whose turn it is.
- `rally_over.py`: Tell the bounces and pick-ups after a rally from its last touches.
- `rally_outcomes.py`: Who won each rally and how, labelled by a person, with a first guess from who serves next.
- `ending_guess.py`: A first guess at how a rally ended (kill, ace, error), from who touched the ball and which side won.
- `kept_labels.py`: Labels belong to clips by their times, so they must follow a clip whose edges move, and stay in the file when no clip matches them: the clip may come back, and a person's work is never dropped without their say.

### Stats and match view

- `match_stats.py`: What the labelled touches and rally endings say about the match: each player's numbers, and the team's.
- `match_view.py`: Everything the match view shows beside the video: every rally with its result and touches, and the numbers.
- `player_stats.py`: Per-player numbers from the names alone: time on court and rallies played.
- `player_pages.py`: Players across the library: each person, found by the name they were given in each video, with their time on court, rallies, touches and serves in every game they appear in.
- `court_heat.py`: Where each player spends their time, as a heatmap of their own half of the court.
- `rally_checks.py`: What in a finished match can't be right, or rarely is, so a person can look at just those moments.

### Scoring against labels

- `benchmark.py`: Score the rally rule on every labelled video listed in a manifest, from saved ball tracks.
- `evaluate.py`: Score cutter spans against hand-labelled rallies.
- `rally_report.py`: Compare predicted clips with hand-edited clips, rally by rally.
- `court_report.py`: Score a court guess against the court a person fitted in the editor.
- `naming_replay.py`: Replays naming a recording rally by rally, to measure how often the guesses are right with only the names given
- `players_report.py`: How much naming work a player tracker leaves, measured against names a person gave box by box.
- `touch_report.py`: Score the touch guesses against a video's own hand labels: python -m vball_footage.touch_report work/review [--rallies 29-42].
- `compare_versions.py`: Compare two versions of the touch and player guesses fairly, on hand-labelled rallies.
- `leave_one_out.py`: Leave-one-video-out scoring: tune rally settings on all labelled videos but one, score on that one.

### The app itself

- `editor.py`: Local timeline editor: serves a page on localhost where spans can be trimmed by hand.
- `guide.py`: The order to work through a video in, and how far along it is, worked out from its saved files.
- `app_version.py`: Which version of the app is running, so a page opened before an update can tell (static/newer_version.js).
- `whole_file.py`: Saving a file so that nobody ever sees half of it: not a page reading it meanwhile, nor anyone after a crash.
- `weights.py`: Download the ball-tracking weights and check them against a known SHA-256 before use.
- `button_use.py`: How often each button and shortcut is used, kept in button_use.json in the library folder.
- `button_report.py`: The page at /buttons: every counted control by step, least used first.

## Check

The tests and lint in [tests/CONTEXT.md](../../tests/CONTEXT.md).
