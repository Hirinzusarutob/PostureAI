"""Exercise repetition transition tests for the five original analyzers."""

import pytest

from exercises.squat_analyzer import SquatAnalyzer
from exercises.pushup_analyzer import PushupAnalyzer
from exercises.bicep_curl_analyzer import BicepCurlAnalyzer
from exercises.lunge_analyzer import LungeAnalyzer
from exercises.shoulder_press_analyzer import ShoulderPressAnalyzer


@pytest.mark.parametrize(
    ("analyzer_class", "active_angle", "return_angle", "expected"),
    [
        (SquatAnalyzer, 90, 170, 1),
        (PushupAnalyzer, 80, 170, 1),
        (BicepCurlAnalyzer, 30, 170, 1),
        (LungeAnalyzer, 100, 160, 1),
        (ShoulderPressAnalyzer, 80, 175, 1),
    ],
)
def test_original_analyzers_count_one_complete_rep_transition(
    analyzer_class, active_angle, return_angle, expected
):
    analyzer = analyzer_class()
    analyzer._count_reps(active_angle)
    analyzer._count_reps(return_angle)
    assert analyzer.rep_count == expected


@pytest.mark.parametrize(
    ("analyzer_class", "active_angle", "return_angle"),
    [
        (SquatAnalyzer, 90, 170),
        (PushupAnalyzer, 80, 170),
        (BicepCurlAnalyzer, 30, 170),
        (LungeAnalyzer, 100, 160),
        (ShoulderPressAnalyzer, 80, 175),
    ],
)
def test_original_analyzers_do_not_count_without_return_to_start(
    analyzer_class, active_angle, return_angle
):
    analyzer = analyzer_class()
    analyzer._count_reps(active_angle)
    assert analyzer.rep_count == 0
