import sqlite3
from pathlib import Path
from datetime import datetime

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
DATABASE_PATH = DATA_DIR / "postureai.db"


def get_connection():
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(str(DATABASE_PATH), timeout=15)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def initialize_database():
    with get_connection() as connection:
        connection.execute("""
            CREATE TABLE IF NOT EXISTS workout_sessions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                exercise TEXT NOT NULL,
                reps INTEGER NOT NULL DEFAULT 0,
                duration_seconds INTEGER NOT NULL DEFAULT 0,
                form_score REAL NOT NULL DEFAULT 0,
                hold_seconds REAL NOT NULL DEFAULT 0,
                started_at TEXT NOT NULL,
                completed_at TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
        """)

        columns = {
            row["name"]
            for row in connection.execute(
                "PRAGMA table_info(workout_sessions)"
            ).fetchall()
        }

        if "user_id" not in columns:
            connection.execute("""
                ALTER TABLE workout_sessions
                ADD COLUMN user_id INTEGER REFERENCES users(id)
            """)

        if "hold_seconds" not in columns:
            connection.execute("""
                ALTER TABLE workout_sessions
                ADD COLUMN hold_seconds REAL NOT NULL DEFAULT 0
            """)

        connection.execute("""
            CREATE INDEX IF NOT EXISTS idx_workout_completed_at
            ON workout_sessions(completed_at)
        """)

        connection.execute("""
            CREATE INDEX IF NOT EXISTS idx_workouts_user_completed
            ON workout_sessions(user_id, completed_at)
        """)


def save_workout(
    exercise,
    reps,
    duration_seconds,
    form_score,
    started_at,
    completed_at=None,
    user_id=None,
    hold_seconds=0
):
    if user_id is None:
        raise ValueError("A logged-in user is required to save a workout.")

    if not exercise or not isinstance(exercise, str):
        raise ValueError("A valid exercise name is required.")

    reps = max(0, int(reps))
    duration_seconds = max(0, int(duration_seconds))
    form_score = max(0.0, min(100.0, float(form_score)))
    hold_seconds = max(0.0, float(hold_seconds))

    completed_at = completed_at or datetime.now().astimezone().isoformat()
    created_at = datetime.now().astimezone().isoformat()

    with get_connection() as connection:
        cursor = connection.execute("""
            INSERT INTO workout_sessions (
                user_id, exercise, reps, duration_seconds,
                form_score, hold_seconds, started_at, completed_at, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            int(user_id), exercise, reps, duration_seconds,
            form_score, hold_seconds, started_at, completed_at, created_at
        ))

        return cursor.lastrowid


def _scope_clause(user_id=None, is_admin=False):
    if is_admin:
        return "", ()

    if user_id is None:
        return " WHERE 1 = 0", ()

    return " WHERE user_id = ?", (int(user_id),)


def get_workout_history(limit=100, user_id=None, is_admin=False):
    limit = max(1, min(500, int(limit)))
    where, params = _scope_clause(user_id, is_admin)

    with get_connection() as connection:
        rows = connection.execute(f"""
            SELECT id, user_id, exercise, reps, duration_seconds,
                   form_score, hold_seconds, started_at, completed_at
            FROM workout_sessions
            {where}
            ORDER BY id DESC
            LIMIT ?
        """, (*params, limit)).fetchall()

        return [dict(row) for row in rows]


def get_workout_statistics(user_id=None, is_admin=False):
    where, params = _scope_clause(user_id, is_admin)

    with get_connection() as connection:
        row = connection.execute(f"""
            SELECT COUNT(*) AS total_workouts,
                   COALESCE(SUM(reps), 0) AS total_reps,
                   COALESCE(SUM(duration_seconds), 0) AS total_seconds,
                   COALESCE(AVG(form_score), 0) AS average_form_score,
                   COALESCE(MAX(reps), 0) AS personal_best_reps
            FROM workout_sessions
            {where}
        """, params).fetchone()

        return dict(row)


def delete_workout(workout_id, user_id=None, is_admin=False):
    where, params = _scope_clause(user_id, is_admin)

    if not is_admin and user_id is None:
        return False

    with get_connection() as connection:
        cursor = connection.execute(
            f"DELETE FROM workout_sessions WHERE id = ?"
            + (" AND user_id = ?" if not is_admin else ""),
            (int(workout_id), int(user_id))
            if not is_admin else (int(workout_id),)
        )

        return cursor.rowcount > 0


initialize_database()
