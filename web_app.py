
from pathlib import Path
from flask_wtf.csrf import CSRFProtect
"""
web_app.py - PostureAI Flask application
Existing camera and exercise analysis + PostgreSQL workout history.
"""

import cv2
import time
import json
import numpy as np
import atexit
import psycopg
import secrets
import os
from functools import wraps

from datetime import datetime
from flask import (
    Flask, render_template, Response, request, jsonify,
    session, redirect, url_for, flash, g
)
from analytics_service import get_analytics_data

from auth_database import (
    create_user,
    authenticate_user,
    get_user_by_id,
    list_students,
    set_user_active,
    get_connection,
    update_student_profile,
    change_student_password
)

from utils.feedback_generator import FeedbackGenerator
from utils.angle_calculator import get_exercise_angles

from exercises.squat_analyzer import SquatAnalyzer
from exercises.pushup_analyzer import PushupAnalyzer
from exercises.bicep_curl_analyzer import BicepCurlAnalyzer
from exercises.lunge_analyzer import LungeAnalyzer
from exercises.shoulder_press_analyzer import ShoulderPressAnalyzer
from exercises.advanced_analyzers import ADVANCED_ANALYZERS

from workout_database import (
    save_workout,
    get_workout_history,
    get_workout_statistics,
    delete_workout
)

from chatbot_database import (
    save_chat_message,
    get_chat_history,
    clear_chat_history,
    trim_chat_history
)
from chatbot_service import (
    generate_chat_response,
    ChatbotUnavailableError,
    ChatbotResponseError
)
from collections import defaultdict, deque
from threading import Lock, RLock

from config import (
    CAMERA_INDEX, FRAME_WIDTH, FRAME_HEIGHT,
    SUPPORTED_EXERCISES, TEMPLATES_DIR, STATIC_DIR,
    COLOR_WHITE, COLOR_CORRECT, COLOR_INCORRECT, COLOR_INFO
)


app = Flask(
    __name__,
    template_folder=TEMPLATES_DIR,
    static_folder=STATIC_DIR
)

@app.route("/license")
def license_page():
    license_path = Path(__file__).resolve().parent / "LICENSE"

    if not license_path.is_file():
        return "License file unavailable.", 404

    license_text = license_path.read_text(encoding="utf-8")

    return app.response_class(
        license_text,
        mimetype="text/plain"
    )

@app.route("/service-worker.js")
def service_worker():
    response = app.send_static_file("service-worker.js")
    response.headers["Service-Worker-Allowed"] = "/"
    response.headers["Cache-Control"] = "no-cache"
    return response


# ============================================================
# POSTUREAI SECURITY CONFIGURATION
# ============================================================

# Use the permanent environment secret on Render.
# Fall back to the persistent local secret file for development.
SECRET_KEY_PATH = Path(__file__).resolve().parent / ".postureai_secret"

production_secret = os.environ.get("SECRET_KEY", "").strip()

if production_secret:
    app.config["SECRET_KEY"] = production_secret
else:
    if not SECRET_KEY_PATH.exists():
        SECRET_KEY_PATH.write_text(
            secrets.token_hex(32),
            encoding="utf-8"
        )

    local_secret = SECRET_KEY_PATH.read_text(
        encoding="utf-8"
    ).strip()

    if not local_secret:
        raise RuntimeError(
            "PostureAI secret key is empty. Check .postureai_secret."
        )

    app.config["SECRET_KEY"] = local_secret

app.config.update(
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=bool(os.environ.get("RENDER")),
    PERMANENT_SESSION_LIFETIME=28800
)

# Protect every unsafe HTTP request (POST, PUT, PATCH, DELETE).
csrf = CSRFProtect(app)



# Lightweight per-process chatbot request rate limiter.
_chatbot_request_times = defaultdict(deque)
_chatbot_rate_lock = Lock()

# Synchronize shared camera/workout state across Flask request threads.
_camera_state_lock = RLock()

# Prevent simultaneous MediaPipe/analyzer detection, reset and drawing.
_analyzer_lock = Lock()

# Protect camera creation, reading and release operations.
_camera_lock = RLock()

CHATBOT_RATE_LIMIT = 8
CHATBOT_RATE_WINDOW_SECONDS = 60


def chatbot_rate_limit_exceeded(user_id):
    now = time.monotonic()

    with _chatbot_rate_lock:
        requests_for_user = _chatbot_request_times[int(user_id)]

        while (
            requests_for_user
            and now - requests_for_user[0] >= CHATBOT_RATE_WINDOW_SECONDS
        ):
            requests_for_user.popleft()

        if len(requests_for_user) >= CHATBOT_RATE_LIMIT:
            return True

        requests_for_user.append(now)
        return False


def build_chatbot_user_context(user):
    user_id = int(user["id"])
    is_admin = user.get("role") == "admin"

    statistics = get_workout_statistics(
        user_id=None if is_admin else user_id,
        is_admin=is_admin
    )

    recent = get_workout_history(
        limit=8,
        user_id=None if is_admin else user_id,
        is_admin=is_admin
    )

    safe_sessions = []

    for workout in recent:
        safe_sessions.append({
            "exercise": workout.get("exercise"),
            "reps": workout.get("reps"),
            "duration_seconds": workout.get("duration_seconds"),
            "form_score": workout.get("form_score"),
            "hold_seconds": workout.get("hold_seconds"),
            "completed_at": workout.get("completed_at")
        })

    return {
        "account_role": "administrator" if is_admin else "student",
        "workout_statistics": statistics,
        "recent_workouts": safe_sessions
    }



# ==========================================================
# POSTUREAI AUTHENTICATION AND SESSION MANAGEMENT
# ==========================================================

def login_required(view):
    @wraps(view)
    def wrapped_view(*args, **kwargs):
        if not getattr(g, "current_user", None):
            if request.path.startswith("/api/") or request.is_json:
                return jsonify({
                    "status": "error",
                    "message": "Authentication required."
                }), 401

            return redirect(url_for("login"))

        return view(*args, **kwargs)

    return wrapped_view




def admin_required(view):
    """Require an authenticated administrator account."""
    @wraps(view)
    def wrapped_view(*args, **kwargs):
        user = getattr(g, "current_user", None)

        if not user:
            return redirect(url_for("login"))

        if user.get("role") != "admin":
            flash("Administrator access is required.", "error")
            return redirect(url_for("exercise_page"))

        return view(*args, **kwargs)

    return wrapped_view


@app.before_request
def load_logged_in_user():
    user_id = session.get("user_id")
    g.current_user = None

    if user_id is not None:
        user = get_user_by_id(user_id)

        if user and user.get("is_active"):
            g.current_user = user
        else:
            session.clear()


@app.context_processor
def inject_current_user():
    return {"current_user": getattr(g, "current_user", None)}


@app.route("/login", methods=["GET", "POST"])
def login():
    if getattr(g, "current_user", None):
        if g.current_user["role"] == "admin":
            return redirect(url_for("admin_dashboard"))
        return redirect(url_for("student_dashboard"))

    if request.method == "POST":
        identifier = request.form.get("username", "").strip()
        password = request.form.get("password", "")

        user = authenticate_user(identifier, password)

        if user:
            session.clear()
            session["user_id"] = user["id"]
            session.permanent = True

            flash("Welcome back.", "success")

            if user["role"] == "admin":
                return redirect(url_for("admin_dashboard"))

            return redirect(url_for("student_dashboard"))

        flash("Invalid username/email or password.", "error")

    return render_template("login.html")


