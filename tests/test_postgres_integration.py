"""Real PostgreSQL integration test for account, workout and chat persistence.

CI supplies a disposable POSTGRES test database. No production database URL
or records are used by this suite.
"""

import os
import uuid
from pathlib import Path

import psycopg
import pytest

from auth_database import create_user, authenticate_user
from chatbot_database import save_chat_message, get_chat_history, clear_chat_history
from workout_database import (
    save_workout, get_workout_history, get_workout_statistics, delete_workout
)


DATABASE_URL = os.getenv("POSTUREAI_DATABASE_URL")
if not DATABASE_URL:
    pytest.skip("POSTUREAI_DATABASE_URL is not configured.", allow_module_level=True)


@pytest.fixture(scope="module", autouse=True)
def postgres_schema():
    schema_path = Path(__file__).resolve().parents[1] / "database_migration" / "postgres_schema.sql"
    schema = schema_path.read_text(encoding="utf-8-sig")
    # Remove SQL comments line-by-line, then execute each DDL statement.
    schema = "\\n".join(
        line for line in schema.splitlines()
        if not line.lstrip().startswith("--")
    )
    sslmode = os.getenv("POSTUREAI_DB_SSLMODE", "require")
    with psycopg.connect(DATABASE_URL, sslmode=sslmode) as connection:
        for statement in schema.split(";"):
            statement = statement.strip()
            if statement:
                connection.execute(statement)
    yield


def test_postgres_auth_workout_and_chat_account_isolation():
    suffix = uuid.uuid4().hex[:12]
    first_user = create_user(
        "student_" + suffix, suffix + "@example.test",
        "Strong-test-password-123", role="student"
    )
    second_user = create_user(
        "student2_" + suffix, "other_" + suffix + "@example.test",
        "Strong-test-password-456", role="student"
    )
    workout_id = None
    try:
        authenticated = authenticate_user(
            "student_" + suffix, "Strong-test-password-123"
        )
        assert authenticated is not None
        assert authenticated["id"] == first_user
        assert "password_hash" not in authenticated

        workout_id = save_workout(
            exercise="squat", reps=8, duration_seconds=45,
            form_score=91, started_at="2026-01-01T10:00:00+00:00",
            user_id=first_user
        )
        first_history = get_workout_history(user_id=first_user)
        second_history = get_workout_history(user_id=second_user)
        assert any(row["id"] == workout_id for row in first_history)
        assert all(row["user_id"] != first_user for row in second_history)
        stats = get_workout_statistics(user_id=first_user)
        assert stats["total_workouts"] >= 1
        assert stats["total_reps"] >= 8

        save_chat_message(first_user, "user", "How is my squat form?")
        save_chat_message(first_user, "assistant", "Keep your knees aligned.")
        save_chat_message(second_user, "user", "Private second account message")

        first_chat = get_chat_history(first_user)
        second_chat = get_chat_history(second_user)
        assert [item["role"] for item in first_chat[-2:]] == ["user", "assistant"]
        assert all("Private second account" not in item["message"] for item in first_chat)
        assert all("squat form" not in item["message"] for item in second_chat)

        assert clear_chat_history(first_user) >= 2
        assert get_chat_history(first_user) == []
        assert len(get_chat_history(second_user)) == 1

        assert delete_workout(workout_id, user_id=first_user) is True
        assert all(row["id"] != workout_id for row in get_workout_history(user_id=first_user))
    finally:
        with psycopg.connect(
            DATABASE_URL, sslmode=os.getenv("POSTUREAI_DB_SSLMODE", "require")
        ) as connection:
            connection.execute("DELETE FROM users WHERE id IN (%s, %s)",
                               (first_user, second_user))
