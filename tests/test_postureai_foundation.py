"""Regression tests for the existing PostureAI feature foundation."""

import numpy as np
import pytest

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


def test_all_advanced_analyzers_handle_missing_landmarks_consistently():
    required = {"angles", "feedback", "rep_count", "stage", "is_correct", "form_score"}

    for exercise_name, analyzer_class in ADVANCED_ANALYZERS.items():
        analyzer = analyzer_class()
        result = analyzer.analyze({})

        assert required.issubset(result), exercise_name
        assert isinstance(result["angles"], dict), exercise_name
        assert isinstance(result["feedback"], list), exercise_name
        assert isinstance(result["rep_count"], int), exercise_name
        assert 0 <= result["form_score"] <= 100, exercise_name

        if exercise_name == "plank":
            assert "hold_seconds" in result



@pytest.mark.parametrize("brightness", [0, 32, 96, 160, 224, 255])
def test_pose_detector_handles_varied_lighting_without_frame_corruption(brightness):
    detector = PoseDetector(static_image_mode=True, model_complexity=0)
    try:
        frame = np.full((360, 480, 3), brightness, dtype=np.uint8)
        processed, results = detector.detect_pose(frame)
        assert processed.shape == frame.shape
        assert processed.dtype == np.uint8
        assert results is not None
        rendered = detector.draw_landmarks(processed)
        assert rendered.shape == frame.shape
    finally:
        detector.release()


def test_pose_detector_handles_nonstandard_camera_aspect_ratio():
    detector = PoseDetector(static_image_mode=True, model_complexity=0)
    try:
        frame = np.zeros((240, 640, 3), dtype=np.uint8)
        processed, results = detector.detect_pose(frame)
        assert processed.shape == (240, 640, 3)
        assert results is not None
    finally:
        detector.release()