@app.route("/register", methods=["GET", "POST"])
def register():
    if getattr(g, "current_user", None):
        return redirect(url_for("student_dashboard"))

    if request.method == "POST":
        username = request.form.get("username", "").strip()
        email = request.form.get("email", "").strip()
        full_name = request.form.get("full_name", "").strip()
        password = request.form.get("password", "")
        confirm_password = request.form.get("confirm_password", "")

        if password != confirm_password:
            flash("Passwords do not match.", "error")
            return render_template("register.html")

        try:
            # Public registration can ONLY create student accounts.
            create_user(
                username=username,
                email=email,
                password=password,
                role="student",
                full_name=full_name
            )

            flash("Student account created. Please sign in.", "success")
            return redirect(url_for("login"))

        except ValueError as error:
            flash(str(error), "error")

        except psycopg.IntegrityError:
            flash("That username or email is already registered.", "error")

    return render_template("register.html")


@app.route("/logout", methods=["POST"])
def logout():
    global active_workout, camera_owner_id, camera_last_seen

    user = getattr(g, "current_user", None)

    with _camera_state_lock:
        if user and active_workout is not None:
            if active_workout.get("user_id") == user["id"]:
                must_finish_workout = True
            else:
                must_finish_workout = False
        else:
            must_finish_workout = False

        if (
            user
            and not must_finish_workout
            and camera_owner_id == user["id"]
        ):
            camera_owner_id = None
            camera_last_seen = None

    if must_finish_workout:
        flash(
            "Finish your active workout before logging out.",
            "error"
        )
        return redirect(url_for("exercise_page"))

    session.clear()
    flash("You have been signed out.", "success")
    return redirect(url_for("login"))



# Existing analysis components
pose_detector = None
feedback_gen = FeedbackGenerator()

analyzers = {
    'squat': SquatAnalyzer(),
    'pushup': PushupAnalyzer(),
    'bicep_curl': BicepCurlAnalyzer(),
    'lunge': LungeAnalyzer(),
    'shoulder_press': ShoulderPressAnalyzer(),
}

# Register the ten additional rule-based MediaPipe analyzers.
# Existing five analyzers remain unchanged.
analyzers.update({
    exercise_name: analyzer_class()
    for exercise_name, analyzer_class in ADVANCED_ANALYZERS.items()
})

current_exercise = 'squat'
latest_analysis = {}
# None means the legacy server detector is still the active pose source.
# A boolean is set when browser-side MediaPipe landmarks arrive.
latest_pose_detected = None
camera = None

# Active workout session
active_workout = None
camera_owner_id = None
camera_last_seen = None

def initialize_pose_detector():
    """Load the MediaPipe Pose model on demand after the user starts the camera."""
    global pose_detector

    if pose_detector is None:
        from utils.pose_detector import PoseDetector
        pose_detector = PoseDetector(static_image_mode=False)

    return pose_detector


CAMERA_OWNER_TIMEOUT_SECONDS = 60


def ensure_camera_owner(user_id):
    """
    Reconcile the in-memory camera owner when Render routes requests
    across service instances. Each instance has its own process memory,
    so an authenticated camera request may arrive at an instance that
    has not seen the /exercise page request.
    """
    global camera_owner_id, camera_last_seen

    now = time.monotonic()

    with _camera_state_lock:
        if camera_owner_id is None:
            camera_owner_id = user_id
            camera_last_seen = now
            return True

        if camera_owner_id == user_id:
            camera_last_seen = now
            return True

        if (
            active_workout is None
            and camera_last_seen is not None
            and now - camera_last_seen > CAMERA_OWNER_TIMEOUT_SECONDS
        ):
            camera_owner_id = user_id
            camera_last_seen = now
            return True

        return False


def cleanup_camera():
    """Safely release the shared camera on application shutdown."""
    global camera

    with _camera_lock:
        if camera is not None:
            if camera.isOpened():
                camera.release()
                print("Camera released.")

            camera = None


atexit.register(cleanup_camera)


def get_camera():
    """Get or safely create the shared camera instance."""
    global camera

    with _camera_lock:
        if camera is None or not camera.isOpened():
            camera = cv2.VideoCapture(CAMERA_INDEX)
            camera.set(cv2.CAP_PROP_FRAME_WIDTH, FRAME_WIDTH)
            camera.set(cv2.CAP_PROP_FRAME_HEIGHT, FRAME_HEIGHT)

        return camera


