"""
PostureAI - Advanced Feedback Generator

Provides:
- Exercise-specific posture feedback
- Left/right joint measurement handling
- Safe handling of missing landmarks
- Video overlay and joint-angle display
- Optional text-to-speech feedback

Compatible with the existing web_app.py and main_app.py interfaces.
"""

import cv2

from config import (
    COLOR_CORRECT,
    COLOR_INCORRECT,
    COLOR_WARNING,
    COLOR_INFO,
    COLOR_WHITE,
    COLOR_BLACK,
    EXERCISE_THRESHOLDS,
)

try:
    import pyttsx3
    TTS_AVAILABLE = True
except ImportError:
    pyttsx3 = None
    TTS_AVAILABLE = False


class FeedbackGenerator:
    """Generate exercise-specific visual and textual feedback."""

    def __init__(self, use_voice=False):
        self.use_voice = bool(use_voice and TTS_AVAILABLE)
        self.engine = None
        self.last_voice_feedback = ""

        if self.use_voice:
            try:
                self.engine = pyttsx3.init()
                self.engine.setProperty("rate", 150)
            except Exception:
                self.engine = None
                self.use_voice = False

        self.correction_messages = {
            "squat": {
                "standing": "Standing position. Start your squat.",
                "correct": "Good squat position. Keep going!",
                "not_deep_enough": "Go a little deeper while maintaining control.",
                "too_deep": "Reduce your squat depth slightly.",
                "back_not_straight": "Keep your chest lifted and back controlled.",
            },
            "pushup": {
                "correct": "Good push-up position!",
                "up_position": "Good top position. Lower with control.",
                "not_low_enough": "Lower your body a little further.",
                "hips_sagging": "Keep your body in a straighter line.",
                "hips_too_high": "Lower your hips to align your body.",
            },
            "bicep_curl": {
                "correct": "Good curl. Keep your upper arm steady.",
                "not_full_curl": "Curl your arm further upward.",
                "not_full_extend": "Extend your arm in a controlled way.",
                "swinging": "Avoid swinging your upper body.",
            },
            "lunge": {
                "correct": "Good lunge position!",
                "not_deep_enough": "Bend your knees a little further.",
                "knee_past_toe": "Check your front knee position and stance.",
                "back_not_straight": "Keep your torso upright.",
            },
            "shoulder_press": {
                "correct": "Good shoulder press!",
                "not_full_extend": "Extend your arms further overhead.",
                "bottom_position": "Press upward with control.",
                "back_arching": "Avoid excessive arching of your back.",
            },
        }

    @staticmethod
    def _available_values(angles, names):
        """Return valid numeric measurements for the requested angle names."""
        values = []

        for name in names:
            value = angles.get(name)

            if isinstance(value, (int, float)):
                if value == value and 0 <= value <= 180:
                    values.append(float(value))

        return values

    @classmethod
    def _average(cls, angles, names):
        """Average whichever valid left/right measurements are available."""
        values = cls._available_values(angles, names)

        if not values:
            return None

        return sum(values) / len(values)

    @staticmethod
    def _message(text, color):
        return (text, color)

    def get_feedback(self, exercise_type, angles, stage=None):
        """Return a list of (message, color) feedback tuples."""
        if not isinstance(angles, dict) or not angles:
            return [
                self._message(
                    "Position yourself so your joints are clearly visible.",
                    COLOR_INFO
                )
            ]

        exercise_type = str(exercise_type).lower()
        thresholds = EXERCISE_THRESHOLDS.get(exercise_type, {})
        messages = self.correction_messages.get(exercise_type, {})

        analyzers = {
            "squat": self._analyze_squat,
            "pushup": self._analyze_pushup,
            "bicep_curl": self._analyze_bicep_curl,
            "lunge": self._analyze_lunge,
            "shoulder_press": self._analyze_shoulder_press,
        }

        analyzer = analyzers.get(exercise_type)

        if analyzer is None:
            return [self._message("Unsupported exercise.", COLOR_WARNING)]

        feedback = analyzer(angles, thresholds, messages)

        if not feedback:
            feedback.append(
                self._message(
                    "Adjust your position so the required joints are visible.",
                    COLOR_INFO
                )
            )

        return feedback

    def _analyze_squat(self, angles, thresholds, messages):
        feedback = []

        knee = self._average(
            angles, ["left_knee", "right_knee"]
        )

        if knee is None:
            return [
                self._message(
                    "Keep your hips, knees and ankles visible.",
                    COLOR_INFO
                )
            ]

        standing = thresholds.get("standing_angle", 160)
        minimum = thresholds.get("knee_angle_min", 70)
        maximum = thresholds.get("knee_angle_max", 100)

        if knee > standing:
            feedback.append(
                self._message(messages["standing"], COLOR_INFO)
            )
        elif knee < minimum:
            feedback.append(
                self._message(messages["too_deep"], COLOR_WARNING)
            )
        elif knee > maximum:
            feedback.append(
                self._message(messages["not_deep_enough"], COLOR_WARNING)
            )
        else:
            feedback.append(
                self._message(messages["correct"], COLOR_CORRECT)
            )

        back = angles.get("left_back")

        if isinstance(back, (int, float)):
            if back < thresholds.get("back_angle_min", 150):
                feedback.append(
                    self._message(
                        messages["back_not_straight"],
                        COLOR_INCORRECT
                    )
                )

        return feedback

    def _analyze_pushup(self, angles, thresholds, messages):
        feedback = []

        elbow = self._average(
            angles, ["left_elbow", "right_elbow"]
        )

        body = self._average(
            angles, ["left_body", "right_body"]
        )

        if elbow is None and body is None:
            return [
                self._message(
                    "Move into a side-facing position with your arms visible.",
                    COLOR_INFO
                )
            ]

        if body is not None:
            if body < 150:
                feedback.append(
                    self._message(
                        messages["hips_too_high"],
                        COLOR_WARNING
                    )
                )
            elif body < thresholds.get("body_angle_min", 160):
                feedback.append(
                    self._message(
                        messages["hips_sagging"],
                        COLOR_INCORRECT
                    )
                )

        if elbow is not None:
            if elbow > thresholds.get("elbow_angle_up", 160):
                feedback.append(
                    self._message(
                        messages["up_position"],
                        COLOR_INFO
                    )
                )
            elif elbow < thresholds.get("elbow_angle_down", 90) - 10:
                feedback.append(
                    self._message(
                        messages["correct"],
                        COLOR_CORRECT
                    )
                )
            else:
                feedback.append(
                    self._message(
                        messages["not_low_enough"],
                        COLOR_WARNING
                    )
                )

        return feedback

    def _analyze_bicep_curl(self, angles, thresholds, messages):
        feedback = []

        elbows = self._available_values(
            angles, ["left_elbow", "right_elbow"]
        )

        shoulders = self._available_values(
            angles, ["left_shoulder", "right_shoulder"]
        )

        if not elbows:
            return [
                self._message(
                    "Keep at least one shoulder, elbow and wrist visible.",
                    COLOR_INFO
                )
            ]

        upper_limit = thresholds.get("elbow_angle_up", 40)
        lower_limit = thresholds.get("elbow_angle_down", 160)

        elbow = sum(elbows) / len(elbows)

        if elbow < upper_limit:
            feedback.append(
                self._message(
                    messages["correct"],
                    COLOR_CORRECT
                )
            )
        elif elbow > lower_limit:
            feedback.append(
                self._message(
                    messages["not_full_extend"],
                    COLOR_INFO
                )
            )
        else:
            feedback.append(
                self._message(
                    messages["not_full_curl"],
                    COLOR_WARNING
                )
            )

        if shoulders:
            shoulder_movement = sum(shoulders) / len(shoulders)

            if shoulder_movement > 40:
                feedback.append(
                    self._message(
                        messages["swinging"],
                        COLOR_INCORRECT
                    )
                )

        return feedback

    def _analyze_lunge(self, angles, thresholds, messages):
        feedback = []

        knees = self._available_values(
            angles, ["left_knee", "right_knee"]
        )

        if not knees:
            return [
                self._message(
                    "Keep both legs visible to the camera.",
                    COLOR_INFO
                )
            ]

        knee = min(knees)

        if knee < 70:
            feedback.append(
                self._message(
                    messages["knee_past_toe"],
                    COLOR_WARNING
                )
            )
        elif knee > 120:
            feedback.append(
                self._message(
                    messages["not_deep_enough"],
                    COLOR_WARNING
                )
            )
        else:
            feedback.append(
                self._message(
                    messages["correct"],
                    COLOR_CORRECT
                )
            )

        return feedback

    def _analyze_shoulder_press(self, angles, thresholds, messages):
        feedback = []

        elbows = self._available_values(
            angles, ["left_elbow", "right_elbow"]
        )

        if not elbows:
            return [
                self._message(
                    "Keep at least one arm visible.",
                    COLOR_INFO
                )
            ]

        elbow = sum(elbows) / len(elbows)

        if elbow > thresholds.get("elbow_angle_up", 170):
            feedback.append(
                self._message(
                    "Arms fully extended!",
                    COLOR_CORRECT
                )
            )
        elif elbow < thresholds.get("elbow_angle_down", 90):
            feedback.append(
                self._message(
                    messages["bottom_position"],
                    COLOR_INFO
                )
            )
        else:
            feedback.append(
                self._message(
                    messages["not_full_extend"],
                    COLOR_WARNING
                )
            )

        return feedback

    def draw_feedback_on_frame(
        self,
        frame,
        feedback_list,
        rep_count=0,
        exercise_name="",
        stage=""
    ):
        """Draw the exercise HUD and feedback panel safely."""
        if frame is None:
            return frame

        h, w = frame.shape[:2]

        if h < 1 or w < 1:
            return frame

        overlay = frame.copy()

        header_height = min(100, h)
        cv2.rectangle(
            overlay,
            (0, 0),
            (w - 1, header_height - 1),
            COLOR_BLACK,
            -1
        )

        cv2.addWeighted(overlay, 0.72, frame, 0.28, 0, frame)

        font = cv2.FONT_HERSHEY_SIMPLEX

        cv2.putText(
            frame,
            f"Exercise: {str(exercise_name).upper()[:35]}",
            (10, min(30, h - 1)),
            font,
            0.7,
            COLOR_WHITE,
            2
        )

        cv2.putText(
            frame,
            f"Reps: {int(rep_count)}",
            (10, min(67, h - 1)),
            font,
            0.85,
            COLOR_INFO,
            2
        )

        if stage:
            cv2.putText(
                frame,
                f"Stage: {str(stage).upper()[:20]}",
                (200, min(67, h - 1)),
                font,
                0.65,
                COLOR_CORRECT if str(stage).lower() == "up"
                else COLOR_WARNING,
                2
            )

        if not feedback_list:
            return frame

        panel_width = min(440, max(180, w - 20))
        panel_x = max(10, w - panel_width - 10)
        panel_y = min(120, max(105, h // 5))

        visible_feedback = list(feedback_list)[:5]
        line_height = 32
        panel_height = 18 + line_height * len(visible_feedback)

        panel_bottom = min(h - 5, panel_y + panel_height)

        panel = frame.copy()

        cv2.rectangle(
            panel,
            (panel_x, panel_y),
            (panel_x + panel_width, panel_bottom),
            COLOR_BLACK,
            -1
        )

        cv2.addWeighted(panel, 0.72, frame, 0.28, 0, frame)

        for index, item in enumerate(visible_feedback):
            try:
                message, color = item
            except (TypeError, ValueError):
                continue

            y = panel_y + 27 + index * line_height

            if y >= h - 5:
                break

            cv2.putText(
                frame,
                str(message)[:52],
                (panel_x + 10, y),
                font,
                0.48,
                color,
                1,
                cv2.LINE_AA
            )

        return frame

    def draw_angles_on_frame(
        self,
        frame,
        angles,
        landmarks,
        frame_shape
    ):
        """Draw available joint angles next to their landmarks."""
        if frame is None or not isinstance(landmarks, dict):
            return frame

        if not isinstance(angles, dict):
            return frame

        h, w = frame_shape[:2]

        angle_positions = {
            "left_knee": 25,
            "right_knee": 26,
            "left_hip": 23,
            "right_hip": 24,
            "left_elbow": 13,
            "right_elbow": 14,
            "left_shoulder": 11,
            "right_shoulder": 12,
            "left_back": 11,
            "left_body": 23,
            "right_body": 24,
        }

        for angle_name, angle_value in angles.items():
            landmark_id = angle_positions.get(angle_name)

            if landmark_id is None or landmark_id not in landmarks:
                continue

            if not isinstance(angle_value, (int, float)):
                continue

            try:
                landmark = landmarks[landmark_id]

                x_value = float(landmark[0])
                y_value = float(landmark[1])

                if 0 <= x_value <= 1 and 0 <= y_value <= 1:
                    x = int(x_value * w)
                    y = int(y_value * h)
                else:
                    x = int(x_value)
                    y = int(y_value)

                x = max(5, min(w - 50, x))
                y = max(20, min(h - 5, y))

                cv2.putText(
                    frame,
                    f"{int(angle_value)} deg",
                    (x - 25, y - 12),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.45,
                    COLOR_WHITE,
                    2,
                    cv2.LINE_AA
                )

            except (TypeError, ValueError, IndexError):
                continue

        return frame

    def speak_feedback(self, message):
        """Speak feedback when voice output is enabled."""
        if not self.use_voice or self.engine is None:
            return

        message = str(message).strip()

        if not message or message == self.last_voice_feedback:
            return

        self.last_voice_feedback = message

        try:
            self.engine.say(message)
            self.engine.runAndWait()
        except Exception:
            pass

    def release(self):
        """Stop and release the optional speech engine."""
        if self.engine is not None:
            try:
                self.engine.stop()
            except Exception:
                pass

            self.engine = None
