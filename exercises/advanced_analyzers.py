"""
PostureAI - Advanced Exercise Analyzers
Ten additional rule-based MediaPipe pose analyzers.

Landmark input:
    {landmark_id: (x, y, z, visibility)}

All analyzers return the same core structure expected by web_app.py:
    angles, feedback, rep_count, stage, is_correct, form_score

Plank additionally returns hold_seconds.
These are rule-based pose analyzers, not trained ML classifiers.
"""

import math
import time


GREEN = (0, 255, 0)
RED = (0, 0, 255)
ORANGE = (0, 165, 255)


class BaseAdvancedAnalyzer:
    """Shared landmark, angle, feedback and repetition utilities."""

    exercise_name = "Exercise"

    def __init__(self, min_visibility=0.45):
        self.min_visibility = min_visibility
        self.rep_count = 0
        self.stage = "ready"
        self.feedback = []
        self.angles = {}
        self.form_score = 100
        self._last_rep_time = 0.0
        self._min_rep_interval = 0.22
        self._phase_since = None

    def reset(self):
        self.rep_count = 0
        self.stage = "ready"
        self.feedback = []
        self.angles = {}
        self.form_score = 100
        self._last_rep_time = 0.0
        self._phase_since = None
        self._reset_extra()

    def _reset_extra(self):
        pass

    def point(self, landmarks, landmark_id):
        """Return normalized x, y, z, visibility or None."""
        if not landmarks or landmark_id not in landmarks:
            return None

        value = landmarks[landmark_id]

        try:
            x, y, z, visibility = value[:4]
            result = (float(x), float(y), float(z), float(visibility))
        except (TypeError, ValueError, IndexError):
            return None

        if not all(math.isfinite(v) for v in result):
            return None

        if result[3] < self.min_visibility:
            return None

        return result

    def xy(self, landmarks, landmark_id):
        point = self.point(landmarks, landmark_id)
        return (point[0], point[1]) if point else None

    @staticmethod
    def angle(a, b, c):
        """Calculate the 2D joint angle at point b."""
        if not a or not b or not c:
            return None

        ab = (a[0] - b[0], a[1] - b[1])
        cb = (c[0] - b[0], c[1] - b[1])

        dot = ab[0] * cb[0] + ab[1] * cb[1]
        mag_ab = math.hypot(*ab)
        mag_cb = math.hypot(*cb)

        if mag_ab < 1e-8 or mag_cb < 1e-8:
            return None

        cosine = max(-1.0, min(1.0, dot / (mag_ab * mag_cb)))
        return math.degrees(math.acos(cosine))

    def joint_angle(self, landmarks, a, b, c):
        return self.angle(
            self.xy(landmarks, a),
            self.xy(landmarks, b),
            self.xy(landmarks, c)
        )

    def average_available(self, values):
        valid = [v for v in values if v is not None]
        return sum(valid) / len(valid) if valid else None

    def add_feedback(self, message, color=GREEN):
        self.feedback.append((message, color))

    def _rep_cycle(self, active_condition, completion_condition):
        """Count a complete movement only after stable start and finish positions."""
        now = time.monotonic()
        stable_seconds = 0.06

        if self.stage == "ready":
            if active_condition:
                if self._phase_since is None:
                    self._phase_since = now
                elif now - self._phase_since >= stable_seconds:
                    self.stage = "active"
                    self._phase_since = None
            else:
                self._phase_since = None

        elif self.stage == "active":
            if completion_condition:
                if self._phase_since is None:
                    self._phase_since = now
                elif (
                    now - self._phase_since >= stable_seconds
                    and now - self._last_rep_time >= self._min_rep_interval
                ):
                    self.rep_count += 1
                    self.stage = "ready"
                    self._last_rep_time = now
                    self._phase_since = None
            else:
                self._phase_since = None

    def _result(self, angles=None, form_score=100, extra=None):
        self.angles = angles or {}
        self.form_score = max(0, min(100, int(round(form_score))))

        result = {
            "angles": self.angles,
            "feedback": self.feedback,
            "rep_count": self.rep_count,
            "stage": self.stage,
            "is_correct": self.form_score >= 70,
            "form_score": self.form_score,
        }

        if extra:
            result.update(extra)

        return result

    def _missing_pose(self):
        # Never complete a rep across a period where the body was not tracked.
        self._phase_since = None
        self.stage = "ready"
        self.feedback = [
            ("Move into camera view so your body landmarks are visible.", ORANGE)
        ]
        return self._result({}, 0)


