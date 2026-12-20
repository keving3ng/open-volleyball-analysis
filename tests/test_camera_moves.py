import numpy as np

from vball_footage.camera_moves import WINDOW_FRAMES, change_scores, moves_from_scores


def test_a_shifted_scene_is_found_as_one_move_and_a_steady_one_is_not() -> None:
    rng = np.random.default_rng(0)
    scene = rng.uniform(0, 255, size=(40, 60)).astype(np.float32)
    count = 12 * WINDOW_FRAMES  # long enough that most moments are far from the knock
    frames = [scene + rng.normal(0, 2, scene.shape).astype(np.float32) for _ in range(count)]
    steady_times = [2.0 * index for index in range(count)]
    assert moves_from_scores(steady_times, change_scores(np.stack(frames))) == []
    knocked = [np.roll(frame, 7, axis=1) if index >= count // 2 else frame for index, frame in enumerate(frames)]
    moves = moves_from_scores(steady_times, change_scores(np.stack(knocked)))
    assert len(moves) == 1
    assert moves[0][0] <= steady_times[count // 2] <= moves[0][1]
