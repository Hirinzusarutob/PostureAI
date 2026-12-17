import os
from pathlib import Path

import psycopg
from psycopg.rows import dict_row
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent

# Load local environment variables from .env.
# Render will use its configured environment variables.
load_dotenv(BASE_DIR / ".env")


def get_connection():
    database_url = os.getenv("POSTUREAI_DATABASE_URL")

    if not database_url:
        raise RuntimeError(
            "POSTUREAI_DATABASE_URL is not configured."
        )

    return psycopg.connect(
        database_url,
        row_factory=dict_row,
        connect_timeout=15,
        sslmode="require"
    )
