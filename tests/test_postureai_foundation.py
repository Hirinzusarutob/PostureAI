"""Regression tests for the existing PostureAI feature foundation."""

import numpy as np

from config import SUPPORTED_EXERCISES
from exercises.advanced_analyzers import ADVANCED_ANALYZERS
from utils.pose_detector import PoseDetector


def test_all_fifteen_exercises_are_registered():
    expected = {
        "squat", "pushup", "bicep_curl", "lunge", "shoulder_press",
        "jumping_jacks", "plank", "deadlift", "lateral_raises",
        "glute_bridge", "mountain_climbers", "calf_raises",
        "front_raises", "triceps_extension", "side_lunges",
    }
    assert set(SUPPORTED_EXERCISES) == expected
    assert len(SUPPORTED_EXERCISES) == 15


def test_advanced_analyzer_registry_covers_ten_exercises():
    assert len(ADVANCED_ANALYZERS) == 10
    assert set(ADVANCED_ANALYZERS).issubset(set(SUPPORTED_EXERCISES))


def test_pose_detector_handles_empty_camera_frame_without_crashing():
    detector = PoseDetector(static_image_mode=False, model_complexity=0)
    try:
        frame = np.zeros((240, 320, 3), dtype=np.uint8)
        processed, results = detector.detect_pose(frame)
        assert processed.shape == frame.shape
        assert results is not None
        assert detector.is_pose_detected() is False
        drawn = detector.draw_landmarks(processed)
        assert drawn.shape == frame.shape
    finally:
        detector.release()


def test_pose_detector_returns_no_landmarks_for_blank_frame():
    detector = PoseDetector(static_image_mode=False, model_complexity=0)
    try:
        frame = np.zeros((240, 320, 3), dtype=np.uint8)
        detector.detect_pose(frame)
        assert detector.get_all_landmarks() is None
        assert detector.get_landmarks_as_array() is None
    finally:
        detector.release()
