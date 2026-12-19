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
        self._flexion_seen = False
        self._awaiting_reset = False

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
        self._count_reps(visible_elbows)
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

    def _count_reps(self, elbow_angles):
        flexed_threshold = self.thresholds['elbow_angle_up']
        extended_threshold = self.thresholds['elbow_angle_down']
        now = time.monotonic()

        # Either visible arm can trigger a curl; do not average away an
        # asymmetric movement. Wait for both visible arms to reset.
        if self._awaiting_reset:
            if all(angle >= extended_threshold for angle in elbow_angles):
                self._awaiting_reset = False
            self.stage = 'down'
            return

        if any(angle <= flexed_threshold for angle in elbow_angles):
            self._flexion_seen = True
            self.stage = 'up'

        if self._flexion_seen and any(
            angle >= extended_threshold for angle in elbow_angles
        ):
            if now - self._last_rep_time >= 0.35:
                self.rep_count += 1
                self._last_rep_time = now
            self._flexion_seen = False
            self._awaiting_reset = True
            self.stage = 'down'

    def reset(self):
        self.rep_count = 0
        self.stage = "down"
        self._last_rep_time = 0.0
        self._flexion_seen = False
        self._awaiting_reset = False
