"""
PasteMind — CLI
The developer-facing interface. Designed to feel at home next to
OpenClaw, VibeTunnel, and the rest of the portfolio.
"""

import os
import sys
import json
import asyncio
import logging
from datetime import datetime
from pathlib import Path
from typing import Optional

import click
from rich.console import Console
from rich.table import Table
from rich.panel import Panel
from rich.text import Text
from rich.syntax import Syntax
from rich.columns import Columns
from rich import box
from rich.theme import Theme

from .storage import Storage, ClipEntry
from .daemon import PasteMindDaemon, PID_FILE, LOG_FILE
from .ai import analyze_with_claude, analyze_local, detect_content_type

# ── Theme ─────────────────────────────────────────────────────────────────────

THEME = Theme({
    "ghost":   "bold magenta",
    "tag":     "dim cyan",
    "type":    "yellow",
    "time":    "dim white",
    "summary": "white",
    "id":      "dim magenta",
    "code":    "green",
    "url":     "blue underline",
    "sql":     "cyan",
    "header":  "bold white",
})

console = Console(theme=THEME, highlight=False)

TYPE_ICONS = {
    "code":     "󰅩 ",
    "sql":      "󰆼 ",
    "url":      "󰖟 ",
    "email":    "󰇮 ",
    "markdown": "󰍔 ",
    "plain":    "󰈙 ",
}

TYPE_COLORS = {
    "code":     "green",
    "sql":      "cyan",
    "url":      "blue",
    "email":    "yellow",
    "markdown": "magenta",
    "plain":    "white",
}


def _icon(entry: ClipEntry) -> str:
    return TYPE_ICONS.get(entry.content_type, "󰈙 ")


def _type_color(t: str) -> str:
    return TYPE_COLORS.get(t, "white")


def _preview(content: str, width: int = 60) -> str:
    """Single-line preview of content."""
    line = content.split("\n")[0].strip()
    if len(line) > width:
        return line[:width - 1] + "…"
    return line


def _render_entry_row(table: Table, entry: ClipEntry, show_preview: bool = True):
    id_text    = Text(f"#{entry.id}", style="id")
    type_text  = Text(f"{_icon(entry)}{entry.content_type}", style=_type_color(entry.content_type))
    time_text  = Text(entry.age_str, style="time")

    summary = entry.summary or _preview(entry.content)
    summary_text = Text(summary[:80], style="summary")

    tags_text = Text(", ".join(f"#{t}" for t in entry.tags[:4]), style="tag")

    if show_preview:
        table.add_row(id_text, type_text, time_text, summary_text, tags_text)
    else:
        table.add_row(id_text, type_text, time_text, summary_text)


# ── CLI ───────────────────────────────────────────────────────────────────────

@click.group()
@click.version_option("0.1.0", prog_name="pastemind")
def cli():
    """
    📋 PasteMind — AI-powered clipboard memory.

    Every copy is silently summarized and tagged.
    Search by meaning, not exact text.
    """
    pass


# ── daemon ────────────────────────────────────────────────────────────────────

@cli.group()
def daemon():
    """Manage the background clipboard watcher."""
    pass


@daemon.command("start")
@click.option("--foreground", "-f", is_flag=True, help="Run in foreground (don't fork)")
@click.option("--api-key", envvar="ANTHROPIC_API_KEY", help="Anthropic API key")
def daemon_start(foreground: bool, api_key: Optional[str]):
    """Start the PasteMind daemon."""

    if not api_key:
        console.print("[yellow]⚠ No ANTHROPIC_API_KEY set — running in local-only mode (no AI summaries)[/]")

    if DaemonManager := PasteMindDaemon.status():
        console.print("[yellow]⚠ Daemon already running[/]")
        return

    d = PasteMindDaemon(api_key=api_key)

    if foreground:
        console.print("[ghost]👻 PasteMind[/] watching clipboard... [dim](Ctrl+C to stop)[/]")
        logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
        asyncio.run(d.run())
    else:
        d.start_background()


@daemon.command("stop")
def daemon_stop():
    """Stop the PasteMind daemon."""
    PasteMindDaemon.stop_background()


@daemon.command("status")
def daemon_status():
    """Show daemon status."""
    running = PasteMindDaemon.status()
    if running:
        pid = PID_FILE.read_text().strip()
        console.print(f"[green]● PasteMind daemon running[/] [dim](PID {pid})[/]")
        console.print(f"  Logs: {LOG_FILE}")
    else:
        console.print("[red]○ PasteMind daemon not running[/]")
        console.print("  Start with: [bold]pastemind daemon start[/]")


