import sqlite3
from pathlib import Path
from datetime import date, timedelta

DATABASE_PATH = Path(__file__).resolve().parent / "data" / "postureai.db"


def get_analytics_data(user_id=None, is_admin=False):
    today = date.today()
    dates = [
        (today - timedelta(days=i)).isoformat()
        for i in range(6, -1, -1)
    ]

    if is_admin:
        scope_sql = ""
        scope_params = ()
    elif user_id is not None:
        scope_sql = " WHERE user_id = ?"
        scope_params = (int(user_id),)
    else:
        scope_sql = " WHERE 1 = 0"
        scope_params = ()

    daily_condition = (
        "WHERE substr(completed_at, 1, 10) >= ?"
        + (" AND user_id = ?" if not is_admin else "")
    )
    daily_params = (dates[0],)
    if not is_admin and user_id is not None:
        daily_params += (int(user_id),)
    elif not is_admin:
        daily_condition += " AND 1 = 0"

    with sqlite3.connect(str(DATABASE_PATH), timeout=15) as connection:
        connection.row_factory = sqlite3.Row

        totals = connection.execute(f"""
            SELECT COUNT(*) AS total_workouts,
                   COALESCE(SUM(reps), 0) AS total_reps,
                   COALESCE(SUM(duration_seconds), 0) AS total_seconds,
                   COALESCE(AVG(form_score), 0) AS average_form_score,
                   COALESCE(MAX(reps), 0) AS personal_best_reps
            FROM workout_sessions
            {scope_sql}
        """, scope_params).fetchone()

        daily_rows = connection.execute(f"""
            SELECT substr(completed_at, 1, 10) AS workout_date,
                   COUNT(*) AS workouts,
                   COALESCE(SUM(reps), 0) AS reps,
                   COALESCE(SUM(duration_seconds), 0) AS seconds
            FROM workout_sessions
            {daily_condition}
            GROUP BY workout_date
            ORDER BY workout_date
        """, daily_params).fetchall()

        exercise_rows = connection.execute(f"""
            SELECT exercise,
                   COUNT(*) AS workouts,
                   COALESCE(SUM(reps), 0) AS reps,
                   COALESCE(AVG(form_score), 0) AS average_form
            FROM workout_sessions
            {scope_sql}
            GROUP BY exercise
            ORDER BY reps DESC, workouts DESC
        """, scope_params).fetchall()

        recent_rows = connection.execute(f"""
            SELECT id, exercise, reps, form_score, completed_at
            FROM workout_sessions
            {scope_sql}
            ORDER BY id DESC
            LIMIT 15
        """, scope_params).fetchall()

    daily_lookup = {
        row["workout_date"]: dict(row)
        for row in daily_rows
    }

    daily = [
        {
            "date": day,
            "workouts": daily_lookup.get(day, {}).get("workouts", 0),
            "reps": daily_lookup.get(day, {}).get("reps", 0),
            "seconds": daily_lookup.get(day, {}).get("seconds", 0)
        }
        for day in dates
    ]

    return {
        "totals": dict(totals),
        "daily": daily,
        "exercises": [dict(row) for row in exercise_rows],
        "recent": [dict(row) for row in recent_rows]
    }
