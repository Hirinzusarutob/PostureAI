import sqlite3
from pathlib import Path
from datetime import datetime, timezone

DATABASE_PATH = Path(__file__).resolve().parent / "data" / "postureai.db"


def get_chat_connection():
    DATABASE_PATH.parent.mkdir(parents=True, exist_ok=True)

    connection = sqlite3.connect(
        str(DATABASE_PATH),
        timeout=15
    )
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def initialize_chatbot_database():
    with get_chat_connection() as connection:
        connection.execute("""
            CREATE TABLE IF NOT EXISTS chatbot_messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                role TEXT NOT NULL CHECK(role IN ('user', 'assistant')),
                message TEXT NOT NULL,
                created_at TEXT NOT NULL,
                FOREIGN KEY(user_id)
                    REFERENCES users(id)
                    ON DELETE CASCADE
            )
        """)

        connection.execute("""
            CREATE INDEX IF NOT EXISTS
            idx_chatbot_messages_user_created
            ON chatbot_messages(user_id, created_at, id)
        """)


def save_chat_message(user_id, role, message):
    if role not in ("user", "assistant"):
        raise ValueError("Invalid chatbot message role.")

    if not isinstance(message, str) or not message.strip():
        raise ValueError("Chat message cannot be empty.")

    if len(message) > 6000:
        raise ValueError("Chat message exceeds the storage limit.")

    timestamp = datetime.now(timezone.utc).isoformat()

    with get_chat_connection() as connection:
        cursor = connection.execute("""
            INSERT INTO chatbot_messages (
                user_id, role, message, created_at
            )
            VALUES (?, ?, ?, ?)
        """, (
            int(user_id),
            role,
            message.strip(),
            timestamp
        ))

        return cursor.lastrowid


def get_chat_history(user_id, limit=20):
    limit = max(1, min(int(limit), 50))

    with get_chat_connection() as connection:
        rows = connection.execute("""
            SELECT id, role, message, created_at
            FROM chatbot_messages
            WHERE user_id = ?
            ORDER BY id DESC
            LIMIT ?
        """, (int(user_id), limit)).fetchall()

    return [
        dict(row)
        for row in reversed(rows)
    ]


def clear_chat_history(user_id):
    with get_chat_connection() as connection:
        cursor = connection.execute("""
            DELETE FROM chatbot_messages
            WHERE user_id = ?
        """, (int(user_id),))

        return cursor.rowcount


def trim_chat_history(user_id, keep=100):
    keep = max(20, min(int(keep), 500))

    with get_chat_connection() as connection:
        connection.execute("""
            DELETE FROM chatbot_messages
            WHERE user_id = ?
              AND id NOT IN (
                  SELECT id
                  FROM chatbot_messages
                  WHERE user_id = ?
                  ORDER BY id DESC
                  LIMIT ?
              )
        """, (int(user_id), int(user_id), keep))
