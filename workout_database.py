from datetime import datetime

from database import get_connection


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
                form_score, hold_seconds, started_at,
                completed_at, created_at
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
            RETURNING id
        """, (
            int(user_id), exercise, reps, duration_seconds,
            form_score, hold_seconds, started_at,
            completed_at, created_at
        ))

        return cursor.fetchone()["id"]


def _scope_clause(user_id=None, is_admin=False):
    if is_admin:
        return "", ()

    if user_id is None:
        return " WHERE 1 = 0", ()

    return " WHERE user_id = %s", (int(user_id),)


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
            LIMIT %s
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
    if not is_admin and user_id is None:
        return False

    with get_connection() as connection:
        cursor = connection.execute(
            """
            DELETE FROM workout_sessions
            WHERE id = %s
            """ + (
                " AND user_id = %s" if not is_admin else ""
            ),
            (
                (int(workout_id), int(user_id))
                if not is_admin
                else (int(workout_id),)
            )
        )

        return cursor.rowcount > 0
