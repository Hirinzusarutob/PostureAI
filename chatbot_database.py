from datetime import datetime, timezone

from database import get_connection


def save_chat_message(user_id, role, message):
    if role not in ("user", "assistant"):
        raise ValueError("Invalid chatbot message role.")

    if not isinstance(message, str) or not message.strip():
        raise ValueError("Chat message cannot be empty.")

    if len(message) > 6000:
        raise ValueError("Chat message exceeds the storage limit.")

    timestamp = datetime.now(timezone.utc).isoformat()

    with get_connection() as connection:
        cursor = connection.execute("""
            INSERT INTO chatbot_messages (
                user_id, role, message, created_at
            )
            VALUES (%s, %s, %s, %s)
            RETURNING id
        """, (int(user_id), role, message.strip(), timestamp))

        return cursor.fetchone()["id"]


def get_chat_history(user_id, limit=20):
    limit = max(1, min(int(limit), 50))

    with get_connection() as connection:
        rows = connection.execute("""
            SELECT id, role, message, created_at
            FROM chatbot_messages
            WHERE user_id = %s
            ORDER BY id DESC
            LIMIT %s
        """, (int(user_id), limit)).fetchall()

    return [dict(row) for row in reversed(rows)]


def clear_chat_history(user_id):
    with get_connection() as connection:
        cursor = connection.execute("""
            DELETE FROM chatbot_messages
            WHERE user_id = %s
        """, (int(user_id),))

        return cursor.rowcount


def trim_chat_history(user_id, keep=100):
    keep = max(20, min(int(keep), 500))

    with get_connection() as connection:
        connection.execute("""
            DELETE FROM chatbot_messages
            WHERE user_id = %s
              AND id NOT IN (
                  SELECT id
                  FROM chatbot_messages
                  WHERE user_id = %s
                  ORDER BY id DESC
                  LIMIT %s
              )
        """, (int(user_id), int(user_id), keep))
