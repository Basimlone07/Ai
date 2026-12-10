"""Read-only storage and retention preview. Never loads dotenv or deletes data."""

import argparse
from contextlib import closing
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import sqlite3


def retention_report(database_path, days=30, now=None):
    """Count conversations inactive beyond the window, without returning content."""
    if isinstance(days, bool) or not isinstance(days, int) or not 1 <= days <= 36500:
        raise ValueError("Retention days must be an integer between 1 and 36500.")
    path = Path(database_path).resolve(strict=True)
    instant = now or datetime.now(timezone.utc)
    cutoff = (instant - timedelta(days=days)).isoformat()
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as conn:
        conn.execute("PRAGMA query_only = ON")
        conversations = conn.execute("SELECT COUNT(*) FROM conversations").fetchone()[0]
        messages = conn.execute("SELECT COUNT(*) FROM messages").fetchone()[0]
        eligible = conn.execute(
            "SELECT COUNT(*) FROM conversations WHERE julianday(updated_at) < julianday(?)",
            (cutoff,),
        ).fetchone()[0]
        invalid_dates = conn.execute(
            "SELECT COUNT(*) FROM conversations WHERE julianday(updated_at) IS NULL"
        ).fetchone()[0]
    sizes = {suffix or "database": Path(str(path) + suffix).stat().st_size
             for suffix in ("", "-wal", "-shm") if Path(str(path) + suffix).exists()}
    return {"database_path": str(path), "bytes": sizes, "retention_days": days,
            "conversations": conversations, "messages": messages,
            "inactive_conversations": eligible, "unrecognized_dates": invalid_dates,
            "preview_only": True, "deleted": 0}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", required=True, help="Explicit existing SQLite path")
    parser.add_argument("--retention-days", type=int,
                        default=os.environ.get("CONVERSATION_RETENTION_DAYS", "30"))
    args = parser.parse_args()
    try:
        report = retention_report(args.database, args.retention_days)
    except (OSError, ValueError, sqlite3.Error):
        parser.exit(1, "Storage preview failed: check path, schema, permissions and retention days.\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