class JumpingJackAnalyzer(BaseAdvancedAnalyzer):
    exercise_name = "Jumping Jacks"

    def analyze(self, landmarks):
        self.feedback = []

        left_wrist = self.xy(landmarks, 15)
        right_wrist = self.xy(landmarks, 16)
        left_shoulder = self.xy(landmarks, 11)
        right_shoulder = self.xy(landmarks, 12)
        left_ankle = self.xy(landmarks, 27)
        right_ankle = self.xy(landmarks, 28)

        required = [
            left_wrist, right_wrist, left_shoulder,
            right_shoulder, left_ankle, right_ankle
        ]

        if any(p is None for p in required):
            return self._missing_pose()

        wrists_high = (
            left_wrist[1] < left_shoulder[1]
            and right_wrist[1] < right_shoulder[1]
        )

        shoulder_width = max(
            abs(left_shoulder[0] - right_shoulder[0]), 0.05
        )
        ankle_width = abs(left_ankle[0] - right_ankle[0])
        feet_spread = ankle_width > shoulder_width * 1.35

        wrists_low = (
            left_wrist[1] > left_shoulder[1]
            and right_wrist[1] > right_shoulder[1]
        )
        feet_together = ankle_width < shoulder_width * 1.15

        self._rep_cycle(
            wrists_high and feet_spread,
            wrists_low and feet_together
        )

        if not wrists_high and not wrists_low:
            self.add_feedback("Raise or lower both arms through a full range.", ORANGE)
        elif wrists_high and not feet_spread:
            self.add_feedback("Jump your feet wider apart.", ORANGE)
        else:
            self.add_feedback("Keep a steady jumping-jack rhythm.", GREEN)

        return self._result(
            {"ankle_width_ratio": round(ankle_width / shoulder_width, 2)}
        )


class PlankAnalyzer(BaseAdvancedAnalyzer):
    exercise_name = "Plank"

    def __init__(self, min_visibility=0.45):
        super().__init__(min_visibility)
        self._hold_started = None
        self._hold_seconds = 0.0
        self._valid_frame_count = 0

    def _reset_extra(self):
        self._hold_started = None
        self._hold_seconds = 0.0
        self._valid_frame_count = 0

    def analyze(self, landmarks):
        self.feedback = []

        shoulder_hip_ankle = self.joint_angle(
            landmarks, 11, 23, 27
        )
        right_side = self.joint_angle(
            landmarks, 12, 24, 28
        )

        body_angle = self.average_available([
            shoulder_hip_ankle, right_side
        ])

        if body_angle is None:
            self._hold_started = None
            self.stage = "waiting"
            self.add_feedback("Show your shoulder, hip and ankle to the camera.", ORANGE)
            return self._result(
                {"body_alignment": 0},
                0,
                {"hold_seconds": round(self._hold_seconds, 1)}
            )

        valid = body_angle >= 155

        if valid:
            if self._hold_started is None:
                self._hold_started = time.monotonic()
                self.stage = "holding"

            self._valid_frame_count += 1
            self._hold_seconds = time.monotonic() - self._hold_started
            self.add_feedback("Good plank alignment. Keep breathing steadily.", GREEN)
            score = min(100, 70 + (body_angle - 155) * 2)
        else:
            self._hold_started = None
            self.stage = "adjust"
            self.add_feedback("Align your shoulders, hips and ankles in a straight line.", RED)
            score = max(0, 100 - abs(170 - body_angle) * 3)

        return self._result(
            {"body_alignment": round(body_angle, 1)},
            score,
            {"hold_seconds": round(self._hold_seconds, 1)}
        )


