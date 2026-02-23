"""
PasteMind — Storage Layer
SQLite database for clipboard history, tags, and embeddings.
"""

import sqlite3
import json
import logging
from datetime import datetime
from pathlib import Path
from typing import Optional, List, Dict, Any
from dataclasses import dataclass, field

logger = logging.getLogger(__name__)

DB_PATH = Path.home() / ".pastemind" / "history.db"


@dataclass
class ClipEntry:
    id: int
    content: str
    summary: str
    tags: List[str]
    content_type: str          # code, url, email, sql, markdown, plain
    language: Optional[str]    # for code: python, js, sql, bash, etc.
    source_app: Optional[str]
    char_count: int
    word_count: int
    created_at: datetime
    embedding: Optional[List[float]] = field(default=None, repr=False)

    @property
    def tags_str(self) -> str:
        return ", ".join(self.tags)

    @property
    def age_str(self) -> str:
        delta = datetime.now() - self.created_at
        if delta.days > 0:
            return f"{delta.days}d ago"
        hours = delta.seconds // 3600
        if hours > 0:
            return f"{hours}h ago"
        mins = delta.seconds // 60
        return f"{mins}m ago" if mins > 0 else "just now"


class Storage:
    def __init__(self, db_path: Path = DB_PATH):
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self):
        self._conn.executescript("""
            CREATE TABLE IF NOT EXISTS clips (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                content     TEXT NOT NULL,
                summary     TEXT,
                tags        TEXT DEFAULT '[]',
                content_type TEXT DEFAULT 'plain',
                language    TEXT,
                source_app  TEXT,
                char_count  INTEGER,
                word_count  INTEGER,
                embedding   TEXT,
                created_at  TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_created ON clips(created_at DESC);
            CREATE INDEX IF NOT EXISTS idx_type    ON clips(content_type);

            -- Full-text search on content + summary + tags
            CREATE VIRTUAL TABLE IF NOT EXISTS clips_fts USING fts5(
                content,
                summary,
                tags,
                content=clips,
                content_rowid=id
            );

            CREATE TRIGGER IF NOT EXISTS clips_ai AFTER INSERT ON clips BEGIN
                INSERT INTO clips_fts(rowid, content, summary, tags)
                VALUES (new.id, new.content, new.summary, new.tags);
            END;

            CREATE TRIGGER IF NOT EXISTS clips_au AFTER UPDATE ON clips BEGIN
                INSERT INTO clips_fts(clips_fts, rowid, content, summary, tags)
                VALUES ('delete', old.id, old.content, old.summary, old.tags);
                INSERT INTO clips_fts(rowid, content, summary, tags)
                VALUES (new.id, new.content, new.summary, new.tags);
            END;
        """)
        self._conn.commit()

    def insert(
        self,
        content: str,
        summary: str = "",
        tags: List[str] = None,
        content_type: str = "plain",
        language: Optional[str] = None,
        source_app: Optional[str] = None,
        embedding: Optional[List[float]] = None,
    ) -> int:
        tags = tags or []
        cursor = self._conn.execute(
            """
            INSERT INTO clips
                (content, summary, tags, content_type, language,
                 source_app, char_count, word_count, embedding, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                content,
                summary,
                json.dumps(tags),
                content_type,
                language,
                source_app,
                len(content),
                len(content.split()),
                json.dumps(embedding) if embedding else None,
                datetime.now().isoformat(),
            ),
        )
        self._conn.commit()
        return cursor.lastrowid

    def update_ai_fields(
        self,
        clip_id: int,
        summary: str,
        tags: List[str],
        content_type: str,
        language: Optional[str] = None,
        embedding: Optional[List[float]] = None,
    ):
        self._conn.execute(
            """
            UPDATE clips
            SET summary=?, tags=?, content_type=?, language=?, embedding=?
            WHERE id=?
            """,
            (
                summary,
                json.dumps(tags),
                content_type,
                language,
                json.dumps(embedding) if embedding else None,
                clip_id,
            ),
        )
        self._conn.commit()

    def search_fts(self, query: str, limit: int = 20) -> List[ClipEntry]:
        """Full-text search across content, summary, and tags."""
        rows = self._conn.execute(
            """
            SELECT c.* FROM clips c
            JOIN clips_fts f ON c.id = f.rowid
            WHERE clips_fts MATCH ?
            ORDER BY rank
            LIMIT ?
            """,
            (query, limit),
        ).fetchall()
        return [self._row_to_entry(r) for r in rows]

    def search_semantic(self, query_embedding: List[float], limit: int = 20) -> List[ClipEntry]:
        """
        Cosine similarity search using stored embeddings.
        Falls back gracefully if no embeddings stored.
        """
        rows = self._conn.execute(
            "SELECT * FROM clips WHERE embedding IS NOT NULL ORDER BY created_at DESC LIMIT 500"
        ).fetchall()

        if not rows:
            return []

        import math

        def cosine(a, b):
            dot = sum(x * y for x, y in zip(a, b))
            na = math.sqrt(sum(x * x for x in a))
            nb = math.sqrt(sum(x * x for x in b))
            return dot / (na * nb) if na and nb else 0

        scored = []
        for row in rows:
            emb = json.loads(row["embedding"])
            score = cosine(query_embedding, emb)
            scored.append((score, row))

        scored.sort(key=lambda x: x[0], reverse=True)
        return [self._row_to_entry(r) for _, r in scored[:limit]]

    def recent(self, limit: int = 50, content_type: Optional[str] = None) -> List[ClipEntry]:
        if content_type:
            rows = self._conn.execute(
                "SELECT * FROM clips WHERE content_type=? ORDER BY created_at DESC LIMIT ?",
                (content_type, limit),
            ).fetchall()
        else:
            rows = self._conn.execute(
                "SELECT * FROM clips ORDER BY created_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [self._row_to_entry(r) for r in rows]

    def get(self, clip_id: int) -> Optional[ClipEntry]:
        row = self._conn.execute(
            "SELECT * FROM clips WHERE id=?", (clip_id,)
        ).fetchone()
        return self._row_to_entry(row) if row else None

    def delete(self, clip_id: int):
        self._conn.execute("DELETE FROM clips WHERE id=?", (clip_id,))
        self._conn.commit()

    def stats(self) -> Dict[str, Any]:
        row = self._conn.execute("""
            SELECT
                COUNT(*)                            AS total,
                SUM(char_count)                     AS total_chars,
                MIN(created_at)                     AS oldest,
                COUNT(DISTINCT content_type)        AS types
            FROM clips
        """).fetchone()
        type_counts = self._conn.execute(
            "SELECT content_type, COUNT(*) as n FROM clips GROUP BY content_type ORDER BY n DESC"
        ).fetchall()
        return {
            "total": row["total"],
            "total_chars": row["total_chars"] or 0,
            "oldest": row["oldest"],
            "types": {r["content_type"]: r["n"] for r in type_counts},
        }

    def _row_to_entry(self, row) -> ClipEntry:
        return ClipEntry(
            id=row["id"],
            content=row["content"],
            summary=row["summary"] or "",
            tags=json.loads(row["tags"] or "[]"),
            content_type=row["content_type"] or "plain",
            language=row["language"],
            source_app=row["source_app"],
            char_count=row["char_count"] or 0,
            word_count=row["word_count"] or 0,
            created_at=datetime.fromisoformat(row["created_at"]),
            embedding=json.loads(row["embedding"]) if row["embedding"] else None,
        )

    def close(self):
        self._conn.close()
