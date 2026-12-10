"""
Database module for BASIM'S AI.
Handles SQLite storage for conversations and chat messages.
"""

import os
import logging
from pathlib import Path
import sqlite3
import uuid
import tempfile
from contextlib import closing, contextmanager
from datetime import datetime, timezone
from typing import List, Optional, Dict, Any, Generator

DEFAULT_DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "basims_ai.db")


def now_utc_iso() -> str:
    """Returns the current UTC timestamp formatted in ISO 8601 with timezone suffix."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def _is_production() -> bool:
    return bool(os.getenv("RENDER") or os.getenv("FLASK_ENV") == "production")


def get_database_path() -> str:
    """Returns the resolved SQLite database path from DATABASE_PATH or default."""
    path = os.getenv("DATABASE_PATH", "").strip()
    if _is_production() and (not path or not os.path.isabs(path)):
        raise RuntimeError("Production DATABASE_PATH must be an explicit absolute path.")
    if path:
        return os.path.abspath(path)
    return DEFAULT_DB_PATH


def migrate_legacy_database() -> bool:
    """Copy the legacy project database onto a configured persistent path once.

    This is opt-in, uses SQLite's backup API (so WAL contents are included), and
    will never replace a destination database that already exists.
    """
    enabled = os.getenv("MIGRATE_LEGACY_DATABASE", "").strip().lower() in {"1", "true", "yes"}
    destination = get_database_path()
    if not enabled or os.path.abspath(destination) == os.path.abspath(DEFAULT_DB_PATH):
        return False
    if os.path.exists(destination) or not os.path.isfile(DEFAULT_DB_PATH):
        return False

    os.makedirs(os.path.dirname(destination), exist_ok=True)
    fd, temporary_path = tempfile.mkstemp(prefix=".basims-ai-migrate-", suffix=".db", dir=os.path.dirname(destination))
    os.close(fd)
    try:
        with closing(sqlite3.connect(DEFAULT_DB_PATH, timeout=10.0)) as source, closing(
            sqlite3.connect(temporary_path)
        ) as target:
            source.backup(target)
        # Hard-link creation is atomic and fails if another worker created the
        # destination first, preserving any database that won the race.
        try:
            os.link(temporary_path, destination)
            return True
        except FileExistsError:
            return False
    finally:
        try:
            os.unlink(temporary_path)
        except FileNotFoundError:
            pass


@contextmanager
def get_db_connection(db_path: Optional[str] = None) -> Generator[sqlite3.Connection, None, None]:
    """
    Context manager that yields a configured SQLite connection
    and guarantees it is safely closed upon exit.
    """
    resolved_path = db_path or get_database_path()
    # Normal requests must never create an empty replacement if the file disappears.
    uri = Path(resolved_path).absolute().as_uri() + "?mode=rw"
    conn = sqlite3.connect(uri, uri=True, timeout=10.0)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA foreign_keys = ON;")
        conn.execute("PRAGMA busy_timeout = 5000;")
        yield conn
    finally:
        conn.close()


def init_db(db_path: Optional[str] = None) -> None:
    """Initializes the SQLite database tables and WAL journal mode if they do not exist."""
    resolved_path = db_path or get_database_path()
    if not os.path.lexists(resolved_path):
        if _is_production() and os.getenv("ALLOW_DATABASE_CREATE", "").lower() != "true":
            raise RuntimeError("Database missing; explicit ALLOW_DATABASE_CREATE=true is required to initialize it.")
        os.makedirs(os.path.dirname(os.path.abspath(resolved_path)), exist_ok=True)
        try:
            # Exclusive creation never truncates a file created by another worker.
            fd = os.open(resolved_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        except FileExistsError:
            pass
        else:
            os.close(fd)
            logging.getLogger("basims_ai").warning(
                "Created empty SQLite database at %s. Render Free storage is ephemeral; history is not persistent.",
                resolved_path,
            )
    logging.getLogger("basims_ai").info("Initializing SQLite at %s (existing files are never replaced).", resolved_path)
    with get_db_connection(resolved_path) as conn:
        cursor = conn.cursor()

        # Enable Write-Ahead Logging (WAL) for safe multi-worker concurrency
        cursor.execute("PRAGMA journal_mode = WAL;")
        cursor.execute("PRAGMA synchronous = NORMAL;")
        
        # Conversations table
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS conversations (
                id TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
        """)
        
        # Messages table
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS messages (
                id TEXT PRIMARY KEY,
                conversation_id TEXT NOT NULL,
                role TEXT NOT NULL CHECK(role IN ('user', 'assistant', 'system')),
                content TEXT NOT NULL,
                created_at TEXT NOT NULL,
                FOREIGN KEY (conversation_id) REFERENCES conversations(id) ON DELETE CASCADE
            );
        """)
        
        # Indices for optimal query performance
        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_messages_conversation_id 
            ON messages(conversation_id, created_at);
        """)
        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_conversations_updated_at 
            ON conversations(updated_at DESC);
        """)
        # Serialize additive migration across Gunicorn workers.
        cursor.execute("BEGIN IMMEDIATE")
        columns = {row[1] for row in cursor.execute("PRAGMA table_info(conversations)")}
        if "owner_id" not in columns:
            cursor.execute("ALTER TABLE conversations ADD COLUMN owner_id TEXT")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_conversations_owner_updated ON conversations(owner_id, updated_at DESC)")
        conn.commit()


def create_conversation(title: str = "New Chat", conv_id: Optional[str] = None, db_path: Optional[str] = None, owner_id: Optional[str] = None) -> Dict[str, Any]:
    """Creates a new conversation record."""
    if not conv_id:
        conv_id = str(uuid.uuid4())
    
    now = now_utc_iso()
    
    with get_db_connection(db_path) as conn:
        cursor = conn.cursor()
        cursor.execute(
            "INSERT INTO conversations (id, title, created_at, updated_at, owner_id) VALUES (?, ?, ?, ?, ?)",
            (conv_id, title.strip() or "New Chat", now, now, owner_id)
        )
        conn.commit()
    
    return {
        "id": conv_id,
        "title": title.strip() or "New Chat",
        "created_at": now,
        "updated_at": now,
        "message_count": 0
    }


def get_conversations(db_path: Optional[str] = None, owner_id: Optional[str] = None) -> List[Dict[str, Any]]:
    """Retrieves all conversations ordered by recent activity."""
    with get_db_connection(db_path) as conn:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT 
                c.id, 
                c.title, 
                c.created_at, 
                c.updated_at,
                COUNT(m.id) AS message_count,
                (SELECT content FROM messages WHERE conversation_id = c.id ORDER BY created_at DESC LIMIT 1) AS last_message
            FROM conversations c
            LEFT JOIN messages m ON c.id = m.conversation_id
            WHERE (? IS NULL OR c.owner_id = ?)
            GROUP BY c.id
            ORDER BY c.updated_at DESC
        """, (owner_id, owner_id))
        rows = cursor.fetchall()
        return [dict(row) for row in rows]


