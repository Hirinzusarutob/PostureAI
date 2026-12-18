"""Regression tests for workout transitions and per-account persistence queries."""

from exercises.advanced_analyzers import SideLungeAnalyzer
import chatbot_database
import workout_database


def _pose_for_side_lunge(left_knee_bent=False):
    points = {
        23: (0.20, 0.25, 0.0, 0.99), 25: (0.20, 0.50, 0.0, 0.99),
        27: (0.20, 0.75, 0.0, 0.99), 24: (0.70, 0.25, 0.0, 0.99),
        26: (0.70, 0.50, 0.0, 0.99), 28: (0.70, 0.75, 0.0, 0.99),
    }
    if left_knee_bent:
        points[27] = (0.40, 0.50, 0.0, 0.99)
    return points


def test_side_lunge_counts_one_full_bend_and_return(monkeypatch):
    clock = iter([10.0, 10.5])
    monkeypatch.setattr("exercises.advanced_analyzers.time.monotonic",
                        lambda: next(clock))
    analyzer = SideLungeAnalyzer()

    down = analyzer.analyze(_pose_for_side_lunge(left_knee_bent=True))
    up = analyzer.analyze(_pose_for_side_lunge())

    assert down["rep_count"] == 0
    assert up["rep_count"] == 1
    assert up["stage"] == "ready"


class _Cursor:
    def __init__(self, rows=None, rowcount=0):
        self._rows = rows or []
        self.rowcount = rowcount

    def fetchall(self):
        return self._rows


class _Connection:
    def __init__(self, rows=None, rowcount=0):
        self.calls = []
        self.rows = rows or []
        self.rowcount = rowcount

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def execute(self, sql, params=()):
        self.calls.append((" ".join(sql.split()), params))
        return _Cursor(self.rows, self.rowcount)


def test_chat_history_query_is_scoped_to_requested_user(monkeypatch):
    connection = _Connection(rows=[
        {"id": 1, "role": "user", "message": "hello", "created_at": "now"}
    ])
    monkeypatch.setattr(chatbot_database, "get_connection", lambda: connection)

    history = chatbot_database.get_chat_history(42)

    assert len(history) == 1
    sql, params = connection.calls[0]
    assert "WHERE user_id = %s" in sql
    assert params == (42, 20)


def test_chat_clear_deletes_only_requested_users_messages(monkeypatch):
    connection = _Connection(rowcount=3)
    monkeypatch.setattr(chatbot_database, "get_connection", lambda: connection)

    deleted = chatbot_database.clear_chat_history(9)

    sql, params = connection.calls[0]
    assert deleted == 3
    assert "DELETE FROM chatbot_messages WHERE user_id = %s" in sql
    assert params == (9,)


def test_workout_delete_is_scoped_to_student_unless_admin(monkeypatch):
    connection = _Connection(rowcount=1)
    monkeypatch.setattr(workout_database, "get_connection", lambda: connection)

    assert workout_database.delete_workout(7, user_id=12) is True
    sql, params = connection.calls[0]
    assert "AND user_id = %s" in sql
    assert params == (7, 12)

    admin_connection = _Connection(rowcount=1)
    monkeypatch.setattr(workout_database, "get_connection",
                        lambda: admin_connection)
    assert workout_database.delete_workout(7, is_admin=True) is True
    admin_sql, admin_params = admin_connection.calls[0]
    assert "AND user_id = %s" not in admin_sql
    assert admin_params == (7,)
