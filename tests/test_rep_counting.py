"""Regression tests for FITMITRA's complete-cycle repetition counters.

These tests use deterministic synthetic pose landmarks. They verify state-machine
behavior and response contracts; they do not replace real-camera validation.
"""
import unittest

from config import SUPPORTED_EXERCISES
from exercises.squat_analyzer import SquatAnalyzer
from exercises.pushup_analyzer import PushupAnalyzer
from exercises.bicep_curl_analyzer import BicepCurlAnalyzer
from exercises.lunge_analyzer import LungeAnalyzer
from exercises.shoulder_press_analyzer import ShoulderPressAnalyzer
from exercises.advanced_analyzers import ADVANCED_ANALYZERS


def pose_with_elbow_angle(angle_degrees, side="left"):
    """Create shoulder/elbow/wrist landmarks with a predictable elbow angle."""
    import math

    landmarks = {}
    if side == "left":
        shoulder_id, elbow_id, wrist_id = 11, 13, 15
        shoulder_x, elbow_x, direction = 0.35, 0.35, 1
        hip_id = 23
    else:
        shoulder_id, elbow_id, wrist_id = 12, 14, 16
        shoulder_x, elbow_x, direction = 0.65, 0.65, -1
        hip_id = 24

    shoulder = (shoulder_x, 0.25, 0.0, 0.99)
    elbow = (elbow_x, 0.45, 0.0, 0.99)
    hip = (shoulder_x, 0.75, 0.0, 0.99)
    length = 0.20
    radians = math.radians(angle_degrees)
    wrist = (
        elbow_x + direction * math.sin(radians) * length,
        0.45 - math.cos(radians) * length,
        0.0,
        0.99,
    )
    landmarks[shoulder_id] = shoulder
    landmarks[elbow_id] = elbow
    landmarks[wrist_id] = wrist
    landmarks[hip_id] = hip
    return landmarks


def bilateral_elbow_pose(left_angle, right_angle):
    pose = {}
    pose.update(pose_with_elbow_angle(left_angle, "left"))
    pose.update(pose_with_elbow_angle(right_angle, "right"))
    return pose


class RepCountingRegressionTests(unittest.TestCase):
    def test_supported_exercises_have_registered_analyzers(self):
        standard = {
            "squat": SquatAnalyzer,
            "pushup": PushupAnalyzer,
            "bicep_curl": BicepCurlAnalyzer,
            "lunge": LungeAnalyzer,
            "shoulder_press": ShoulderPressAnalyzer,
        }
        registered = set(standard) | set(ADVANCED_ANALYZERS)
        self.assertEqual(set(SUPPORTED_EXERCISES), registered)
        self.assertEqual(len(registered), 15)

    def test_bicep_curl_waits_for_the_flexed_arm_to_return(self):
        analyzer = BicepCurlAnalyzer()

        # One arm staying extended must not complete the other arm's curl.
        analyzer.analyze(bilateral_elbow_pose(100, 155))
        self.assertEqual(analyzer.rep_count, 0)

        analyzer.analyze(bilateral_elbow_pose(100, 100))
        self.assertEqual(analyzer.rep_count, 0)

        analyzer.analyze(bilateral_elbow_pose(155, 155))
        self.assertEqual(analyzer.rep_count, 1)

    def test_shoulder_press_requires_a_complete_bilateral_cycle(self):
        analyzer = ShoulderPressAnalyzer()

        analyzer.analyze(bilateral_elbow_pose(100, 100))
        analyzer.analyze(bilateral_elbow_pose(155, 100))
        self.assertEqual(analyzer.rep_count, 0)

        analyzer.analyze(bilateral_elbow_pose(155, 155))
        self.assertEqual(analyzer.rep_count, 0)

        analyzer.analyze(bilateral_elbow_pose(100, 155))
        self.assertEqual(analyzer.rep_count, 0)

        analyzer.analyze(bilateral_elbow_pose(100, 100))
        self.assertEqual(analyzer.rep_count, 1)


if __name__ == "__main__":
    unittest.main()
