"""
pose_detector.py - MediaPipe Pose Detection Wrapper
Handles all pose estimation functionality
"""
import cv2
import mediapipe as mp
import numpy as np
from config import (
    MIN_DETECTION_CONFIDENCE,
    MIN_TRACKING_CONFIDENCE,
    MODEL_COMPLEXITY
)


class PoseDetector:
    """
    Wrapper class for MediaPipe Pose detection.
    Provides easy-to-use methods for detecting human pose landmarks.
    """

    def __init__(self,
                 static_image_mode=False,
                 model_complexity=MODEL_COMPLEXITY,
                 smooth_landmarks=True,
                 enable_segmentation=False,
                 min_detection_confidence=MIN_DETECTION_CONFIDENCE,
                 min_tracking_confidence=MIN_TRACKING_CONFIDENCE):
        """Initialize the PoseDetector with MediaPipe Pose."""
        self.mp_pose = mp.solutions.pose
        self.mp_holistic = mp.solutions.holistic
        self.mp_face_mesh = mp.solutions.face_mesh
        self.mp_drawing = mp.solutions.drawing_utils
        self.mp_drawing_styles = mp.solutions.drawing_styles

        # Use the dedicated Pose solution as the primary webcam detector.
        # Holistic also runs face and hand models and is substantially heavier
        # on small hosted CPU instances. The dedicated Pose model is optimized
        # for the 33 body joints required by every exercise analyzer.
        self.pose = self.mp_pose.Pose(
            static_image_mode=static_image_mode,
            model_complexity=model_complexity,
            smooth_landmarks=smooth_landmarks,
            enable_segmentation=enable_segmentation,
            min_detection_confidence=min_detection_confidence,
            min_tracking_confidence=min_tracking_confidence
        )

        self.results = None
        self.landmarks = None
        self.consecutive_pose_misses = 0
        self.last_drawn_joint_count = 0

        # Landmark name mapping for easier access
        self.landmark_names = {
            0: 'NOSE',
            1: 'LEFT_EYE_INNER', 2: 'LEFT_EYE', 3: 'LEFT_EYE_OUTER',
            4: 'RIGHT_EYE_INNER', 5: 'RIGHT_EYE', 6: 'RIGHT_EYE_OUTER',
            7: 'LEFT_EAR', 8: 'RIGHT_EAR',
            9: 'MOUTH_LEFT', 10: 'MOUTH_RIGHT',
            11: 'LEFT_SHOULDER', 12: 'RIGHT_SHOULDER',
            13: 'LEFT_ELBOW', 14: 'RIGHT_ELBOW',
            15: 'LEFT_WRIST', 16: 'RIGHT_WRIST',
            17: 'LEFT_PINKY', 18: 'RIGHT_PINKY',
            19: 'LEFT_INDEX', 20: 'RIGHT_INDEX',
            21: 'LEFT_THUMB', 22: 'RIGHT_THUMB',
            23: 'LEFT_HIP', 24: 'RIGHT_HIP',
            25: 'LEFT_KNEE', 26: 'RIGHT_KNEE',
            27: 'LEFT_ANKLE', 28: 'RIGHT_ANKLE',
            29: 'LEFT_HEEL', 30: 'RIGHT_HEEL',
            31: 'LEFT_FOOT_INDEX', 32: 'RIGHT_FOOT_INDEX'
        }

    def detect_pose(self, frame):
        """
        Detect a real human pose from the original camera frame.

        After repeated misses, retry an enlarged, contrast-enhanced full frame.
        Coordinates stay normalized, so they remain valid on the original frame.
        """
        rgb_frame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        rgb_frame.flags.writeable = False
        primary_results = self.pose.process(rgb_frame)
        self.results = primary_results

        if getattr(primary_results, "pose_landmarks", None):
            self.consecutive_pose_misses = 0
        else:
            self.consecutive_pose_misses += 1

            # Recovery inference every second miss. Try multiple genuine
            # image views, but never manufacture landmarks.
            if self.consecutive_pose_misses % 2 == 0:
                try:
                    height, width = frame.shape[:2]
                    margin_x = int(width * 0.04)
                    margin_y = int(height * 0.04)
                    x1, y1 = margin_x, margin_y
                    x2, y2 = width - margin_x, height - margin_y

                    focused = frame[y1:y2, x1:x2]
                    focused = cv2.resize(
                        focused, (width, height), interpolation=cv2.INTER_CUBIC
                    )

                    ycrcb = cv2.cvtColor(focused, cv2.COLOR_BGR2YCrCb)
                    y_channel, cr_channel, cb_channel = cv2.split(ycrcb)
                    clahe = cv2.createCLAHE(clipLimit=2.5, tileGridSize=(8, 8))
                    enhanced = cv2.cvtColor(
                        cv2.merge((clahe.apply(y_channel), cr_channel, cb_channel)),
                        cv2.COLOR_YCrCb2BGR
                    )

                    # View A: enlarged, contrast-enhanced image.
                    recovery_rgb = cv2.cvtColor(enhanced, cv2.COLOR_BGR2RGB)
                    recovery_rgb.flags.writeable = False
                    recovery_results = self.pose.process(recovery_rgb)

                    # View B: mirrored image can help with unusual camera
                    # orientation. If detected, flip normalized x back.
                    if not getattr(recovery_results, "pose_landmarks", None):
                        mirrored = cv2.flip(enhanced, 1)
                        mirrored_rgb = cv2.cvtColor(mirrored, cv2.COLOR_BGR2RGB)
                        mirrored_rgb.flags.writeable = False
                        recovery_results = self.pose.process(mirrored_rgb)
                        if getattr(recovery_results, "pose_landmarks", None):
                            for lm in recovery_results.pose_landmarks.landmark:
                                lm.x = 1.0 - lm.x

                    if getattr(recovery_results, "pose_landmarks", None):
                        # Map focused-view coordinates into the original image.
                        for lm in recovery_results.pose_landmarks.landmark:
                            lm.x = (x1 + lm.x * (x2 - x1)) / width
                            lm.y = (y1 + lm.y * (y2 - y1)) / height
                        self.results = recovery_results
                        self.consecutive_pose_misses = 0
                except (cv2.error, ValueError):
                    # Preserve the primary result if any recovery step fails.
                    pass

        if getattr(self.results, "pose_landmarks", None):
            self.landmarks = self.results.pose_landmarks.landmark
        else:
            self.landmarks = None

        return frame, self.results

    def draw_landmarks(self, frame, draw_connections=True,
                       landmark_color=(0, 255, 0),
                       connection_color=(255, 255, 255)):
        """
        Draw detected landmarks on the frame.

        Args:
            frame: Image to draw on
            draw_connections: Whether to draw skeleton connections
            landmark_color: Color for landmark points
            connection_color: Color for connection lines
        """
        if not self.results:
            return frame

        # Draw the pose directly with OpenCV instead of relying on
        # MediaPipe's default 0.5 visibility threshold. The default can
        # hide many otherwise useful joints, especially on low-light
        # webcams and compressed frames.
        h, w = frame.shape[:2]
        pose_landmarks = getattr(self.results, "pose_landmarks", None)
        landmarks = pose_landmarks.landmark if pose_landmarks else []
        points = {}

        # If MediaPipe returns a pose, render its complete 33-point skeleton.
        # Low visibility often means an occluded joint, not a missing joint;
        # suppressing those points makes the skeleton appear broken or vanish.
        for index, landmark in enumerate(landmarks):
            try:
                nx = float(landmark.x)
                ny = float(landmark.y)
            except (TypeError, ValueError, AttributeError):
                continue

            if not np.isfinite(nx) or not np.isfinite(ny):
                continue

            # Keep plausible inferred joints and clamp them to the image edge.
            if nx < -0.5 or nx > 1.5 or ny < -0.5 or ny > 1.5:
                continue

            x = max(0, min(w - 1, int(round(nx * w))))
            y = max(0, min(h - 1, int(round(ny * h))))
            points[index] = (x, y)

        self.last_drawn_joint_count = len(points)

        if draw_connections:
            for start_idx, end_idx in self.mp_pose.POSE_CONNECTIONS:
                if start_idx in points and end_idx in points:
                    cv2.line(
                        frame,
                        points[start_idx],
                        points[end_idx],
                        connection_color,
                        thickness=5,
                        lineType=cv2.LINE_AA
                    )

        # Draw all visible pose points.
        for point in points.values():
            cv2.circle(frame, point, 8, landmark_color, thickness=-1, lineType=cv2.LINE_AA)
            cv2.circle(frame, point, 11, (255, 255, 255), thickness=2, lineType=cv2.LINE_AA)

        # Face and hand landmarks are optional; the dedicated body Pose
        # pipeline prioritizes reliable full-body joints and exercise tracking.
        face_landmarks = getattr(self.results, "face_landmarks", None)
        face_count = len(face_landmarks.landmark) if face_landmarks else 0
        if face_landmarks:
            face_points = []
            for lm in face_landmarks.landmark:
                px = max(0, min(w - 1, int(round(lm.x * w))))
                py = max(0, min(h - 1, int(round(lm.y * h))))
                face_points.append((px, py))

            face_connections = set(self.mp_face_mesh.FACEMESH_CONTOURS)
            face_connections.update(self.mp_face_mesh.FACEMESH_IRISES)
            for start_idx, end_idx in face_connections:
                if start_idx < len(face_points) and end_idx < len(face_points):
                    cv2.line(frame, face_points[start_idx], face_points[end_idx],
                             (255, 255, 0), 1, cv2.LINE_AA)

            # Highlight eyes, nose and mouth anchor points.
            for idx in (1, 4, 33, 133, 263, 362, 61, 291, 199):
                if idx < len(face_points):
                    cv2.circle(frame, face_points[idx], 2, (0, 255, 255), -1, cv2.LINE_AA)

        # Draw both 21-point hand skeletons and count detected hand landmarks.
        hand_connections = getattr(self.mp_holistic, "HAND_CONNECTIONS", ())
        hand_count = 0
        left_hand = getattr(self.results, "left_hand_landmarks", None)
        right_hand = getattr(self.results, "right_hand_landmarks", None)

        for hand_landmarks in (left_hand, right_hand):
            if not hand_landmarks:
                continue

            hand_points = []
            for lm in hand_landmarks.landmark:
                px = max(0, min(w - 1, int(round(lm.x * w))))
                py = max(0, min(h - 1, int(round(lm.y * h))))
                hand_points.append((px, py))
            hand_count += len(hand_points)

            for start_idx, end_idx in hand_connections:
                if hand_points[start_idx] is not None and hand_points[end_idx] is not None:
                    cv2.line(frame, hand_points[start_idx], hand_points[end_idx],
                             (255, 180, 0), 2, cv2.LINE_AA)

            for point in hand_points:
                cv2.circle(frame, point, 4, (0, 220, 255), -1, cv2.LINE_AA)
                cv2.circle(frame, point, 6, (255, 255, 255), 1, cv2.LINE_AA)

        # Live diagnostics make it clear which model branches are detecting.
        body_count = len(points)
        face_status = "FACE " + str(face_count)
        left_status = "L-HAND " + ("21" if left_hand else "0")
        right_status = "R-HAND " + ("21" if right_hand else "0")
        diagnostics = [
            ("BODY " + str(body_count) + "/33", (0, 255, 0) if body_count >= 20 else (0, 165, 255)),
            (face_status, (0, 255, 0) if face_count else (0, 165, 255)),
            (left_status, (0, 255, 0) if left_hand else (0, 165, 255)),
            (right_status, (0, 255, 0) if right_hand else (0, 165, 255))
        ]

        cv2.rectangle(frame, (8, 8), (205, 112), (20, 20, 20), -1)
        for row, (label, color) in enumerate(diagnostics):
            cv2.putText(frame, label, (16, 31 + row * 24),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.52, color, 2, cv2.LINE_AA)

        return frame

    def get_landmark(self, landmark_id, frame_shape=None):
        """
        Get a specific landmark's coordinates.

        Args:
            landmark_id: Index of the landmark (0-32)
            frame_shape: (height, width) to convert to pixel coordinates

        Returns:
            tuple: (x, y, z, visibility) or None if not detected
        """
        if self.landmarks is None:
            return None

        if landmark_id < 0 or landmark_id >= len(self.landmarks):
            return None

        lm = self.landmarks[landmark_id]

        if frame_shape:
            h, w = frame_shape[:2]
            return (int(lm.x * w), int(lm.y * h), lm.z, lm.visibility)

        return (lm.x, lm.y, lm.z, lm.visibility)

    def get_all_landmarks(self, frame_shape=None):
        """
        Get all 33 landmarks as a dictionary.

        Args:
            frame_shape: (height, width) for pixel coordinates

        Returns:
            dict: {landmark_id: (x, y, z, visibility)}
        """
        if self.landmarks is None:
            return None

        all_landmarks = {}
        for idx in range(33):
            lm = self.get_landmark(idx, frame_shape)
            if lm:
                all_landmarks[idx] = lm

        return all_landmarks

    def get_landmarks_as_array(self):
        """
        Get all landmarks as a flat numpy array.
        Useful for ML model input.

        Returns:
            numpy array of shape (132,) - 33 landmarks x 4 values each
        """
        if self.landmarks is None:
            return None

        landmark_array = []
        for lm in self.landmarks:
            landmark_array.extend([lm.x, lm.y, lm.z, lm.visibility])

        return np.array(landmark_array)

    def is_pose_detected(self):
        """Check if a pose was detected in the last frame."""
        return self.landmarks is not None

    def get_visibility(self, landmark_id):
        """Get the visibility score of a specific landmark."""
        if self.landmarks is None:
            return 0
        return self.landmarks[landmark_id].visibility

    def release(self):
        """Release MediaPipe resources."""
        self.pose.close()