@daemon.command("logs")
@click.option("--lines", "-n", default=50, help="Number of lines to show")
def daemon_logs(lines: int):
    """Tail the daemon log."""
    if not LOG_FILE.exists():
        console.print("[dim]No log file yet.[/]")
        return
    import subprocess
    subprocess.run(["tail", "-n", str(lines), str(LOG_FILE)])


# ── list ──────────────────────────────────────────────────────────────────────

@cli.command("list")
@click.option("--limit", "-n", default=20, help="Number of entries to show")
@click.option("--type", "-t", "content_type", help="Filter by type: code, sql, url, plain, markdown")
def list_clips(limit: int, content_type: Optional[str]):
    """List recent clipboard history."""
    db = Storage()
    entries = db.recent(limit=limit, content_type=content_type)
    db.close()

    if not entries:
        console.print("[dim]No clipboard history yet. Start the daemon first.[/]")
        return

    table = Table(
        box=box.SIMPLE,
        show_header=True,
        header_style="header",
        padding=(0, 1),
        expand=True,
    )
    table.add_column("ID",      style="id",      width=6,  no_wrap=True)
    table.add_column("Type",    style="type",     width=12, no_wrap=True)
    table.add_column("When",    style="time",     width=10, no_wrap=True)
    table.add_column("Summary",               min_width=30)
    table.add_column("Tags",    style="tag",  min_width=20)

    for entry in entries:
        _render_entry_row(table, entry)

    console.print(table)
    console.print(f"[dim]  Showing {len(entries)} entries · [bold]pastemind search <query>[/] to search[/]")


# ── search ────────────────────────────────────────────────────────────────────

@cli.command("search")
@click.argument("query")
@click.option("--limit", "-n", default=15, help="Max results")
@click.option("--type", "-t", "content_type", help="Filter by type")
def search(query: str, limit: int, content_type: Optional[str]):
    """
    Search clipboard history by meaning.

    Examples:
      pastemind search "sql join query"
      pastemind search "react hooks"
      pastemind search "email address"
    """
    db = Storage()
    results = db.search_fts(query, limit=limit)

    if content_type:
        results = [r for r in results if r.content_type == content_type]

    db.close()

    if not results:
        console.print(f"[dim]No results for '[/][bold]{query}[/][dim]'[/]")
        return

    console.print(f"\n[ghost]📋 PasteMind[/] — results for [bold]'{query}'[/]\n")

    table = Table(
        box=box.SIMPLE,
        show_header=True,
        header_style="header",
        padding=(0, 1),
        expand=True,
    )
    table.add_column("ID",     style="id",   width=6,  no_wrap=True)
    table.add_column("Type",   style="type", width=12, no_wrap=True)
    table.add_column("When",   style="time", width=10, no_wrap=True)
    table.add_column("Summary",              min_width=30)
    table.add_column("Tags",   style="tag",  min_width=20)

    for entry in results:
        _render_entry_row(table, entry)

    console.print(table)
    console.print(f"[dim]  {len(results)} results · use [bold]pastemind show <id>[/] to view full content[/]")


# ── show ──────────────────────────────────────────────────────────────────────

@cli.command("show")
@click.argument("clip_id", type=int)
@click.option("--copy", "-c", is_flag=True, help="Copy content back to clipboard")
def show(clip_id: int, copy: bool):
    """Show full content of a clipboard entry."""
    db = Storage()
    entry = db.get(clip_id)
    db.close()

    if not entry:
        console.print(f"[red]No entry with ID {clip_id}[/]")
        return

    # Header panel
    meta = Text()
    meta.append(f"#{entry.id}  ", style="id")
    meta.append(f"{_icon(entry)}{entry.content_type}", style=_type_color(entry.content_type))
    if entry.language:
        meta.append(f"/{entry.language}", style="dim")
    meta.append(f"  ·  {entry.age_str}", style="time")
    if entry.source_app:
        meta.append(f"  ·  from {entry.source_app}", style="dim")

    console.print(meta)

    if entry.summary:
        console.print(f"[summary]{entry.summary}[/]")

    if entry.tags:
        console.print(Text(" ".join(f"#{t}" for t in entry.tags), style="tag"))

    console.print()

    # Content — syntax highlighted for code
    if entry.content_type in ("code", "sql") and entry.language:
        try:
            syntax = Syntax(
                entry.content,
                entry.language,
                theme="monokai",
                line_numbers=len(entry.content.splitlines()) > 5,
                word_wrap=True,
            )
            console.print(syntax)
        except Exception:
            console.print(entry.content)
    else:
        console.print(Panel(entry.content, border_style="dim"))

    if copy:
        import subprocess
        subprocess.run(["pbcopy"], input=entry.content.encode())
        console.print("\n[green]✓ Copied to clipboard[/]")