def generate_frames():
    """Generate webcam frames with synchronized live posture analysis."""
    global latest_analysis

    cap = get_camera()

    while True:
        # Prevent camera release from overlapping an active frame read.
        with _camera_lock:
            if cap is None or cap is not camera:
                break

            ret, frame = cap.read()

        if not ret:
            break

        frame = cv2.flip(frame, 1)
        h, w = frame.shape[:2]

        # MediaPipe and exercise analyzers are shared by Flask threads.
        # Serialize detection, analysis, and drawing to prevent concurrent
        # access while allowing other requests to read workout state.
        with _analyzer_lock:
            detector = initialize_pose_detector()
            frame, results = detector.detect_pose(frame)
            pose_detected = detector.is_pose_detected()

            with _camera_state_lock:
                exercise_name = current_exercise
                workout_paused = (
                    active_workout is not None
                    and active_workout.get("paused", False)
                )
                previous_analysis = dict(latest_analysis)
                previous_analysis['feedback'] = list(
                    latest_analysis.get('feedback', [])
                )
                previous_analysis['angles'] = dict(
                    latest_analysis.get('angles', {})
                )

            if pose_detected:
                landmarks = detector.get_all_landmarks()

                if workout_paused:
                    analysis = previous_analysis or {
                        "is_correct": True,
                        "feedback": [],
                        "rep_count": 0,
                        "stage": "Paused",
                        "form_score": 0,
                        "angles": {},
                        "hold_seconds": 0.0
                    }
                else:
                    analyzer = analyzers[exercise_name]
                    analysis = analyzer.analyze(landmarks)

                    with _camera_state_lock:
                        latest_analysis = analysis

                lm_color = (
                    (0, 255, 0)
                    if analysis["is_correct"]
                    else (0, 0, 255)
                )

                conn_color = (
                    (0, 200, 0)
                    if analysis["is_correct"]
                    else (0, 0, 200)
                )

                frame = detector.draw_landmarks(
                    frame,
                    landmark_color=lm_color,
                    connection_color=conn_color
                )

                frame = feedback_gen.draw_feedback_on_frame(
                    frame,
                    analysis["feedback"],
                    rep_count=analysis["rep_count"],
                    exercise_name=exercise_name.replace("_", " "),
                    stage=analysis["stage"]
                )

                frame = feedback_gen.draw_angles_on_frame(
                    frame,
                    analysis["angles"],
                    landmarks,
                    frame.shape
                )

                score = analysis.get("form_score", 100)
                bar_width = int((score / 100) * 200)

                bar_color = (
                    (0, 255, 0) if score > 70
                    else (0, 165, 255) if score > 40
                    else (0, 0, 255)
                )

                cv2.rectangle(
                    frame, (w - 250, 90), (w - 50, 110),
                    (50, 50, 50), -1
                )

                cv2.rectangle(
                    frame,
                    (w - 250, 90),
                    (w - 250 + bar_width, 110),
                    bar_color,
                    -1
                )

                cv2.putText(
                    frame,
                    f"Form: {score}%",
                    (w - 250, 85),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.5,
                    COLOR_WHITE,
                    1
                )

            else:
                # Keep the AI overlay visible as soon as the webcam is active,
                # even before a full body pose is detected. This also allows
                # face/hand landmarks and BODY/ FACE / HAND status to render.
                frame = detector.draw_landmarks(
                    frame,
                    landmark_color=(0, 255, 255),
                    connection_color=(255, 255, 255)
                )

                cv2.putText(
                    frame,
                    "Step into the camera frame",
                    (w // 4, h // 2),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    1,
                    (0, 0, 255),
                    2
                )

                if not workout_paused:
                    with _camera_state_lock:
                        latest_analysis = {}

            if workout_paused:
                cv2.rectangle(
                    frame,
                    (20, 20),
                    (300, 65),
                    (30, 30, 30),
                    -1
                )
                cv2.putText(
                    frame,
                    "WORKOUT PAUSED",
                    (35, 50),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.8,
                    (0, 200, 255),
                    2
                )

        ret, buffer = cv2.imencode(
            ".jpg",
            frame,
            [cv2.IMWRITE_JPEG_QUALITY, 85]
        )

        if not ret:
            continue

        frame_bytes = buffer.tobytes()

        yield (
            b"--frame\r\n"
            b"Content-Type: image/jpeg\r\n\r\n"
            + frame_bytes
            + b"\r\n"
        )


# ==========================================================
# EXISTING PAGE ROUTES
# ==========================================================

@app.route('/')
def index():
    return render_template(
        'index.html',
        exercises=SUPPORTED_EXERCISES
    )


@app.route('/exercise')
@login_required
def exercise_page():
    global camera_owner_id, camera_last_seen

    now = time.monotonic()
    user_id = g.current_user["id"]

    with _camera_state_lock:
        if (
            camera_owner_id is not None
            and camera_owner_id != user_id
            and active_workout is None
            and camera_last_seen is not None
            and now - camera_last_seen > CAMERA_OWNER_TIMEOUT_SECONDS
        ):
            camera_owner_id = None
            camera_last_seen = None

        if (
            active_workout is not None
            and active_workout.get("user_id") != user_id
        ):
            access_error = (
                "The live workout camera is currently being used "
                "by another account.",
                409
            )

        elif (
            camera_owner_id is not None
            and camera_owner_id != user_id
            and active_workout is not None
        ):
            access_error = (
                "The live workout camera is currently being used by another account.",
                409
            )

        else:
            # No workout is active, so a newly opened exercise page may
            # safely claim the idle camera workspace.
            access_error = None
            camera_owner_id = user_id
            camera_last_seen = time.monotonic()

    if access_error is not None:
        return access_error

    exercise = request.args.get("type", "squat")

    if exercise not in SUPPORTED_EXERCISES:
        exercise = "squat"

    return render_template(
        "exercise.html",
        exercise=exercise,
        exercises=SUPPORTED_EXERCISES
    )



@app.route('/camera_heartbeat', methods=['POST'])
@login_required
def camera_heartbeat():
    global camera_last_seen

    with _camera_state_lock:
        if camera_owner_id != g.current_user["id"]:
            return jsonify({
                "status": "error",
                "message": "This account does not own the camera workspace."
            }), 403

        camera_last_seen = time.monotonic()

    return jsonify({
        "status": "success",
        "timeout_seconds": CAMERA_OWNER_TIMEOUT_SECONDS
    })



def _camera_diag(stage, **details):
    """Temporary camera diagnostics, enabled only when explicitly configured."""
    if os.environ.get("POSTUREAI_CAMERA_DIAGNOSTICS") == "1":
        extra = " ".join(
            f"{key}={value}" for key, value in details.items()
        )
        app.logger.warning("[CAMERA-DIAG] %s %s", stage, extra)


@app.route('/initialize_pose', methods=['POST'])
@login_required
def initialize_pose():
    """Initialize and warm the MediaPipe model when the user starts the webcam."""
    user_id = g.current_user["id"]

    if not ensure_camera_owner(user_id):
        return jsonify({
            "status": "error",
            "message": "The live exercise workspace is being used by another account."
        }), 409

    try:
        with _analyzer_lock:
            detector = initialize_pose_detector()
            # The model is now loaded and ready for the first browser frame.
            return jsonify({
                "status": "success",
                "message": "MediaPipe Pose is ready.",
                "model": "MediaPipe Pose",
                "model_loaded": True
            })
    except Exception:
        app.logger.exception("Could not initialize MediaPipe Pose.")
        return jsonify({
            "status": "error",
            "message": "MediaPipe could not initialize on the server. Check the Render logs and deployment dependencies."
        }), 503


@app.route('/camera_frame', methods=['POST'])
@login_required
def camera_frame():
    """
    Receive one JPEG frame captured by the user's browser webcam.

    The browser owns the physical camera. Flask only receives image
    frames and performs MediaPipe posture analysis.
    """
    global latest_analysis, latest_pose_detected, camera_last_seen

    user_id = g.current_user["id"]

    # Reconcile process-local ownership if Render routes this request
    # to a different instance than the one that served /exercise.
    if not ensure_camera_owner(user_id):
        return jsonify({
            "status": "error",
            "message": "The live exercise workspace is being used by another account."
        }), 409

    with _camera_state_lock:
        if (
            active_workout is not None
            and active_workout.get("user_id") != user_id
        ):
            return jsonify({
                "status": "error",
                "message": "The active workout belongs to another account."
            }), 409

    # Reject unexpectedly large uploads.
    if request.content_length and request.content_length > 2 * 1024 * 1024:
        return jsonify({
            "status": "error",
            "message": "Camera frame is too large."
        }), 413

    frame_bytes = request.get_data(cache=False)

    if not frame_bytes or len(frame_bytes) > 2 * 1024 * 1024:
        return jsonify({
            "status": "error",
            "message": "No valid camera frame was received."
        }), 400

    # Decode the browser-captured JPEG into an OpenCV BGR image.
    encoded_frame = np.frombuffer(frame_bytes, dtype=np.uint8)
    frame = cv2.imdecode(encoded_frame, cv2.IMREAD_COLOR)
    _camera_diag("jpeg_decode_complete", valid=frame is not None)

    if frame is None:
        return jsonify({
            "status": "error",
            "message": "The uploaded camera image could not be decoded."
        }), 400

    # Keep server-side processing lightweight.
    height, width = frame.shape[:2]

    # Hosted CPU inference is optimized around a 640px input.
    # Keep the original aspect ratio; MediaPipe still returns normalized
    # landmarks that map correctly onto this resized frame.
    if width > 640:
        new_height = max(1, int(height * (640 / width)))
        frame = cv2.resize(
            frame,
            (640, new_height),
            interpolation=cv2.INTER_AREA
        )

    h, w = frame.shape[:2]
    # Preserve the decoded camera image so a temporary MediaPipe/analyzer
    # exception can still return a valid webcam frame to the browser.
    original_frame = frame.copy()

    try:
        # MediaPipe and analyzers are shared resources.
        # Never process two frames concurrently.
        with _analyzer_lock:
            detector = initialize_pose_detector()
            _camera_diag("mediapipe_inference_start", width=w, height=h)
            frame, results = detector.detect_pose(frame)
            _camera_diag("mediapipe_inference_complete")

            pose_detected = detector.is_pose_detected()
            with _camera_state_lock:
                latest_pose_detected = bool(pose_detected)
            _camera_diag("pose_state_read", detected=pose_detected)

            # Draw the MediaPipe body skeleton immediately after detection.
            # Exercise scoring must never prevent the skeleton from appearing.
            if pose_detected:
                frame = detector.draw_landmarks(
                    frame,
                    landmark_color=(0, 255, 0),
                    connection_color=(255, 255, 255)
                )

            with _camera_state_lock:
                exercise_name = current_exercise
                workout_paused = (
                    active_workout is not None
                    and active_workout.get("paused", False)
                )

                previous_analysis = dict(latest_analysis)
                previous_analysis["feedback"] = list(
                    latest_analysis.get("feedback", [])
                )
                previous_analysis["angles"] = dict(
                    latest_analysis.get("angles", {})
                )

            if pose_detected:
                landmarks = detector.get_all_landmarks()

                if workout_paused:
                    analysis = previous_analysis or {
                        "is_correct": True,
                        "feedback": [],
                        "rep_count": 0,
                        "stage": "Paused",
                        "form_score": 0,
                        "angles": {},
                        "hold_seconds": 0.0
                    }
                else:
                    analyzer = analyzers.get(
                        exercise_name,
                        analyzers["squat"]
                    )

                    _camera_diag("exercise_analyzer_start", exercise=exercise_name)
                    analysis = analyzer.analyze(landmarks)
                    _camera_diag("exercise_analyzer_complete")

                    with _camera_state_lock:
                        latest_analysis = analysis

                is_correct = analysis.get("is_correct", False)

                landmark_color = (
                    (0, 255, 0) if is_correct else (0, 0, 255)
                )

                connection_color = (
                    (0, 200, 0) if is_correct else (0, 0, 200)
                )

                # The body skeleton is already rendered above, before
                # analyzer execution, so it remains visible independently.
                frame = feedback_gen.draw_feedback_on_frame(
                    frame,
                    analysis.get("feedback", []),
                    rep_count=analysis.get("rep_count", 0),
                    exercise_name=exercise_name.replace("_", " "),
                    stage=analysis.get("stage", "READY")
                )

                frame = feedback_gen.draw_angles_on_frame(
                    frame,
                    analysis.get("angles", {}),
                    landmarks,
                    frame.shape
                )

                score = max(
                    0,
                    min(100, int(analysis.get("form_score", 100)))
                )

                bar_width = int((score / 100) * 200)

                bar_color = (
                    (0, 255, 0) if score > 70
                    else (0, 165, 255) if score > 40
                    else (0, 0, 255)
                )

                cv2.rectangle(
                    frame,
                    (w - 250, 90),
                    (w - 50, 110),
                    (50, 50, 50),
                    -1
                )

                cv2.rectangle(
                    frame,
                    (w - 250, 90),
                    (w - 250 + bar_width, 110),
                    bar_color,
                    -1
                )

                cv2.putText(
                    frame,
                    f"Form: {score}%",
                    (w - 250, 85),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.5,
                    COLOR_WHITE,
                    1
                )

            else:
                # Draw available face/hand landmarks and the live diagnostic
                # HUD even when the full 33-point body pose is not detected.
                frame = detector.draw_landmarks(
                    frame,
                    landmark_color=(0, 255, 255),
                    connection_color=(255, 255, 255)
                )

                cv2.putText(
                    frame,
                    "Step into the camera frame",
                    (max(10, w // 4), h // 2),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.7,
                    (0, 0, 255),
                    2
                )

                if not workout_paused:
                    with _camera_state_lock:
                        latest_analysis = {}

            if workout_paused:
                cv2.rectangle(
                    frame,
                    (20, 20),
                    (300, 65),
                    (30, 30, 30),
                    -1
                )

                cv2.putText(
                    frame,
                    "WORKOUT PAUSED",
                    (35, 50),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.8,
                    (0, 200, 255),
                    2
                )

        _camera_diag("final_skeleton_render_start")

        # Final, independent skeleton render directly from MediaPipe results.
        # This runs after exercise analysis/feedback so those steps cannot cover
        # or omit the 33 body joints in the returned camera image.
        rendered_joint_count = 0
        framing_status = "unknown"
        pose_landmarks = getattr(results, "pose_landmarks", None)
        if pose_detected and pose_landmarks:
            image_h, image_w = frame.shape[:2]
            body_points = {}

            # Estimate whether the detected person fits inside the camera view.
            # This uses real MediaPipe coordinates; it does not alter landmarks.
            key_body_ids = (0, 11, 12, 23, 24, 25, 26, 27, 28, 29, 30, 31, 32)
            usable = [
                pose_landmarks.landmark[i]
                for i in key_body_ids
                if i < len(pose_landmarks.landmark)
                and np.isfinite(float(pose_landmarks.landmark[i].x))
                and np.isfinite(float(pose_landmarks.landmark[i].y))
            ]
            if usable:
                min_x = min(float(point.x) for point in usable)
                max_x = max(float(point.x) for point in usable)
                min_y = min(float(point.y) for point in usable)
                max_y = max(float(point.y) for point in usable)
                foot_points = [
                    pose_landmarks.landmark[i]
                    for i in (27, 28, 29, 30, 31, 32)
                    if i < len(pose_landmarks.landmark)
                ]
                if min_x < 0.015 or max_x > 0.985:
                    framing_status = "side-cut"
                elif min_y < 0.015:
                    framing_status = "top-cut"
                elif foot_points and max(float(point.y) for point in foot_points) > 0.985:
                    framing_status = "feet-cut"
                elif (max_x - min_x) > 0.88 or (max_y - min_y) > 0.94:
                    framing_status = "too-close"
                else:
                    framing_status = "good"
            for joint_index, joint in enumerate(pose_landmarks.landmark):
                try:
                    joint_x = float(joint.x)
                    joint_y = float(joint.y)
                    if not np.isfinite(joint_x) or not np.isfinite(joint_y):
                        continue
                    if joint_x < -0.5 or joint_x > 1.5 or joint_y < -0.5 or joint_y > 1.5:
                        continue
                    body_points[joint_index] = (
                        max(0, min(image_w - 1, int(joint_x * image_w))),
                        max(0, min(image_h - 1, int(joint_y * image_h)))
                    )
                except (TypeError, ValueError, AttributeError):
                    continue

            rendered_joint_count = len(body_points)
            for joint_a, joint_b in detector.mp_pose.POSE_CONNECTIONS:
                if joint_a in body_points and joint_b in body_points:
                    cv2.line(
                        frame, body_points[joint_a], body_points[joint_b],
                        (255, 255, 255), 8, cv2.LINE_AA
                    )
                    cv2.line(
                        frame, body_points[joint_a], body_points[joint_b],
                        (255, 255, 0), 4, cv2.LINE_AA
                    )

            for joint_point in body_points.values():
                cv2.circle(frame, joint_point, 9, (0, 0, 0), -1, cv2.LINE_AA)
                cv2.circle(frame, joint_point, 6, (0, 255, 0), -1, cv2.LINE_AA)

            cv2.putText(
                frame, f"BODY JOINTS: {rendered_joint_count}/33",
                (12, image_h - 18), cv2.FONT_HERSHEY_SIMPLEX,
                0.7, (0, 255, 0), 2, cv2.LINE_AA
            )

        _camera_diag("final_skeleton_render_complete")

        # Return the annotated image to the browser.
        _camera_diag(
            "jpeg_encoding_start",
            width=frame.shape[1],
            height=frame.shape[0]
        )
        success, buffer = cv2.imencode(
            ".jpg",
            frame,
            [cv2.IMWRITE_JPEG_QUALITY, 85]
        )
        _camera_diag("jpeg_encoding_complete", success=success)

        if not success:
            return jsonify({
                "status": "error",
                "message": "Could not encode the analyzed camera frame."
            }), 500

        return Response(
            buffer.tobytes(),
            mimetype="image/jpeg",
            headers={
                "Cache-Control": "no-store, no-cache, must-revalidate",
                "Pragma": "no-cache",
                "X-Content-Type-Options": "nosniff",
                "X-PostureAI-Analysis": "running",
                "X-PostureAI-Pose": "detected" if pose_detected else "not-detected",
                "X-PostureAI-Joints": str(rendered_joint_count),
                "X-PostureAI-Framing": framing_status
            }
        )

    except Exception:
        app.logger.exception("Browser camera frame processing failed")

        # Do not turn a temporary AI-processing failure into a broken webcam.
        # Return the original browser frame as a valid JPEG so the local
        # camera preview remains alive while the next frame retries analysis.
        try:
            # Preserve any skeleton already drawn before a later analyzer
            # or feedback error.
            fallback_frame = frame if frame is not None else original_frame
            fallback_ok, fallback_buffer = cv2.imencode(
                ".jpg",
                fallback_frame,
                [cv2.IMWRITE_JPEG_QUALITY, 75]
            )

            if fallback_ok:
                return Response(
                    fallback_buffer.tobytes(),
                    mimetype="image/jpeg",
                    headers={
                        "Cache-Control": "no-store, no-cache, must-revalidate",
                        "Pragma": "no-cache",
                        "X-PostureAI-Analysis": "temporarily-unavailable",
                        "X-Content-Type-Options": "nosniff"
                    }
                )
        except Exception:
            app.logger.exception("Browser camera fallback frame encoding failed")

        return jsonify({
            "status": "error",
            "message": "Posture analysis is temporarily unavailable."
        }), 503



@app.route('/video_feed')
@login_required
def video_feed():
    with _camera_state_lock:
        user_id = g.current_user["id"]

        owns_camera = camera_owner_id == user_id

        workout_owned_by_another = (
            active_workout is not None
            and active_workout.get("user_id") != user_id
        )

    if not owns_camera:
        return jsonify({
            "status": "error",
            "message": "This account does not own the live camera workspace."
        }), 403

    if workout_owned_by_another:
        return jsonify({
            "status": "error",
            "message": "The live camera is currently in use by another account."
        }), 403

    return Response(
        generate_frames(),
        mimetype="multipart/x-mixed-replace; boundary=frame"
    )



@app.route('/set_exercise', methods=['POST'])
@login_required
def set_exercise():
    global current_exercise, latest_analysis

    with _analyzer_lock:
        with _camera_state_lock:
            if camera_owner_id != g.current_user["id"]:
                return jsonify({
                    "status": "error",
                    "message": "This account does not own the live exercise workspace."
                }), 403

            data = request.get_json(silent=True) or {}
            exercise = data.get("exercise", "squat")

            if active_workout is not None:
                return jsonify({
                    "status": "error",
                    "message": "A workout is active. Finish it before changing exercises."
                }), 409

            if exercise not in SUPPORTED_EXERCISES:
                return jsonify({
                    "status": "error",
                    "message": "Invalid exercise"
                }), 400

            analyzers[exercise].reset()
            current_exercise = exercise
            latest_analysis = {}

            return jsonify({
                "status": "success",
                "exercise": exercise
            })



@app.route('/camera_landmarks', methods=['POST'])
@login_required
def camera_landmarks():
    """
    Receive normalized 33-point landmarks from browser-side MediaPipe.
    The browser performs inference and draws the live skeleton locally;
    Flask keeps the existing exercise analyzers, rep counting and scoring.
    """
    global latest_analysis, latest_pose_detected

    user_id = g.current_user["id"]

    if not ensure_camera_owner(user_id):
        return jsonify({
            "status": "error",
            "message": "The live exercise workspace is being used by another account."
        }), 409

    if request.content_length and request.content_length > 48 * 1024:
        return jsonify({
            "status": "error",
            "message": "Landmark payload is too large."
        }), 413

    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify({
            "status": "error",
            "message": "A valid JSON landmark payload is required."
        }), 400

    if payload.get("pose_detected") is False:
        with _analyzer_lock:
            with _camera_state_lock:
                if camera_owner_id != user_id:
                    return jsonify({
                        "status": "error",
                        "message": "This account does not own the live exercise workspace."
                    }), 403
                if (
                    active_workout is not None
                    and active_workout.get("user_id") != user_id
                ):
                    return jsonify({
                        "status": "error",
                        "message": "The active workout belongs to another account."
                    }), 409
                latest_pose_detected = False
                workout_paused = bool(
                    active_workout is not None
                    and active_workout.get("paused", False)
                )
                if not workout_paused:
                    latest_analysis = {}
        return jsonify({"status": "success", "pose_detected": False})

    raw_landmarks = payload.get("landmarks")
    if not isinstance(raw_landmarks, list) or len(raw_landmarks) != 33:
        return jsonify({
            "status": "error",
            "message": "Exactly 33 pose landmarks are required."
        }), 400

    landmark_map = {}
    try:
        for index, point in enumerate(raw_landmarks):
            if not isinstance(point, (list, tuple)) or len(point) < 3:
                raise ValueError("Invalid landmark format.")

            x = float(point[0])
            y = float(point[1])
            z = float(point[2])
            visibility = float(point[3]) if len(point) > 3 and point[3] is not None else 1.0

            values = (x, y, z, visibility)
            if not all(np.isfinite(value) for value in values):
                raise ValueError("Non-finite landmark coordinates.")
            if not (-0.5 <= x <= 1.5 and -0.5 <= y <= 1.5):
                raise ValueError("Landmark coordinates are outside the accepted range.")
            if not (-5.0 <= z <= 5.0 and 0.0 <= visibility <= 1.0):
                raise ValueError("Landmark depth or visibility is outside the accepted range.")

            landmark_map[index] = values
    except (TypeError, ValueError, OverflowError):
        return jsonify({
            "status": "error",
            "message": "The pose landmarks contain invalid coordinates."
        }), 400

    with _analyzer_lock:
        with _camera_state_lock:
            if camera_owner_id != user_id:
                return jsonify({
                    "status": "error",
                    "message": "This account does not own the live exercise workspace."
                }), 403

            if (
                active_workout is not None
                and active_workout.get("user_id") != user_id
            ):
                return jsonify({
                    "status": "error",
                    "message": "The active workout belongs to another account."
                }), 409

            exercise_name = current_exercise
            workout_paused = bool(
                active_workout is not None
                and active_workout.get("paused", False)
            )
            latest_pose_detected = True

        if workout_paused:
            return jsonify({
                "status": "success",
                "pose_detected": True,
                "paused": True
            })

        analyzer = analyzers.get(exercise_name, analyzers["squat"])
        analysis = analyzer.analyze(landmark_map)
        analysis["analysis_method"] = "browser_mediapipe_landmarks"

        with _camera_state_lock:
            latest_analysis = analysis

    return jsonify({
        "status": "success",
        "pose_detected": True,
        "exercise": exercise_name
    })


@app.route('/get_analysis')
@login_required
def get_analysis():
    # Prefer browser-side pose state when the local pipeline has reported.
    with _analyzer_lock:
        if latest_pose_detected is None:
            pose_detected = bool(pose_detector and pose_detector.is_pose_detected())
        else:
            pose_detected = bool(latest_pose_detected)

        with _camera_state_lock:
            if not ensure_camera_owner(g.current_user["id"]):
                return jsonify({
                    "status": "error",
                    "message": "The live exercise workspace is being used by another account."
                }), 409

            analysis = dict(latest_analysis)
            analysis["feedback"] = list(
                latest_analysis.get("feedback", [])
            )
            analysis["angles"] = dict(
                latest_analysis.get("angles", {})
            )
            exercise = current_exercise
            workout_paused = bool(
                active_workout is not None
                and active_workout.get("paused", False)
            )

    if analysis:
        feedback_data = []

        for msg, color in analysis.get("feedback", []):
            if color == (0, 255, 0):
                feedback_type = "correct"
            elif color == (0, 0, 255):
                feedback_type = "incorrect"
            else:
                feedback_type = "warning"

            feedback_data.append({
                "message": msg,
                "type": feedback_type
            })

        return jsonify({
            "rep_count": analysis.get("rep_count", 0),
            "stage": analysis.get("stage", ""),
            "is_correct": analysis.get("is_correct", True),
            "form_score": analysis.get("form_score", 0),
            "feedback": feedback_data,
            "angles": {
                key: round(value, 1)
                for key, value in analysis.get("angles", {}).items()
            },
            "hold_seconds": round(
                float(analysis.get("hold_seconds", 0) or 0), 1
            ),
            "exercise_type": exercise,
            "pose_detected": pose_detected,
            "workout_paused": workout_paused,
            "analysis_method": analysis.get(
                "analysis_method", "rule_based_mediapipe"
            )
        })

    return jsonify({
        "rep_count": 0,
        "stage": "",
        "feedback": [],
        "form_score": 0,
        "is_correct": True,
        "angles": {},
        "hold_seconds": 0,
        "exercise_type": exercise,
        "pose_detected": pose_detected,
        "workout_paused": workout_paused,
        "analysis_method": "rule_based_mediapipe"
    })



@app.route('/reset_counter', methods=['POST'])
@login_required
def reset_counter():
    global latest_analysis

    with _analyzer_lock:
        with _camera_state_lock:
            if camera_owner_id != g.current_user["id"]:
                return jsonify({
                    "status": "error",
                    "message": "This account does not own the live exercise workspace."
                }), 403

            exercise = current_exercise
            analyzers[exercise].reset()
            latest_analysis = {}

    return jsonify({"status": "success"})



@app.route('/reset_workout', methods=['POST'])
@login_required
def reset_workout():
    """Discard the active workout and reset its analyzer without saving history."""
    global active_workout, latest_analysis

    with _analyzer_lock:
        with _camera_state_lock:
            user_id = g.current_user["id"]

            if camera_owner_id != user_id:
                return jsonify({
                    "status": "error",
                    "message": "Open the exercise workspace before resetting."
                }), 403

            if (
                active_workout is not None
                and active_workout.get("user_id") != user_id
            ):
                return jsonify({
                    "status": "error",
                    "message": "This workout belongs to another account."
                }), 403

            analyzers[current_exercise].reset()
            latest_analysis = {}
            active_workout = None

    return jsonify({
        "status": "success",
        "message": "Workout reset. No session was saved."
    })


@app.route('/history')
@login_required
def history():
    return render_template('history.html')


# ==========================================================
# NEW WORKOUT SESSION ROUTES
# ==========================================================

@app.route('/start_workout', methods=['POST'])
@login_required
def start_workout():
    global active_workout, latest_analysis

    with _analyzer_lock:
        with _camera_state_lock:
            if camera_owner_id != g.current_user["id"]:
                return jsonify({
                    "status": "error",
                    "message": "Open the exercise workspace before starting a workout."
                }), 403

            if active_workout is not None:
                return jsonify({
                    "status": "error",
                    "message": "A workout is already active."
                }), 409

            exercise = current_exercise
            analyzers[exercise].reset()
            latest_analysis = {}

            now = datetime.now().astimezone()

            active_workout = {
                "user_id": g.current_user["id"],
                "exercise": exercise,
                "started_at": now.isoformat(),
                "start_timestamp": time.monotonic(),
                "paused": False,
                "paused_at": None,
                "total_paused_seconds": 0.0
            }

            return jsonify({
                "status": "success",
                "message": "Workout started.",
                "exercise": exercise,
                "started_at": active_workout["started_at"]
            })



@app.route('/pause_workout', methods=['POST'])
@login_required
def pause_workout():
    with _camera_state_lock:
        if active_workout is None:
            return jsonify({
                "status": "error",
                "message": "There is no active workout to pause."
            }), 400

        if active_workout.get("user_id") != g.current_user["id"]:
            return jsonify({
                "status": "error",
                "message": "This workout belongs to another account."
            }), 403

        if active_workout.get("paused", False):
            return jsonify({
                "status": "error",
                "message": "The workout is already paused."
            }), 409

        active_workout["paused"] = True
        active_workout["paused_at"] = time.monotonic()

    return jsonify({
        "status": "success",
        "message": "Workout paused.",
        "paused": True
    })



@app.route('/resume_workout', methods=['POST'])
@login_required
def resume_workout():
    with _camera_state_lock:
        if active_workout is None:
            return jsonify({
                "status": "error",
                "message": "There is no active workout to resume."
            }), 400

        if active_workout.get("user_id") != g.current_user["id"]:
            return jsonify({
                "status": "error",
                "message": "This workout belongs to another account."
            }), 403

        if not active_workout.get("paused", False):
            return jsonify({
                "status": "error",
                "message": "The workout is not paused."
            }), 409

        now = time.monotonic()
        paused_at = active_workout.get("paused_at")

        if paused_at is not None:
            active_workout["total_paused_seconds"] = (
                float(active_workout.get("total_paused_seconds", 0.0))
                + max(0.0, now - paused_at)
            )

        active_workout["paused"] = False
        active_workout["paused_at"] = None

    return jsonify({
        "status": "success",
        "message": "Workout resumed.",
        "paused": False
    })



@app.route('/finish_workout', methods=['POST'])
@login_required
def finish_workout():
    global active_workout

    # Keep this lock until the database save completes. This prevents two
    # simultaneous finish requests from saving the same workout twice.
    with _camera_state_lock:
        if active_workout is None:
            return jsonify({
                "status": "error",
                "message": "There is no active workout to finish."
            }), 400

        if active_workout.get("user_id") != g.current_user["id"]:
            return jsonify({
                "status": "error",
                "message": "This workout belongs to another account."
            }), 403

        try:
            workout = dict(active_workout)
            analysis = dict(latest_analysis)

            now_monotonic = time.monotonic()
            paused_total = float(
                workout.get("total_paused_seconds", 0.0)
            )

            if workout.get("paused", False):
                paused_at = workout.get("paused_at")
                if paused_at is not None:
                    paused_total += max(
                        0.0, now_monotonic - paused_at
                    )

            duration = max(
                0,
                int(
                    now_monotonic
                    - workout["start_timestamp"]
                    - paused_total
                )
            )

            reps = int(analysis.get("rep_count", 0))
            form_score = float(analysis.get("form_score", 0))
            hold_seconds = max(
                0.0,
                float(analysis.get("hold_seconds", 0) or 0)
            )

            completed_at = datetime.now().astimezone().isoformat()

            workout_id = save_workout(
                exercise=workout["exercise"],
                reps=reps,
                duration_seconds=duration,
                form_score=form_score,
                started_at=workout["started_at"],
                completed_at=completed_at,
                user_id=g.current_user["id"],
                hold_seconds=hold_seconds
            )

            result = {
                "id": workout_id,
                "exercise": workout["exercise"],
                "reps": reps,
                "duration_seconds": duration,
                "form_score": round(form_score, 1),
                "hold_seconds": round(hold_seconds, 1),
                "completed_at": completed_at
            }

            active_workout = None

            return jsonify({
                "status": "success",
                "message": "Workout saved successfully.",
                "workout": result
            })

        except (ValueError, TypeError, psycopg.Error):
            app.logger.exception("Could not save workout.")
            return jsonify({
                "status": "error",
                "message": "Could not save your workout. Please try again."
            }), 500



@app.route('/workout_status')
@login_required
def workout_status():
    with _camera_state_lock:
        if (
            active_workout is None
            or active_workout.get("user_id") != g.current_user["id"]
        ):
            return jsonify({
                "active": False
            })

        workout = dict(active_workout)

    now_monotonic = time.monotonic()
    paused_total = float(
        workout.get("total_paused_seconds", 0.0)
    )

    if workout.get("paused", False):
        paused_at = workout.get("paused_at")
        if paused_at is not None:
            paused_total += max(
                0.0, now_monotonic - paused_at
            )

    duration = max(
        0,
        int(
            now_monotonic
            - workout["start_timestamp"]
            - paused_total
        )
    )

    return jsonify({
        "active": True,
        "exercise": workout["exercise"],
        "duration_seconds": duration,
        "paused": bool(workout.get("paused", False))
    })



# ==========================================================
# NEW WORKOUT HISTORY API
# ==========================================================

@app.route('/api/workouts')
@login_required
def api_workouts():
    try:
        is_admin = g.current_user['role'] == 'admin'
        user_id = g.current_user['id']

        history_data = get_workout_history(
            user_id=user_id,
            is_admin=is_admin
        )
        statistics = get_workout_statistics(
            user_id=user_id,
            is_admin=is_admin
        )

        return jsonify({
            'status': 'success',
            'workouts': history_data,
            'statistics': statistics
        })

    except Exception:
        app.logger.exception("Workout history API failed.")
        return jsonify({
            'status': 'error',
            'message': 'Unable to load workout history. Please try again.'
        }), 500


@app.route('/api/workouts/<int:workout_id>', methods=['DELETE'])
@login_required
def api_delete_workout(workout_id):
    try:
        deleted = delete_workout(
            workout_id,
            user_id=g.current_user['id'],
            is_admin=(g.current_user['role'] == 'admin')
        )

        if not deleted:
            return jsonify({
                'status': 'error',
                'message': 'Workout record not found.'
            }), 404

        return jsonify({
            'status': 'success',
            'message': 'Workout deleted successfully.'
        })

    except Exception:
        app.logger.exception("Workout deletion API failed.")
        return jsonify({
            'status': 'error',
            'message': 'Unable to delete this workout. Please try again.'
        }), 500


# ==========================================================
# APPLICATION START
# ==========================================================





# ==========================================================
# POSTUREAI ADMIN DASHBOARD AND STUDENT MANAGEMENT
# ==========================================================




@app.route("/student/profile", methods=["GET", "POST"])
@login_required
def student_profile():
    user = g.current_user

    if user.get("role") != "student":
        return redirect(url_for("admin_dashboard"))

    if request.method == "POST":
        action = request.form.get("action", "").strip()

        if action == "update_profile":
            display_name = request.form.get("display_name", "").strip()
            email = request.form.get("email", "").strip()

            try:
                update_student_profile(
                    user["id"],
                    display_name,
                    email
                )
                flash("Your profile was updated successfully.", "success")
            except ValueError as error:
                flash(str(error), "error")
            except psycopg.IntegrityError:
                flash("That email address is already used by another account.", "error")

            return redirect(url_for("student_profile"))

        if action == "change_password":
            current_password = request.form.get("current_password", "")
            new_password = request.form.get("new_password", "")
            confirm_password = request.form.get("confirm_password", "")

            if new_password != confirm_password:
                flash("The new passwords do not match.", "error")
                return redirect(url_for("student_profile"))

            try:
                change_student_password(
                    user["id"],
                    current_password,
                    new_password
                )
                flash("Your password was changed successfully.", "success")
            except ValueError as error:
                flash(str(error), "error")

            return redirect(url_for("student_profile"))

        flash("Invalid profile action.", "error")
        return redirect(url_for("student_profile"))

    with get_connection() as connection:
        profile = connection.execute(
            """
            SELECT display_name
            FROM user_profiles
            WHERE user_id = %s
            """,
            (user["id"],)
        ).fetchone()

    display_name = (
        profile["display_name"]
        if profile and profile["display_name"]
        else user["username"]
    )

    return render_template(
        "student_profile.html",
        student=user,
        display_name=display_name
    )


@app.route("/student-dashboard")
@login_required
def student_dashboard():
    user = g.current_user

    if user.get("role") == "admin":
        return redirect(url_for("admin_dashboard"))

    profile = None

    with get_connection() as connection:
        profile = connection.execute(
            """
            SELECT display_name
            FROM user_profiles
            WHERE user_id = %s
            """,
            (user["id"],)
        ).fetchone()

    display_name = (
        profile["display_name"]
        if profile and profile["display_name"]
        else user["username"]
    )

    statistics = get_workout_statistics(user_id=user["id"])

    workouts = get_workout_history(
        limit=8,
        user_id=user["id"]
    )

    return render_template(
        "student_dashboard.html",
        student=user,
        display_name=display_name,
        statistics=statistics,
        workouts=workouts
    )


@app.route("/admin")
@login_required
@admin_required
def admin_dashboard():
    students = list_students()
    totals = get_workout_statistics(is_admin=True)

    active_students = sum(1 for item in students if item["is_active"])
    inactive_students = len(students) - active_students

    with get_connection() as connection:
        rows = connection.execute("""
            SELECT w.id, w.user_id, w.exercise, w.reps,
                   w.duration_seconds, w.form_score,
                   w.completed_at, u.username,
                   p.display_name
            FROM workout_sessions w
            LEFT JOIN users u ON u.id = w.user_id
            LEFT JOIN user_profiles p ON p.user_id = w.user_id
            ORDER BY w.id DESC
            LIMIT 10
        """).fetchall()

    return render_template(
        "admin_dashboard.html",
        students=students,
        totals=totals,
        active_students=active_students,
        inactive_students=inactive_students,
        recent_workouts=[dict(row) for row in rows]
    )




@app.route("/admin/students/create", methods=["GET", "POST"])
@login_required
@admin_required
def admin_create_student():
    if request.method == "POST":
        display_name = request.form.get("display_name", "").strip()
        username = request.form.get("username", "").strip()
        email = request.form.get("email", "").strip()
        password = request.form.get("password", "")
        confirm_password = request.form.get("confirm_password", "")

        if not all((display_name, username, email, password, confirm_password)):
            flash("Please complete every field.", "error")
            return render_template("admin_create_student.html")

        if password != confirm_password:
            flash("The passwords do not match.", "error")
            return render_template("admin_create_student.html")

        try:
            create_user(
                username=username,
                email=email,
                password=password,
                role="student",
                full_name=display_name
            )
        except ValueError as error:
            flash(str(error), "error")
            return render_template("admin_create_student.html")
        except psycopg.IntegrityError:
            flash("That username or email address is already registered.", "error")
            return render_template("admin_create_student.html")

        flash("Student account created successfully.", "success")
        return redirect(url_for("admin_dashboard"))

    return render_template("admin_create_student.html")


@app.route("/admin/students/<int:student_id>")
@login_required
@admin_required
def admin_student_detail(student_id):
    student = get_user_by_id(student_id)

    if not student or student.get("role") != "student":
        flash("Student account was not found.", "error")
        return redirect(url_for("admin_dashboard"))

    with get_connection() as connection:
        profile = connection.execute("""
            SELECT display_name
            FROM user_profiles
            WHERE user_id = %s
        """, (student_id,)).fetchone()

    student["display_name"] = (
        profile["display_name"] if profile else student["username"]
    )

    statistics = get_workout_statistics(user_id=student_id)
    workouts = get_workout_history(
        limit=100,
        user_id=student_id
    )

    return render_template(
        "admin_student_detail.html",
        student=student,
        statistics=statistics,
        workouts=workouts
    )




@app.route(
    "/admin/students/<int:student_id>/profile",
    methods=["POST"]
)
@login_required
@admin_required
def admin_update_student_profile(student_id):
    student = get_user_by_id(student_id)

    if not student or student.get("role") != "student":
        flash("Student account was not found.", "error")
        return redirect(url_for("admin_dashboard"))

    display_name = request.form.get("display_name", "").strip()
    email = request.form.get("email", "").strip().lower()

    if not display_name or len(display_name) > 80:
        flash("Display name is required and must be at most 80 characters.", "error")
        return redirect(url_for(
            "admin_student_detail",
            student_id=student_id
        ))

    if (
        not email
        or len(email) > 254
        or "@" not in email
        or "." not in email.rsplit("@", 1)[-1]
    ):
        flash("Please enter a valid email address.", "error")
        return redirect(url_for(
            "admin_student_detail",
            student_id=student_id
        ))

    try:
        with get_connection() as connection:
            connection.execute(
                """
                UPDATE users
                SET email = %s
                WHERE id = %s AND role = 'student'
                """,
                (email, student_id)
            )

            connection.execute(
                """
                INSERT INTO user_profiles (
                    user_id, display_name, created_at, updated_at
                )
                VALUES (%s, %s, CURRENT_TIMESTAMP::text, CURRENT_TIMESTAMP::text)
                ON CONFLICT(user_id) DO UPDATE SET
                    display_name = excluded.display_name,
                    updated_at = CURRENT_TIMESTAMP::text
                """,
                (student_id, display_name)
            )

    except psycopg.IntegrityError:
        flash(
            "That email address is already registered to another account.",
            "error"
        )
        return redirect(url_for(
            "admin_student_detail",
            student_id=student_id
        ))

    flash("Student profile updated successfully.", "success")
    return redirect(url_for(
        "admin_student_detail",
        student_id=student_id
    ))




@app.route(
    "/admin/students/<int:student_id>/delete",
    methods=["POST"]
)
@login_required
@admin_required
def admin_delete_student(student_id):
    global camera_owner_id, camera_last_seen

    with _camera_state_lock:
        student = get_user_by_id(student_id)

        if not student or student.get("role") != "student":
            flash("Student account was not found or cannot be deleted.", "error")
            return redirect(url_for("admin_dashboard"))

        if active_workout is not None and active_workout.get("user_id") == student_id:
            flash(
                "This student has an active workout. Finish it before deleting the account.",
                "error"
            )
            return redirect(url_for(
                "admin_student_detail",
                student_id=student_id
            ))

        confirmation = request.form.get("confirm_delete", "").strip()

        if confirmation != "DELETE":
            flash("Account deletion confirmation was not accepted.", "error")
            return redirect(url_for(
                "admin_student_detail",
                student_id=student_id
            ))

        try:
            with get_connection() as connection:
                # Preserve workout history without retaining the student's identity.
                connection.execute(
                    """
                    UPDATE workout_sessions
                    SET user_id = NULL
                    WHERE user_id = %s
                    """,
                    (student_id,)
                )

                # The user_profiles row is removed automatically by ON DELETE CASCADE.
                cursor = connection.execute(
                    """
                    DELETE FROM users
                    WHERE id = %s AND role = 'student'
                    """,
                    (student_id,)
                )

                if cursor.rowcount != 1:
                    raise ValueError("Student account could not be deleted.")

        except (psycopg.IntegrityError, ValueError) as error:
            flash(
                "The account could not be deleted safely: " + str(error),
                "error"
            )
            return redirect(url_for("admin_dashboard"))

        if camera_owner_id == student_id:
            camera_owner_id = None
            camera_last_seen = None

        flash(
            "Student account deleted. Historical workouts were preserved anonymously.",
            "success"
        )
        return redirect(url_for("admin_dashboard"))


@app.route(
    "/admin/students/<int:student_id>/status",
    methods=["POST"]
)
@login_required
@admin_required
def admin_student_status(student_id):
    global camera_owner_id, camera_last_seen

    with _camera_state_lock:
        student = get_user_by_id(student_id)

        if not student or student.get("role") != "student":
            flash("Student account was not found.", "error")
            return redirect(url_for("admin_dashboard"))

        action = request.form.get("action", "").strip().lower()

        if action not in ("activate", "deactivate"):
            flash("Invalid account action.", "error")
            return redirect(url_for(
                "admin_student_detail",
                student_id=student_id
            ))

        activate = action == "activate"

        if not activate:
            if (
                active_workout is not None
                and active_workout.get("user_id") == student_id
            ):
                flash(
                    "This student has an active workout. "
                    "Finish the workout before deactivating the account.",
                    "error"
                )
                return redirect(url_for(
                    "admin_student_detail",
                    student_id=student_id
                ))

        if not set_user_active(student_id, activate):
            flash("The student account could not be updated.", "error")
            return redirect(url_for("admin_dashboard"))

        if not activate and camera_owner_id == student_id:
            camera_owner_id = None
            camera_last_seen = None

        flash(
            "Student account activated."
            if activate else "Student account deactivated.",
            "success"
        )

        return redirect(url_for(
            "admin_student_detail",
            student_id=student_id
        ))


# POSTUREAI ANALYTICS ROUTES

@app.route('/analytics')
@login_required
def analytics_page():
    return render_template('analytics.html')


@app.route('/api/analytics')
@login_required
def api_analytics():
    try:
        return jsonify({
            'status': 'success',
            'analytics': get_analytics_data(
                user_id=g.current_user['id'],
                is_admin=(g.current_user['role'] == 'admin')
            )
        })
    except Exception as error:
        app.logger.exception("Analytics API failed")
        return jsonify({
            'status': 'error',
            'message': 'Unable to load analytics data.'
        }), 500


# ==========================================================
# POSTUREAI AUTHENTICATED CHATBOT API
# ==========================================================

@app.route("/api/chatbot/message", methods=["POST"])
@login_required
def api_chatbot_message():
    user_id = int(g.current_user["id"])

    if chatbot_rate_limit_exceeded(user_id):
        return jsonify({
            "status": "error",
            "message": "Please wait before sending another message."
        }), 429

    payload = request.get_json(silent=True)

    if not isinstance(payload, dict):
        return jsonify({
            "status": "error",
            "message": "A valid JSON request is required."
        }), 400

    message = payload.get("message")

    if not isinstance(message, str) or not message.strip():
        return jsonify({
            "status": "error",
            "message": "Please enter a message."
        }), 400

    if len(message.strip()) > 1200:
        return jsonify({
            "status": "error",
            "message": "Message must not exceed 1200 characters."
        }), 400

    try:
        conversation = get_chat_history(user_id, limit=12)
        user_context = build_chatbot_user_context(g.current_user)

        answer = generate_chat_response(
            message=message,
            conversation_history=conversation,
            user_context=user_context
        )

        save_chat_message(user_id, "user", message.strip())
        save_chat_message(user_id, "assistant", answer)
        trim_chat_history(user_id, keep=100)

        return jsonify({
            "status": "success",
            "reply": answer,
            "history": get_chat_history(user_id, limit=20)
        })

    except ChatbotUnavailableError as error:
        return jsonify({
            "status": "error",
            "message": str(error),
            "error_code": "CHATBOT_UNAVAILABLE"
        }), 503

    except ChatbotResponseError as error:
        return jsonify({
            "status": "error",
            "message": str(error),
            "error_code": "CHATBOT_RESPONSE_ERROR"
        }), 502

    except Exception:
        app.logger.exception("Authenticated chatbot request failed.")

        return jsonify({
            "status": "error",
            "message": "The chatbot could not complete this request. Please try again."
        }), 500


@app.route("/api/chatbot/history", methods=["GET"])
@login_required
def api_chatbot_history():
    return jsonify({
        "status": "success",
        "history": get_chat_history(
            int(g.current_user["id"]),
            limit=50
        )
    })


@app.route("/api/chatbot/history", methods=["DELETE"])
@login_required
def api_chatbot_clear_history():
    deleted = clear_chat_history(int(g.current_user["id"]))

    return jsonify({
        "status": "success",
        "deleted_messages": deleted,
        "history": []
    })



if __name__ == '__main__':
    print("\n" + "=" * 60)
    print(" POSTUREAI - EXERCISE POSTURE ANALYSIS")
    print("=" * 60)
    print("\nOpen browser at: http://localhost:5000")
    print("Workout history database: data/postureai.db")
    print("=" * 60 + "\n")

    app.run(
        host='0.0.0.0',
        port=5000,
        debug=False,
        threaded=True
    )