def get_conversation(conv_id: str, db_path: Optional[str] = None, owner_id: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """Retrieves a single conversation and its full message history."""
    with get_db_connection(db_path) as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT id, title, created_at, updated_at FROM conversations WHERE id = ? AND (? IS NULL OR owner_id = ?)", (conv_id, owner_id, owner_id))
        conv_row = cursor.fetchone()
        if not conv_row:
            return None
        
        conversation = dict(conv_row)
        
        cursor.execute(
            "SELECT id, conversation_id, role, content, created_at FROM messages WHERE conversation_id = ? ORDER BY created_at ASC, rowid ASC",
            (conv_id,)
        )
        messages = [dict(row) for row in cursor.fetchall()]
        conversation["messages"] = messages
        conversation["message_count"] = len(messages)
        return conversation


def conversation_belongs_to(conv_id: str, owner_id: Optional[str], db_path: Optional[str] = None) -> bool:
    """Check ownership without loading private message contents."""
    with get_db_connection(db_path) as conn:
        return conn.execute(
            "SELECT 1 FROM conversations WHERE id = ? AND (? IS NULL OR owner_id = ?)",
            (conv_id, owner_id, owner_id),
        ).fetchone() is not None


def update_conversation_title(conv_id: str, title: str, db_path: Optional[str] = None) -> bool:
    """Updates the title of a conversation."""
    now = now_utc_iso()
    with get_db_connection(db_path) as conn:
        cursor = conn.cursor()
        cursor.execute(
            "UPDATE conversations SET title = ?, updated_at = ? WHERE id = ?",
            (title.strip(), now, conv_id)
        )
        conn.commit()
        return cursor.rowcount > 0


def touch_conversation(conv_id: str, db_path: Optional[str] = None) -> None:
    """Updates the updated_at timestamp of a conversation."""
    now = now_utc_iso()
    with get_db_connection(db_path) as conn:
        cursor = conn.cursor()
        cursor.execute("UPDATE conversations SET updated_at = ? WHERE id = ?", (now, conv_id))
        conn.commit()


def delete_conversation(conv_id: str, db_path: Optional[str] = None) -> bool:
    """Deletes a conversation and all its messages (via ON DELETE CASCADE)."""
    with get_db_connection(db_path) as conn:
        cursor = conn.cursor()
        cursor.execute("DELETE FROM conversations WHERE id = ?", (conv_id,))
        conn.commit()
        return cursor.rowcount > 0


def get_message(msg_id: str, db_path: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """Retrieves a single message by ID."""
    with get_db_connection(db_path) as conn:
        cursor = conn.cursor()
        cursor.execute(
            "SELECT id, conversation_id, role, content, created_at FROM messages WHERE id = ?",
            (msg_id,)
        )
        row = cursor.fetchone()
        return dict(row) if row else None


def delete_message(msg_id: str, db_path: Optional[str] = None) -> bool:
    """Deletes a single message by ID and touches conversation timestamp."""
    with get_db_connection(db_path) as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT conversation_id FROM messages WHERE id = ?", (msg_id,))
        row = cursor.fetchone()
        if not row:
            return False
        conv_id = row["conversation_id"]
        cursor.execute("DELETE FROM messages WHERE id = ?", (msg_id,))
        now = now_utc_iso()
        cursor.execute("UPDATE conversations SET updated_at = ? WHERE id = ?", (now, conv_id))
        conn.commit()
        return cursor.rowcount > 0


def delete_last_assistant_message(conv_id: str, db_path: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """
    Deletes the most recent assistant message in a conversation.
    Returns the deleted message dict if found, or None.
    Used for safe response regeneration without duplicating user prompts.
    """
    with get_db_connection(db_path) as conn:
        cursor = conn.cursor()
        cursor.execute(
            "SELECT id, conversation_id, role, content, created_at FROM messages WHERE conversation_id = ? ORDER BY created_at DESC, rowid DESC LIMIT 1",
            (conv_id,)
        )
        row = cursor.fetchone()
        if row and row["role"] == "assistant":
            msg = dict(row)
            cursor.execute("DELETE FROM messages WHERE id = ?", (msg["id"],))
            conn.commit()
            return msg
        return None


def add_message(conv_id: str, role: str, content: str, msg_id: Optional[str] = None, db_path: Optional[str] = None) -> Dict[str, Any]:
    """Adds a message to a conversation."""
    if not msg_id:
        msg_id = str(uuid.uuid4())
    
    now = now_utc_iso()
    
    with get_db_connection(db_path) as conn:
        cursor = conn.cursor()
        cursor.execute(
            "INSERT INTO messages (id, conversation_id, role, content, created_at) VALUES (?, ?, ?, ?, ?)",
            (msg_id, conv_id, role, content, now)
        )
        cursor.execute("UPDATE conversations SET updated_at = ? WHERE id = ?", (now, conv_id))
        conn.commit()
    
    return {
        "id": msg_id,
        "conversation_id": conv_id,
        "role": role,
        "content": content,
        "created_at": now
    }


def replace_assistant_message(conv_id: str, prior_id: Optional[str], content: str) -> Dict[str, Any]:
    """Commit a replacement and removal together; any failure restores the old reply."""
    if not content or not content.strip():
        raise ValueError("Replacement response must not be empty.")
    message = {"id": str(uuid.uuid4()), "conversation_id": conv_id,
               "role": "assistant", "content": content, "created_at": now_utc_iso()}
    with get_db_connection() as conn, conn:
        conn.execute("BEGIN IMMEDIATE")
        if prior_id:
            prior = conn.execute(
                "SELECT id FROM messages WHERE id = ? AND conversation_id = ? AND role = 'assistant'",
                (prior_id, conv_id),
            ).fetchone()
            if not prior:
                raise ValueError("The response changed before regeneration completed.")
        conn.execute(
            "INSERT INTO messages (id, conversation_id, role, content, created_at) VALUES (?, ?, ?, ?, ?)",
            tuple(message[key] for key in ("id", "conversation_id", "role", "content", "created_at")),
        )
        if prior_id:
            conn.execute("DELETE FROM messages WHERE id = ?", (prior_id,))
        conn.execute("UPDATE conversations SET updated_at = ? WHERE id = ?", (message["created_at"], conv_id))
    return message


def get_messages(conv_id: str, limit: Optional[int] = None, db_path: Optional[str] = None) -> List[Dict[str, Any]]:
    """Retrieves messages for a conversation, optionally limited to the most recent N, preserving chronological order."""
    with get_db_connection(db_path) as conn:
        cursor = conn.cursor()
        if limit:
            cursor.execute("""
                SELECT id, conversation_id, role, content, created_at 
                FROM (
                    SELECT id, conversation_id, role, content, created_at, rowid
                    FROM messages 
                    WHERE conversation_id = ? 
                    ORDER BY created_at DESC, rowid DESC
                    LIMIT ?
                ) ORDER BY created_at ASC, rowid ASC
            """, (conv_id, limit))
        else:
            cursor.execute(
                "SELECT id, conversation_id, role, content, created_at FROM messages WHERE conversation_id = ? ORDER BY created_at ASC, rowid ASC",
                (conv_id,)
            )
        return [dict(row) for row in cursor.fetchall()]