class DeadliftAnalyzer(BaseAdvancedAnalyzer):
    exercise_name = "Deadlift"

    def analyze(self, landmarks):
        self.feedback = []

        left_hip = self.joint_angle(landmarks, 11, 23, 25)
        right_hip = self.joint_angle(landmarks, 12, 24, 26)
        hip_angle = self.average_available([left_hip, right_hip])

        left_knee = self.joint_angle(landmarks, 23, 25, 27)
        right_knee = self.joint_angle(landmarks, 24, 26, 28)
        knee_angle = self.average_available([left_knee, right_knee])

        if hip_angle is None:
            return self._missing_pose()

        # Allow natural variation in camera angle and individual range of motion.
        hinged = hip_angle < 130
        standing = hip_angle > 145

        self._rep_cycle(hinged, standing)

        if knee_angle is not None and knee_angle < 100:
            self.add_feedback("Avoid turning the deadlift into a deep squat.", ORANGE)
            score = 65
        elif hinged:
            self.add_feedback("Push your hips back and keep your spine neutral.", GREEN)
            score = 90
        elif standing:
            self.add_feedback("Stand tall without leaning backward.", GREEN)
            score = 95
        else:
            self.add_feedback("Hinge at the hips, then return to standing.", ORANGE)
            score = 80

        return self._result({
            "hip_hinge": round(hip_angle, 1),
            "knee_angle": round(knee_angle, 1) if knee_angle is not None else 0
        }, score)


class LateralRaiseAnalyzer(BaseAdvancedAnalyzer):
    exercise_name = "Lateral Raises"

    def analyze(self, landmarks):
        self.feedback = []

        left = self.joint_angle(landmarks, 23, 11, 13)
        right = self.joint_angle(landmarks, 24, 12, 14)
        arm_angle = self.average_available([left, right])

        if arm_angle is None:
            return self._missing_pose()

        raised = arm_angle > 55
        lowered = arm_angle < 40

        self._rep_cycle(raised, lowered)

        symmetry = abs(left - right) if left is not None and right is not None else 0

        if symmetry > 25:
            self.add_feedback("Raise both arms evenly.", ORANGE)
            score = 65
        elif raised:
            self.add_feedback("Control the movement and avoid shrugging.", GREEN)
            score = 95
        elif lowered:
            self.add_feedback("Good. Raise your arms out to the sides.", GREEN)
            score = 95
        else:
            self.add_feedback("Lift your arms smoothly to shoulder height.", ORANGE)
            score = 80

        return self._result({
            "left_arm_angle": round(left, 1) if left is not None else 0,
            "right_arm_angle": round(right, 1) if right is not None else 0,
            "arm_symmetry": round(symmetry, 1)
        }, score)


class GluteBridgeAnalyzer(BaseAdvancedAnalyzer):
    exercise_name = "Glute Bridge"

    def analyze(self, landmarks):
        self.feedback = []

        left = self.joint_angle(landmarks, 11, 23, 25)
        right = self.joint_angle(landmarks, 12, 24, 26)
        hip_angle = self.average_available([left, right])

        if hip_angle is None:
            return self._missing_pose()

        raised = hip_angle > 145
        lowered = hip_angle < 130

        self._rep_cycle(raised, lowered)

        if raised:
            self.add_feedback("Squeeze your glutes without over-arching your back.", GREEN)
            score = 95
        elif lowered:
            self.add_feedback("Drive through your heels to lift your hips.", GREEN)
            score = 95
        else:
            self.add_feedback("Lift your hips until your shoulders, hips and knees align.", ORANGE)
            score = 80

        return self._result({"hip_extension": round(hip_angle, 1)}, score)


