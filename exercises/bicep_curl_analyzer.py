"""Bicep curl analyzer with complete-cycle repetition counting."""
import time
from utils.angle_calculator import AngleCalculator, get_exercise_angles
from config import EXERCISE_THRESHOLDS


class BicepCurlAnalyzer:
    """Count one curl after flexing the elbow and returning to extension."""

    def __init__(self):
        self.angle_calc = AngleCalculator()
        self.thresholds = EXERCISE_THRESHOLDS['bicep_curl']
        self.rep_count = 0
        self.stage = "down"
        self._last_rep_time = 0.0

    def analyze(self, landmarks):
        result = {
            'angles': {},
            'feedback': [],
            'rep_count': self.rep_count,
            'stage': self.stage,
            'is_correct': True,
            'form_score': 100
        }
        angles = get_exercise_angles(landmarks, 'bicep_curl')
        result['angles'] = angles
        visible_elbows = [
            angles[key] for key in ('left_elbow', 'right_elbow')
            if key in angles
        ]
        if not visible_elbows:
            result['feedback'].append(("Show at least one elbow clearly to the camera.", (0, 165, 255)))
            return result

        elbow_angle = sum(visible_elbows) / len(visible_elbows)
        self._count_reps(elbow_angle)
        result['rep_count'] = self.rep_count
        result['stage'] = self.stage

        form_score = 100
        shoulder_angles = [
            angles[key] for key in ('left_shoulder', 'right_shoulder')
            if key in angles
        ]
        if shoulder_angles and max(shoulder_angles) > self.thresholds.get('shoulder_movement_max', 15):
            result['feedback'].append(("Keep your upper arms steady; avoid swinging.", (0, 0, 255)))
            result['is_correct'] = False
            form_score -= 20
        elif self.stage == 'up':
            result['feedback'].append(("Good curl. Lower your arms with control.", (0, 255, 0)))
        else:
            result['feedback'].append(("Curl upward, then return to the starting position.", (0, 255, 0)))

        result['form_score'] = max(0, form_score)
        return result

    def _count_reps(self, elbow_angle):
        flexed_threshold = self.thresholds['elbow_angle_up']
        extended_threshold = self.thresholds['elbow_angle_down']
        now = time.monotonic()

        # First reach the flexed position; count only after returning to
        # extension so one complete curl equals one repetition.
        if elbow_angle <= flexed_threshold:
            self.stage = 'up'
        elif elbow_angle >= extended_threshold:
            if self.stage == 'up' and now - self._last_rep_time >= 0.20:
                self.rep_count += 1
                self._last_rep_time = now
            self.stage = 'down'

    def reset(self):
        self.rep_count = 0
        self.stage = "down"
        self._last_rep_time = 0.0
