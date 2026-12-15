import sqlite3
import json
from pathlib import Path

SOURCE = Path("backups/postureai-before-migration-20261215-023637.db")
OUTPUT = Path("database_migration")

TABLES = [
    "users",
    "user_profiles",
    "workout_sessions",
    "chatbot_messages",
]

def main():
    if not SOURCE.exists():
        raise FileNotFoundError(f"Backup not found: {SOURCE}")

    OUTPUT.mkdir(parents=True, exist_ok=True)

    connection = sqlite3.connect(
        f"file:{SOURCE.resolve().as_posix()}?mode=ro",
        uri=True
    )
    connection.row_factory = sqlite3.Row

    integrity = connection.execute(
        "PRAGMA integrity_check"
    ).fetchone()[0]

    if integrity != "ok":
        raise RuntimeError(f"SQLite integrity check failed: {integrity}")

    manifest = {
        "source": str(SOURCE),
        "integrity": integrity,
        "tables": {},
        "total_records": 0,
    }

    try:
        for table in TABLES:
            rows = connection.execute(
                f'SELECT * FROM "{table}" ORDER BY id'
            ).fetchall()

            records = [dict(row) for row in rows]

            output_file = OUTPUT / f"{table}.json"

            with output_file.open("w", encoding="utf-8") as file:
                json.dump(
                    records,
                    file,
                    ensure_ascii=False,
                    indent=2
                )

            manifest["tables"][table] = {
                "records": len(records),
                "file": output_file.name,
            }

            manifest["total_records"] += len(records)

            print(f"{table}: {len(records)} records exported")

        manifest_file = OUTPUT / "manifest.json"

        with manifest_file.open("w", encoding="utf-8") as file:
            json.dump(manifest, file, indent=2)

        print("\n========== EXPORT COMPLETE ==========")
        print("Total records:", manifest["total_records"])
        print("SQLite integrity:", integrity)
        print("Output folder:", OUTPUT.resolve())

    finally:
        connection.close()

if __name__ == "__main__":
    main()