class MountainClimberAnalyzer(BaseAdvancedAnalyzer):
    exercise_name = "Mountain Climbers"

    def __init__(self, min_visibility=0.45):
        super().__init__(min_visibility)
        self._last_drive_side = None
        self._neutral_since = None

    def _reset_extra(self):
        self._last_drive_side = None
        self._neutral_since = None

    def analyze(self, landmarks):
        self.feedback = []

        left_hip = self.xy(landmarks, 23)
        right_hip = self.xy(landmarks, 24)
        left_knee = self.xy(landmarks, 25)
        right_knee = self.xy(landmarks, 26)
        left_shoulder = self.xy(landmarks, 11)
        right_shoulder = self.xy(landmarks, 12)

        if any(p is None for p in [
            left_hip, right_hip, left_knee, right_knee,
            left_shoulder, right_shoulder
        ]):
            return self._missing_pose()

        # A modest normalized displacement works better across camera distances.
        left_drive = left_knee[1] < left_hip[1] - 0.03
        right_drive = right_knee[1] < right_hip[1] - 0.03

        side = None
        if left_drive and not right_drive:
            side = "left"
        elif right_drive and not left_drive:
            side = "right"

        now = time.monotonic()
        if side:
            self._neutral_since = None
            if side != self._last_drive_side and now - self._last_rep_time >= self._min_rep_interval:
                self.rep_count += 1
                self._last_rep_time = now
                self._last_drive_side = side
                self.stage = "knee_drive"
        else:
            self.stage = "plank_position"
            if self._neutral_since is None:
                self._neutral_since = now
            elif now - self._neutral_since >= 0.12:
                # Re-arm after the knee returns to the plank position. This
                # also allows repeated drives on the same side to be counted.
                self._last_drive_side = None

        self.add_feedback(
            "Keep your shoulders over your wrists and alternate your knees.",
            GREEN if side else ORANGE
        )

        return self._result({"left_knee_drive": int(left_drive),
                             "right_knee_drive": int(right_drive)}, 90 if side else 80)


class CalfRaiseAnalyzer(BaseAdvancedAnalyzer):
    exercise_name = "Calf Raises"

    def analyze(self, landmarks):
        self.feedback = []

        left_heel = self.xy(landmarks, 29)
        right_heel = self.xy(landmarks, 30)
        left_toe = self.xy(landmarks, 31)
        right_toe = self.xy(landmarks, 32)

        if any(p is None for p in [
            left_heel, right_heel, left_toe, right_toe
        ]):
            return self._missing_pose()

        # Compare heel height with the toe (which stays near the floor),
        # normalized by foot length. The ankle and heel move together.
        left_length = math.dist(left_heel, left_toe)
        right_length = math.dist(right_heel, right_toe)
        if left_length < 1e-4 or right_length < 1e-4:
            return self._missing_pose()

        left_lift_ratio = (left_toe[1] - left_heel[1]) / left_length
        right_lift_ratio = (right_toe[1] - right_heel[1]) / right_length
        heel_lift = self.average_available([left_lift_ratio, right_lift_ratio])

        raised = heel_lift > 0.16
        lowered = heel_lift < 0.08

        self._rep_cycle(raised, lowered)

        if raised:
            self.add_feedback("Rise onto the balls of your feet.", GREEN)
            score = 95
        elif lowered:
            self.add_feedback("Lower your heels with control.", GREEN)
            score = 95
        else:
            self.add_feedback("Use a full, controlled range of motion.", ORANGE)
            score = 80

        return self._result({
            "heel_lift_ratio": round(heel_lift, 3),
            "left_heel_lift_ratio": round(left_lift_ratio, 3),
            "right_heel_lift_ratio": round(right_lift_ratio, 3)
        }, score)


