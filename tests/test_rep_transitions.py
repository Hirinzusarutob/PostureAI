"""Exercise repetition transition tests for the five original analyzers."""

import pytest

from exercises.squat_analyzer import SquatAnalyzer
from exercises.pushup_analyzer import PushupAnalyzer
from exercises.bicep_curl_analyzer import BicepCurlAnalyzer
from exercises.lunge_analyzer import LungeAnalyzer
from exercises.shoulder_press_analyzer import ShoulderPressAnalyzer


@pytest.mark.parametrize(
    ("analyzer_class", "angles", "expected"),
    [
        (SquatAnalyzer, [90, 120, 170], 1),
        (PushupAnalyzer, [80, 170], 1),
        (BicepCurlAnalyzer, [30], 1),
        (LungeAnalyzer, [100, 160], 1),
        (ShoulderPressAnalyzer, [80, 175], 1),
    ],
)
def test_original_analyzers_count_one_complete_rep_transition(
    analyzer_class, angles, expected
):
    analyzer = analyzer_class()
    for angle in angles:
        analyzer._count_reps(angle)
    assert analyzer.rep_count == expected


@pytest.mark.parametrize(
    ("analyzer_class", "active_angles"),
    [
        (SquatAnalyzer, [90, 120]),
        (PushupAnalyzer, [80]),
        (BicepCurlAnalyzer, []),
        (LungeAnalyzer, [100]),
        (ShoulderPressAnalyzer, [80]),
    ],
)
def test_original_analyzers_do_not_count_an_incomplete_rep(
    analyzer_class, active_angles
):
    analyzer = analyzer_class()
    for angle in active_angles:
        analyzer._count_reps(angle)
    assert analyzer.rep_count == 0
