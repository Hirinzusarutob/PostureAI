"""Unit tests for account validation and workout ownership scoping."""

import pytest

from auth_database import create_user, update_student_profile, change_student_password
from workout_database import _scope_clause


@pytest.mark.parametrize(
    ("user_id", "is_admin", "expected_sql", "expected_params"),
    [
        (17, False, " WHERE user_id = %s", (17,)),
        (None, False, " WHERE 1 = 0", ()),
        (None, True, "", ()),
        (17, True, "", ()),
    ],
)
def test_workout_queries_are_scoped_by_account_role(
    user_id, is_admin, expected_sql, expected_params
):
    sql, params = _scope_clause(user_id=user_id, is_admin=is_admin)
    assert sql == expected_sql
    assert params == expected_params


@pytest.mark.parametrize(
    ("username", "email", "password", "role"),
    [
        ("ab", "valid@example.com", "long-password-123", "student"),
        ("validuser", "not-an-email", "long-password-123", "student"),
        ("validuser", "valid@example.com", "short", "student"),
        ("validuser", "valid@example.com", "long-password-123", "superuser"),
    ],
)
def test_create_user_rejects_invalid_input_before_database_access(
    monkeypatch, username, email, password, role
):
    def unexpected_database_access():
        pytest.fail("Database must not be accessed for invalid input.")

    monkeypatch.setattr("auth_database.get_connection", unexpected_database_access)
    with pytest.raises(ValueError):
        create_user(username, email, password, role=role)


@pytest.mark.parametrize(
    ("display_name", "email"),
    [
        ("", "valid@example.com"),
        ("x" * 81, "valid@example.com"),
        ("Student", "invalid-email"),
    ],
)
def test_profile_update_rejects_invalid_input_before_database_access(
    monkeypatch, display_name, email
):
    def unexpected_database_access():
        pytest.fail("Database must not be accessed for invalid input.")

    monkeypatch.setattr("auth_database.get_connection", unexpected_database_access)
    with pytest.raises(ValueError):
        update_student_profile(5, display_name, email)


def test_password_change_rejects_weak_password_before_database_access(
    monkeypatch,
):
    def unexpected_database_access():
        pytest.fail("Database must not be accessed for invalid input.")

    monkeypatch.setattr("auth_database.get_connection", unexpected_database_access)
    with pytest.raises(ValueError):
        change_student_password(5, "current-password", "weak")
