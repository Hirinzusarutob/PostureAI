"""Exercise repetition transition tests for all five original analyzers."""

import pytest

from exercises import (
    squat_analyzer, pushup_analyzer, bicep_curl_analyzer,
    lunge_analyzer, shoulder_press_analyzer
)


@pytest.mark.parametrize(
    ("module", "analyzer_name", "frames"),
    [
        (squat_analyzer, "SquatAnalyzer", [
            {"left_knee": 90, "right_knee": 90, "left_back": 180},
            {"left_knee": 120, "right_knee": 120, "left_back": 180},
            {"left_knee": 170, "right_knee": 170, "left_back": 180},
        ]),
        (pushup_analyzer, "PushupAnalyzer", [
            {"left_elbow": 80, "right_elbow": 80, "left_body": 170, "right_body": 170},
            {"left_elbow": 170, "right_elbow": 170, "left_body": 170, "right_body": 170},
        ]),
        (bicep_curl_analyzer, "BicepCurlAnalyzer", [
            {"left_elbow": 30, "left_shoulder": 0},
            {"left_elbow": 170, "left_shoulder": 0},
        ]),
        (lunge_analyzer, "LungeAnalyzer", [
            {"left_knee": 100, "right_knee": 100, "left_hip": 170},
            {"left_knee": 160, "right_knee": 160, "left_hip": 170},
        ]),
        (shoulder_press_analyzer, "ShoulderPressAnalyzer", [
            {"left_elbow": 80, "right_elbow": 80, "left_shoulder": 0, "right_shoulder": 0},
            {"left_elbow": 175, "right_elbow": 175, "left_shoulder": 0, "right_shoulder": 0},
        ]),
    ],
)
def test_original_analyzers_count_one_complete_rep_transition(
    monkeypatch, module, analyzer_name, frames
):
    analyzer_class = getattr(module, analyzer_name)
    analyzer = analyzer_class()
    frame_iterator = iter(frames)
    monkeypatch.setattr(
        module, "get_exercise_angles",
        lambda landmarks, exercise: next(frame_iterator)
    )

    result = None
    for _ in frames:
        result = analyzer.analyze({})

    assert result["rep_count"] == 1


def test_bicep_curl_does_not_count_until_arm_returns_down(monkeypatch):
    analyzer = bicep_curl_analyzer.BicepCurlAnalyzer()
    monkeypatch.setattr(
        bicep_curl_analyzer, "get_exercise_angles",
        lambda landmarks, exercise: {"left_elbow": 30, "left_shoulder": 0}
    )
    result = analyzer.analyze({})
    assert result["rep_count"] == 0
    assert result["stage"] == "up"
