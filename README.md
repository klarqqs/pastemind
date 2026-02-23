# 📋 PasteMind

> Every copy is silently summarized and tagged. Search by meaning, not exact text.

PasteMind runs as a silent macOS daemon, watching your clipboard. Every time you copy something, it uses Claude to summarize what it is and tag it — in the background, in under a second. Later, you search by meaning: `pastemind search "sql join query from last week"` and you find it.

![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)
![Python: 3.10+](https://img.shields.io/badge/Python-3.10+-green.svg)
![Platform: macOS](https://img.shields.io/badge/Platform-macOS-lightgrey.svg)
![Status: Alpha](https://img.shields.io/badge/Status-Alpha-orange.svg)

---

## The Problem

You copy a useful SQL query, a regex, a curl command, an API response. You need it again three days later. It's gone — or buried somewhere in Slack, a browser tab you can't find, or an editor you closed.

PasteMind gives you a searchable, AI-indexed memory of everything you've ever copied.

---

## Features

- **Silent background daemon** — runs at login, never in your way
- **AI-powered analysis** — Claude summarizes and tags every clip automatically
- **Smart type detection** — recognizes code, SQL, URLs, emails, markdown, JSON
- **Full-text search** — search across content, summaries, and tags
- **Syntax-highlighted preview** — `pastemind show 42` shows code beautifully
- **Copy back** — `pastemind show 42 --copy` puts it back on your clipboard
- **Local-only fallback** — works without an API key (basic detection only)
- **No cloud** — everything stored locally in SQLite at `~/.pastemind/history.db`

---

## Install

```bash
pip install pastemind
```

Or from source:

```bash
git clone https://github.com/yourusername/pastemind
cd pastemind
pip install -e .
```

---

## Quick Start

```bash
# First-time setup (installs LaunchAgent + configures API key)
pastemind setup

# Or start manually
export ANTHROPIC_API_KEY=sk-ant-...
pastemind daemon start

# Start copying things. Then search.
pastemind search "sql join query"
pastemind search "react useEffect hook"
pastemind search "curl with auth header"

# View full content of a result
pastemind show 42

# Copy it back to clipboard
pastemind show 42 --copy

# Browse recent history
pastemind list
pastemind list --type code
pastemind list --type sql

# Stats
pastemind stats
```

---

## Commands

```
pastemind setup              Interactive first-time setup
pastemind daemon start       Start background daemon
pastemind daemon stop        Stop background daemon
pastemind daemon status      Check if daemon is running
pastemind daemon logs        Tail daemon log

pastemind list               Recent clipboard history
pastemind list -n 50         Show 50 entries
pastemind list -t sql        Only SQL entries

pastemind search <query>     Search by meaning
pastemind search <query> -n 5     Limit results
pastemind search <query> -t code  Filter to code only

pastemind show <id>          View full entry with syntax highlighting
pastemind show <id> --copy   View and copy back to clipboard

pastemind delete <id>        Delete an entry
pastemind stats              Usage statistics

pm <command>                 Short alias for pastemind
```

---

## How it Works

```
You copy something
      ↓
ClipboardWatcher detects change (polls every 0.8s via pbpaste)
      ↓
Fast local type detection (code/sql/url/email/plain) — instant
      ↓
Saved to SQLite immediately (never lose anything)
      ↓
Claude Haiku analyzes in background:
  - Generates a 1-sentence summary
  - Assigns 3-6 specific, searchable tags
  - Confirms content type and programming language
      ↓
DB updated with AI fields
      ↓
Searchable via FTS5 full-text search
```

The AI step uses **Claude Haiku** — the fastest, cheapest model — because this runs hundreds of times per day. A typical session costs pennies.

---

## Storage

Everything lives locally:

```
~/.pastemind/
├── history.db      SQLite database (FTS5 full-text search)
└── daemon.pid      Daemon process ID
```

The database uses SQLite FTS5 for full-text search across content, summaries, and tags. No cloud sync, no telemetry, nothing leaves your machine except the Claude API calls.

---

## Privacy

- Clipboard content is sent to Anthropic's API for analysis if you provide an API key
- If no API key, analysis is local-only (basic type detection + first-line summary)
- No analytics, no telemetry, no cloud sync
- Delete any entry with `pastemind delete <id>`
- Delete everything: `rm ~/.pastemind/history.db`

---

## Project Structure

```
pastemind/
├── pastemind/
│   ├── __init__.py      Package entry
│   ├── cli.py           CLI commands (click + rich)
│   ├── daemon.py        Background daemon orchestrator
│   ├── watcher.py       Clipboard polling (pbpaste)
│   ├── storage.py       SQLite + FTS5 storage layer
│   └── ai.py            Claude integration + local fallback
├── tests/
│   └── test_pastemind.py
├── pyproject.toml
├── README.md
├── CONTRIBUTING.md
└── LICENSE
```

---

## Roadmap

- [ ] `pastemind search` with semantic/embedding-based search (sentence-transformers)
- [ ] `pastemind export` — export history as JSON/Markdown
- [ ] `pastemind forget --before 30d` — privacy-aware bulk delete
- [ ] macOS menu bar icon (rumps) — quick search without terminal
- [ ] `pastemind watch` — live feed of incoming clips
- [ ] Alfred/Raycast extension
- [ ] Ignore list — skip clipboard from specific apps (e.g. 1Password)

---

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). Good first issues:

- Add more language detection patterns to `ai.py`
- Implement semantic search with sentence-transformers
- Build the menu bar icon
- Add Alfred workflow

---

## License

MIT — see [LICENSE](LICENSE)

---

*Built to fit alongside [OpenClaw](https://github.com/), [Peekaboo](https://github.com/), and the rest of the macOS developer toolkit.*
