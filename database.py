"""
Database module for BASIM'S AI.
Handles SQLite storage for conversations and chat messages.
"""

import os
import sqlite3
import uuid
from datetime import datetime
from typing import List, Optional, Dict, Any

DEFAULT_DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "basims_ai.db")


def get_database_path() -> str:
    """Returns the resolved SQLite database path from DATABASE_PATH or default."""
    path = os.getenv("DATABASE_PATH", "").strip()
    if path:
        return os.path.abspath(path)
    return DEFAULT_DB_PATH


def get_db_connection(db_path: Optional[str] = None) -> sqlite3.Connection:
    """Creates a connection to the SQLite database with Row factory."""
    resolved_path = db_path or get_database_path()
    # Ensure parent directory exists (e.g. if mounted to persistent volume on Render)
    parent_dir = os.path.dirname(resolved_path)
    if parent_dir and not os.path.exists(parent_dir):
        os.makedirs(parent_dir, exist_ok=True)
        
    conn = sqlite3.connect(resolved_path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def init_db(db_path: Optional[str] = None) -> None:
    """Initializes the SQLite database tables if they do not exist."""
    with get_db_connection(db_path) as conn:
        cursor = conn.cursor()
        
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
        conn.commit()


def create_conversation(title: str = "New Chat", conv_id: Optional[str] = None, db_path: Optional[str] = None) -> Dict[str, Any]:
    """Creates a new conversation record."""
    if not conv_id:
        conv_id = str(uuid.uuid4())
    
    now = datetime.utcnow().isoformat() + "Z"
    
    with get_db_connection(db_path) as conn:
        cursor = conn.cursor()
        cursor.execute(
            "INSERT INTO conversations (id, title, created_at, updated_at) VALUES (?, ?, ?, ?)",
            (conv_id, title.strip() or "New Chat", now, now)
        )
        conn.commit()
    
    return {
        "id": conv_id,
        "title": title.strip() or "New Chat",
        "created_at": now,
        "updated_at": now,
        "message_count": 0
    }


def get_conversations(db_path: Optional[str] = None) -> List[Dict[str, Any]]:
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
            GROUP BY c.id
            ORDER BY c.updated_at DESC
        """)
        rows = cursor.fetchall()
        return [dict(row) for row in rows]


def get_conversation(conv_id: str, db_path: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """Retrieves a single conversation and its full message history."""
    with get_db_connection(db_path) as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT id, title, created_at, updated_at FROM conversations WHERE id = ?", (conv_id,))
        conv_row = cursor.fetchone()
        if not conv_row:
            return None
        
        conversation = dict(conv_row)
        
        cursor.execute(
            "SELECT id, conversation_id, role, content, created_at FROM messages WHERE conversation_id = ? ORDER BY created_at ASC",
            (conv_id,)
        )
        messages = [dict(row) for row in cursor.fetchall()]
        conversation["messages"] = messages
        conversation["message_count"] = len(messages)
        return conversation


def update_conversation_title(conv_id: str, title: str, db_path: Optional[str] = None) -> bool:
    """Updates the title of a conversation."""
    now = datetime.utcnow().isoformat() + "Z"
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
    now = datetime.utcnow().isoformat() + "Z"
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


def add_message(conv_id: str, role: str, content: str, msg_id: Optional[str] = None, db_path: Optional[str] = None) -> Dict[str, Any]:
    """Adds a message to a conversation."""
    if not msg_id:
        msg_id = str(uuid.uuid4())
    
    now = datetime.utcnow().isoformat() + "Z"
    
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


def get_messages(conv_id: str, limit: Optional[int] = None, db_path: Optional[str] = None) -> List[Dict[str, Any]]:
    """Retrieves messages for a conversation, optionally limited to the most recent N."""
    with get_db_connection(db_path) as conn:
        cursor = conn.cursor()
        if limit:
            cursor.execute("""
                SELECT id, conversation_id, role, content, created_at 
                FROM (
                    SELECT id, conversation_id, role, content, created_at 
                    FROM messages 
                    WHERE conversation_id = ? 
                    ORDER BY created_at DESC 
                    LIMIT ?
                ) ORDER BY created_at ASC
            """, (conv_id, limit))
        else:
            cursor.execute(
                "SELECT id, conversation_id, role, content, created_at FROM messages WHERE conversation_id = ? ORDER BY created_at ASC",
                (conv_id,)
            )
        return [dict(row) for row in cursor.fetchall()]