class FrontRaiseAnalyzer(BaseAdvancedAnalyzer):
    exercise_name = "Front Raises"

    def analyze(self, landmarks):
        self.feedback = []

        left = self.joint_angle(landmarks, 23, 11, 13)
        right = self.joint_angle(landmarks, 24, 12, 14)
        arm_angle = self.average_available([left, right])

        left_wrist = self.xy(landmarks, 15)
        right_wrist = self.xy(landmarks, 16)
        left_shoulder = self.xy(landmarks, 11)
        right_shoulder = self.xy(landmarks, 12)

        if arm_angle is None or any(p is None for p in [
            left_wrist, right_wrist, left_shoulder, right_shoulder
        ]):
            return self._missing_pose()

        # In a front-facing view, front raises keep wrists near their
        # shoulder columns; lateral raises move the wrists outward.
        shoulder_width = max(
            abs(left_shoulder[0] - right_shoulder[0]), 0.05
        )
        left_offset = abs(left_wrist[0] - left_shoulder[0])
        right_offset = abs(right_wrist[0] - right_shoulder[0])
        wrists_near_shoulder_line = (
            left_offset < shoulder_width * 0.55
            and right_offset < shoulder_width * 0.55
        )
        wrists_at_top = (
            left_wrist[1] < left_shoulder[1] + 0.04
            and right_wrist[1] < right_shoulder[1] + 0.04
        )
        wrists_at_bottom = (
            left_wrist[1] > left_shoulder[1] + 0.10
            and right_wrist[1] > right_shoulder[1] + 0.10
        )
        wrists_raised = wrists_at_top and wrists_near_shoulder_line
        wrists_lowered = wrists_at_bottom

        self._rep_cycle(wrists_raised, wrists_lowered)

        if wrists_raised:
            self.add_feedback("Raise in front without swinging your torso.", GREEN)
            score = 95
        elif wrists_lowered:
            self.add_feedback("Lower both arms slowly and with control.", GREEN)
            score = 95
        else:
            self.add_feedback("Keep both arms moving together.", ORANGE)
            score = 80

        return self._result({
            "arm_angle": round(arm_angle, 1),
            "left_wrist_offset": round(left_offset, 3),
            "right_wrist_offset": round(right_offset, 3),
            "front_raise_position": int(wrists_raised)
        }, score)


class TricepsExtensionAnalyzer(BaseAdvancedAnalyzer):
    exercise_name = "Triceps Extension"

    def analyze(self, landmarks):
        self.feedback = []

        left = self.joint_angle(landmarks, 11, 13, 15)
        right = self.joint_angle(landmarks, 12, 14, 16)
        elbow_angle = self.average_available([left, right])

        if elbow_angle is None:
            return self._missing_pose()

        extended = elbow_angle > 140
        flexed = elbow_angle < 120

        self._rep_cycle(flexed, extended)

        symmetry = abs(left - right) if left is not None and right is not None else 0

        if symmetry > 30:
            self.add_feedback("Keep both elbows moving evenly.", ORANGE)
            score = 65
        elif extended:
            self.add_feedback("Extend your elbows without locking forcefully.", GREEN)
            score = 95
        elif flexed:
            self.add_feedback("Bend your elbows under control.", GREEN)
            score = 95
        else:
            self.add_feedback("Complete the controlled elbow movement.", ORANGE)
            score = 80

        return self._result({
            "left_elbow": round(left, 1) if left is not None else 0,
            "right_elbow": round(right, 1) if right is not None else 0
        }, score)


class SideLungeAnalyzer(BaseAdvancedAnalyzer):
    exercise_name = "Side Lunges"

    def analyze(self, landmarks):
        self.feedback = []

        left = self.joint_angle(landmarks, 23, 25, 27)
        right = self.joint_angle(landmarks, 24, 26, 28)

        if left is None and right is None:
            return self._missing_pose()

        knee_angle = min(v for v in [left, right] if v is not None)
        bent = knee_angle < 135
        straight = knee_angle > 145

        self._rep_cycle(bent, straight)

        if bent:
            self.add_feedback("Keep the bent knee tracking in line with your toes.", GREEN)
            score = 90
        elif straight:
            self.add_feedback("Return to a tall, balanced stance.", GREEN)
            score = 95
        else:
            self.add_feedback("Shift your hips sideways and bend one knee.", ORANGE)
            score = 80

        return self._result({
            "left_knee": round(left, 1) if left is not None else 0,
            "right_knee": round(right, 1) if right is not None else 0
        }, score)


# Public registry for the ten additional analyzers.
ADVANCED_ANALYZERS = {
    "jumping_jacks": JumpingJackAnalyzer,
    "plank": PlankAnalyzer,
    "deadlift": DeadliftAnalyzer,
    "lateral_raises": LateralRaiseAnalyzer,
    "glute_bridge": GluteBridgeAnalyzer,
    "mountain_climbers": MountainClimberAnalyzer,
    "calf_raises": CalfRaiseAnalyzer,
    "front_raises": FrontRaiseAnalyzer,
    "triceps_extension": TricepsExtensionAnalyzer,
    "side_lunges": SideLungeAnalyzer,
}