# ── stats ─────────────────────────────────────────────────────────────────────

@cli.command("stats")
def stats():
    """Show PasteMind statistics."""
    db = Storage()
    s = db.stats()
    db.close()

    running = PasteMindDaemon.status()

    console.print()
    console.print(Panel.fit(
        f"[ghost]👻 PasteMind[/]\n\n"
        f"  Daemon:   {'[green]running[/]' if running else '[red]stopped[/]'}\n"
        f"  Total:    [bold]{s['total']}[/] clips\n"
        f"  Size:     [bold]{s['total_chars']:,}[/] characters\n"
        f"  Since:    [dim]{s['oldest'][:10] if s['oldest'] else 'N/A'}[/]\n",
        border_style="magenta",
        title="stats",
    ))

    if s["types"]:
        console.print("  [header]By type:[/]")
        for t, n in s["types"].items():
            bar = "█" * min(n, 30)
            console.print(f"  [{_type_color(t)}]{_icon_for_type(t)}{t:<12}[/] {bar} {n}")
    console.print()


def _icon_for_type(t):
    return TYPE_ICONS.get(t, "󰈙 ")


# ── delete ────────────────────────────────────────────────────────────────────

@cli.command("delete")
@click.argument("clip_id", type=int)
@click.option("--yes", "-y", is_flag=True, help="Skip confirmation")
def delete(clip_id: int, yes: bool):
    """Delete a clipboard entry."""
    db = Storage()
    entry = db.get(clip_id)

    if not entry:
        console.print(f"[red]No entry with ID {clip_id}[/]")
        db.close()
        return

    if not yes:
        console.print(f"Delete #{clip_id}: [dim]{_preview(entry.content)}[/]")
        if not click.confirm("Confirm?"):
            db.close()
            return

    db.delete(clip_id)
    db.close()
    console.print(f"[green]✓ Deleted #{clip_id}[/]")


# ── setup ─────────────────────────────────────────────────────────────────────

@cli.command("setup")
def setup():
    """Interactive first-time setup."""
    console.print()
    console.print(Panel.fit(
        "[ghost]👻 PasteMind Setup[/]\n\n"
        "AI-powered clipboard memory for developers.\n"
        "Every copy is silently summarized and searchable.",
        border_style="magenta"
    ))
    console.print()

    api_key = click.prompt(
        "Anthropic API key (sk-ant-...) — press Enter to skip for local-only mode",
        default="",
        show_default=False,
    )

    plist_path = Path.home() / "Library/LaunchAgents/com.pastemind.daemon.plist"

    install = click.confirm("Install as macOS LaunchAgent (auto-start on login)?", default=True)

    if install:
        api_key_env = f"\n            <key>ANTHROPIC_API_KEY</key>\n            <string>{api_key}</string>" if api_key else ""
        plist = f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key>
    <string>com.pastemind.daemon</string>
    <key>ProgramArguments</key>
    <array>
        <string>{sys.executable}</string>
        <string>-m</string>
        <string>pastemind</string>
        <string>daemon</string>
        <string>start</string>
    </array>
    <key>EnvironmentVariables</key>
    <dict>{api_key_env}
    </dict>
    <key>RunAtLoad</key>
    <true/>
    <key>KeepAlive</key>
    <true/>
    <key>StandardOutPath</key>
    <string>{LOG_FILE}</string>
    <key>StandardErrorPath</key>
    <string>{LOG_FILE}</string>
</dict>
</plist>"""

        plist_path.parent.mkdir(parents=True, exist_ok=True)
        plist_path.write_text(plist)
        os.system(f"launchctl load {plist_path}")
        console.print(f"\n[green]✓ LaunchAgent installed and started[/]")
        console.print(f"  [dim]{plist_path}[/]")

    elif api_key:
        shell_rc = Path.home() / ".zshrc"
        console.print(f"\nAdd to your shell config:")
        console.print(f"  [bold]export ANTHROPIC_API_KEY='{api_key}'[/]")

    console.print(f"\n[green]✓ PasteMind ready![/]")
    console.print(f"\nQuick reference:")
    console.print(f"  [bold]pastemind list[/]              — recent history")
    console.print(f"  [bold]pastemind search 'sql joins'[/] — search by meaning")
    console.print(f"  [bold]pastemind show 42[/]           — view full entry")
    console.print(f"  [bold]pastemind show 42 --copy[/]    — view + copy back")
    console.print(f"  [bold]pastemind stats[/]             — usage overview")
    console.print()


# ── entry point ───────────────────────────────────────────────────────────────

def main():
    cli()


if __name__ == "__main__":
    main()
