import re
from datetime import datetime, timezone

from werkzeug.security import generate_password_hash, check_password_hash
from database import get_connection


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
            )
            VALUES (%s, %s, %s, %s, 1, %s)
            RETURNING id
        """, (username, email, password_hash, role, now))

        user_id = cursor.fetchone()["id"]

        connection.execute("""
            INSERT INTO user_profiles (
                user_id, display_name, created_at, updated_at
            )
            VALUES (%s, %s, %s, %s)
        """, (user_id, str(full_name).strip(), now, now))

        return user_id


def authenticate_user(username_or_email, password):
    identifier = str(username_or_email).strip()

    with get_connection() as connection:
        user = connection.execute("""
            SELECT id, username, email, password_hash,
                   role, is_active, created_at
            FROM users
            WHERE LOWER(username) = LOWER(%s)
               OR LOWER(email) = LOWER(%s)
            LIMIT 1
        """, (identifier, identifier)).fetchone()

        if not user or not user["is_active"]:
            return None

        if not check_password_hash(user["password_hash"], password):
            return None

        connection.execute("""
            UPDATE users
            SET last_login = %s
            WHERE id = %s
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
            WHERE id = %s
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
            SET is_active = %s
            WHERE id = %s AND role = 'student'
        """, (1 if active else 0, int(user_id)))

        return cursor.rowcount > 0


def update_student_profile(user_id, display_name, email):
    display_name = str(display_name).strip()
    email = str(email).strip().lower()

    if not display_name or len(display_name) > 80:
        raise ValueError(
            "Display name is required and must be at most 80 characters."
        )

    if len(email) > 254 or not re.match(
        r"^[^@\s]+@[^@\s]+\.[^@\s]+$", email
    ):
        raise ValueError("Enter a valid email address.")

    now = datetime.now(timezone.utc).isoformat()

    with get_connection() as connection:
        student = connection.execute("""
            SELECT id
            FROM users
            WHERE id = %s AND role = 'student'
        """, (int(user_id),)).fetchone()

        if not student:
            raise ValueError("Student account was not found.")

        connection.execute("""
            UPDATE users
            SET email = %s
            WHERE id = %s AND role = 'student'
        """, (email, int(user_id)))

        connection.execute("""
            INSERT INTO user_profiles (
                user_id, display_name, created_at, updated_at
            )
            VALUES (%s, %s, %s, %s)
            ON CONFLICT (user_id) DO UPDATE SET
                display_name = EXCLUDED.display_name,
                updated_at = EXCLUDED.updated_at
        """, (int(user_id), display_name, now, now))

    return True


def change_student_password(user_id, current_password, new_password):
    if not current_password:
        raise ValueError("Enter your current password.")

    if len(new_password) < 10:
        raise ValueError("Your new password must contain at least 10 characters.")

    with get_connection() as connection:
        student = connection.execute("""
            SELECT password_hash
            FROM users
            WHERE id = %s AND role = 'student'
        """, (int(user_id),)).fetchone()

        if not student:
            raise ValueError("Student account was not found.")

        if not check_password_hash(
            student["password_hash"], current_password
        ):
            raise ValueError("Your current password is incorrect.")

        new_hash = generate_password_hash(new_password)

        connection.execute("""
            UPDATE users
            SET password_hash = %s
            WHERE id = %s AND role = 'student'
        """, (new_hash, int(user_id)))

    return True
