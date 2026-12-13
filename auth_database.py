import sqlite3
import re
from pathlib import Path
from datetime import datetime, timezone
from werkzeug.security import generate_password_hash, check_password_hash

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
DATABASE_PATH = DATA_DIR / "postureai.db"


def get_connection():
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(str(DATABASE_PATH), timeout=15)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def initialize_auth_database():
    with get_connection() as connection:
        connection.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL COLLATE NOCASE UNIQUE,
                email TEXT NOT NULL COLLATE NOCASE UNIQUE,
                password_hash TEXT NOT NULL,
                role TEXT NOT NULL DEFAULT 'student'
                    CHECK(role IN ('admin', 'student')),
                is_active INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL,
                last_login TEXT
            )
        """)

        connection.execute("""
            CREATE TABLE IF NOT EXISTS user_profiles (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL UNIQUE,
                display_name TEXT DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                FOREIGN KEY(user_id) REFERENCES users(id)
                    ON DELETE CASCADE
            )
        """)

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
                created_at TEXT NOT NULL,
                user_id INTEGER REFERENCES users(id)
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

        connection.execute("""
            CREATE INDEX IF NOT EXISTS idx_workouts_user_completed
            ON workout_sessions(user_id, completed_at)
        """)

        connection.execute("""
            CREATE INDEX IF NOT EXISTS idx_users_role
            ON users(role)
        """)


def create_user(username, email, password, role="student", full_name=""):
    username = str(username).strip()
    email = str(email).strip().lower()
    role = str(role).strip().lower()

    if len(username) < 3 or len(username) > 40:
        raise ValueError("Username must contain 3 to 40 characters.")

    if not email or "@" not in email:
        raise ValueError("Enter a valid email address.")

    if len(password) < 10:
        raise ValueError("Password must contain at least 10 characters.")

    if role not in ("admin", "student"):
        raise ValueError("Invalid account role.")

    password_hash = generate_password_hash(password)
    now = datetime.now(timezone.utc).isoformat()

    with get_connection() as connection:
        cursor = connection.execute("""
            INSERT INTO users (
                username, email, password_hash, role,
                is_active, created_at
            ) VALUES (?, ?, ?, ?, 1, ?)
        """, (username, email, password_hash, role, now))

        user_id = cursor.lastrowid

        connection.execute("""
            INSERT INTO user_profiles (
                user_id, display_name, created_at, updated_at
            ) VALUES (?, ?, ?, ?)
        """, (
            user_id,
            str(full_name).strip(),
            now,
            now
        ))

        return user_id


def authenticate_user(username_or_email, password):
    identifier = str(username_or_email).strip()

    with get_connection() as connection:
        user = connection.execute("""
            SELECT id, username, email, password_hash,
                   role, is_active, created_at
            FROM users
            WHERE username = ? COLLATE NOCASE
               OR email = ? COLLATE NOCASE
            LIMIT 1
        """, (identifier, identifier)).fetchone()

        if not user or not user["is_active"]:
            return None

        if not check_password_hash(user["password_hash"], password):
            return None

        connection.execute("""
            UPDATE users SET last_login = ?
            WHERE id = ?
        """, (datetime.now(timezone.utc).isoformat(), user["id"]))

        result = dict(user)
        result.pop("password_hash", None)
        result.pop("is_active", None)
        return result


def get_user_by_id(user_id):
    with get_connection() as connection:
        row = connection.execute("""
            SELECT id, username, email, role, is_active, created_at
            FROM users
            WHERE id = ?
        """, (int(user_id),)).fetchone()

        return dict(row) if row else None


def list_students():
    with get_connection() as connection:
        rows = connection.execute("""
            SELECT u.id, u.username, u.email, u.is_active,
                   u.created_at, u.last_login,
                   p.display_name AS full_name
            FROM users u
            LEFT JOIN user_profiles p ON p.user_id = u.id
            WHERE u.role = 'student'
            ORDER BY u.created_at DESC
        """).fetchall()

        return [dict(row) for row in rows]


def set_user_active(user_id, active):
    with get_connection() as connection:
        cursor = connection.execute("""
            UPDATE users
            SET is_active = ?
            WHERE id = ? AND role = 'student'
        """, (1 if active else 0, int(user_id)))

        return cursor.rowcount > 0


initialize_auth_database()


def update_student_profile(user_id, display_name, email):
    display_name = str(display_name).strip()
    email = str(email).strip().lower()

    if not display_name or len(display_name) > 80:
        raise ValueError("Display name is required and must be at most 80 characters.")

    if len(email) > 254 or not re.match(
        r"^[^@\s]+@[^@\s]+\.[^@\s]+$",
        email
    ):
        raise ValueError("Enter a valid email address.")

    with get_connection() as connection:
        student = connection.execute(
            "SELECT id FROM users WHERE id = ? AND role = 'student'",
            (int(user_id),)
        ).fetchone()

        if not student:
            raise ValueError("Student account was not found.")

        connection.execute(
            "UPDATE users SET email = ? WHERE id = ? AND role = 'student'",
            (email, int(user_id))
        )

        connection.execute(
            """
            INSERT INTO user_profiles (
                user_id, display_name, created_at, updated_at
            )
            VALUES (?, ?, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)
            ON CONFLICT(user_id) DO UPDATE SET
                display_name = excluded.display_name,
                updated_at = CURRENT_TIMESTAMP
            """,
            (int(user_id), display_name)
        )

    return True


def change_student_password(user_id, current_password, new_password):
    if not current_password:
        raise ValueError("Enter your current password.")

    if len(new_password) < 10:
        raise ValueError("Your new password must contain at least 10 characters.")

    with get_connection() as connection:
        student = connection.execute(
            """
            SELECT password_hash
            FROM users
            WHERE id = ? AND role = 'student'
            """,
            (int(user_id),)
        ).fetchone()

        if not student:
            raise ValueError("Student account was not found.")

        if not check_password_hash(
            student["password_hash"],
            current_password
        ):
            raise ValueError("Your current password is incorrect.")

        new_hash = generate_password_hash(new_password)

        connection.execute(
            """
            UPDATE users
            SET password_hash = ?
            WHERE id = ? AND role = 'student'
            """,
            (new_hash, int(user_id))
        )

    return True
