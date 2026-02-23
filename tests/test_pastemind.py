"""
PasteMind — Tests
"""

import pytest
import tempfile
from pathlib import Path
from datetime import datetime

from pastemind.storage import Storage
from pastemind.ai import detect_content_type, analyze_local


# ── Storage tests ─────────────────────────────────────────────────────────────

@pytest.fixture
def db():
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
        path = Path(f.name)
    store = Storage(db_path=path)
    yield store
    store.close()
    path.unlink(missing_ok=True)


def test_insert_and_retrieve(db):
    clip_id = db.insert(
        content="SELECT * FROM users WHERE id = 1",
        summary="SQL query to fetch user by ID",
        tags=["sql", "users"],
        content_type="sql",
    )
    assert clip_id == 1
    entry = db.get(1)
    assert entry is not None
    assert entry.content == "SELECT * FROM users WHERE id = 1"
    assert entry.tags == ["sql", "users"]
    assert entry.content_type == "sql"


def test_recent(db):
    for i in range(5):
        db.insert(content=f"clip number {i}", summary=f"clip {i}")
    entries = db.recent(limit=3)
    assert len(entries) == 3
    # Most recent first
    assert entries[0].content == "clip number 4"


def test_update_ai_fields(db):
    clip_id = db.insert(content="some content", summary="")
    db.update_ai_fields(
        clip_id=clip_id,
        summary="Updated by AI",
        tags=["test", "ai"],
        content_type="plain",
    )
    entry = db.get(clip_id)
    assert entry.summary == "Updated by AI"
    assert "ai" in entry.tags


def test_search_fts(db):
    db.insert(content="SELECT name FROM employees", summary="SQL query for employee names", tags=["sql"])
    db.insert(content="import pandas as pd", summary="Python pandas import", tags=["python"])

    results = db.search_fts("employee")
    assert len(results) >= 1
    assert any("employee" in r.content.lower() for r in results)


def test_delete(db):
    clip_id = db.insert(content="to be deleted")
    assert db.get(clip_id) is not None
    db.delete(clip_id)
    assert db.get(clip_id) is None


def test_stats(db):
    db.insert(content="hello world", content_type="plain")
    db.insert(content="SELECT 1", content_type="sql")
    s = db.stats()
    assert s["total"] == 2
    assert "plain" in s["types"]
    assert "sql" in s["types"]


def test_age_str(db):
    clip_id = db.insert(content="test")
    entry = db.get(clip_id)
    # Should be "just now"
    assert "now" in entry.age_str or "m ago" in entry.age_str


# ── Content type detection tests ──────────────────────────────────────────────

def test_detect_sql():
    content_type, lang = detect_content_type("SELECT id, name FROM users WHERE active = 1")
    assert content_type == "sql"


def test_detect_url():
    content_type, lang = detect_content_type("https://github.com/owner/repo")
    assert content_type == "url"


def test_detect_python():
    code = """
def greet(name: str) -> str:
    return f"Hello, {name}"

import os
class MyClass:
    pass
"""
    content_type, lang = detect_content_type(code)
    assert content_type == "code"
    assert lang == "python"


def test_detect_json():
    content_type, lang = detect_content_type('{"key": "value", "number": 42}')
    assert content_type == "code"
    assert lang == "json"


def test_detect_plain():
    content_type, lang = detect_content_type("This is just a regular sentence.")
    assert content_type == "plain"
    assert lang is None


def test_detect_bash():
    code = "#!/bin/bash\necho 'hello'\ngrep -r pattern $(pwd)"
    content_type, lang = detect_content_type(code)
    assert content_type == "code"
    assert lang == "bash"


# ── Local analysis tests ──────────────────────────────────────────────────────

def test_local_analysis_sql():
    result = analyze_local("SELECT * FROM orders JOIN customers ON orders.customer_id = customers.id")
    assert result.content_type == "sql"
    assert len(result.tags) > 0
    assert result.summary != ""


def test_local_analysis_plain():
    result = analyze_local("Meeting notes from Monday standup")
    assert result.content_type == "plain"
    assert result.summary != ""


def test_local_analysis_url():
    result = analyze_local("https://docs.anthropic.com/en/api/getting-started")
    assert result.content_type == "url"
