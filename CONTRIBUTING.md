# Contributing to PasteMind

## Setup

```bash
git clone https://github.com/yourusername/pastemind
cd pastemind
pip install -e ".[dev]"
pytest
```

## Architecture

The codebase is intentionally small and readable:

- **`watcher.py`** — clipboard polling. Deliberately uses `pbpaste` subprocess rather than native bindings — keeps it dependency-free and easy to understand.
- **`storage.py`** — all SQLite logic. FTS5 triggers are set up in `_init_schema`. If you touch this file, make sure FTS stays in sync.
- **`ai.py`** — Claude integration. `detect_content_type()` is local (no API). `analyze_with_claude()` is the async Claude call. `analyze_local()` is the fallback.
- **`daemon.py`** — orchestrates everything. The `_process()` coroutine is the main pipeline: detect → insert → analyze → update.
- **`cli.py`** — all user-facing commands. Uses `click` + `rich`.

## Good First Issues

### Add language detection
In `ai.py`, `CODE_MARKERS` maps languages to regex patterns. Easy to add more:
```python
"go": [r"\bfunc \w+\(", r"\bpackage \w+", r":= "],
"ruby": [r"\bdef \w+", r"\.each do", r"require '"],
```

### Semantic search
In `ai.py`, `get_embedding()` is a stub. Implement it with sentence-transformers:
```python
from sentence_transformers import SentenceTransformer
model = SentenceTransformer('all-MiniLM-L6-v2')
return model.encode(text).tolist()
```
Then wire it into `daemon.py` and add `pastemind search --semantic` to the CLI.

### Menu bar icon
Use `rumps` to add a macOS menu bar icon with quick search. Would be a separate `pastemind/menubar.py` file.

### Ignore list
Add a config file at `~/.pastemind/config.toml` with:
```toml
[ignore]
apps = ["1Password 7", "Keychain Access"]
patterns = ["sk-ant-.*"]   # Never log API keys
```

### Alfred/Raycast workflow
A JSON workflow that calls `pastemind search` and returns results — very popular in this user base.

## Style

- Type hints on all functions
- Docstrings on classes, not every method
- `rich` for all user-facing output — no bare `print()` in CLI
- Async for anything that touches the network
- Tests for storage and detection logic; integration tests optional

## PR Guidelines

- One thing per PR
- Tests for new functionality
- Run `black .` and `ruff check .` before submitting
- Describe *why*, not just *what*
