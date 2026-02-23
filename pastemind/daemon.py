"""
PasteMind — Daemon
Orchestrates the watcher, AI analysis, and storage.
Runs as a background process via `pastemind daemon start`.
"""

import asyncio
import logging
import signal
import sys
import os
from datetime import datetime
from pathlib import Path
from threading import Thread
from typing import Optional

from .watcher import ClipboardWatcher
from .storage import Storage
from .ai import analyze_with_claude, analyze_local, detect_content_type

logger = logging.getLogger(__name__)

PID_FILE = Path.home() / ".pastemind" / "daemon.pid"
LOG_FILE = Path.home() / ".pastemind" / "daemon.log"


def _get_source_app() -> Optional[str]:
    """Get the frontmost macOS app name via AppleScript."""
    try:
        import subprocess
        result = subprocess.run(
            ["osascript", "-e", 'tell application "System Events" to get name of first process whose frontmost is true'],
            capture_output=True, text=True, timeout=1
        )
        return result.stdout.strip() or None
    except Exception:
        return None


class PasteMindDaemon:
    def __init__(self, api_key: Optional[str] = None):
        self.api_key = api_key or os.environ.get("ANTHROPIC_API_KEY")
        self.storage = Storage()
        self.watcher = ClipboardWatcher(on_change=self._on_clipboard_change)
        self._queue: asyncio.Queue = asyncio.Queue()
        self._loop: Optional[asyncio.AbstractEventLoop] = None

    def _on_clipboard_change(self, text: str, timestamp: datetime):
        """Called from watcher thread — schedule async processing."""
        source_app = _get_source_app()
        if self._loop and self._loop.is_running():
            asyncio.run_coroutine_threadsafe(
                self._process(text, timestamp, source_app),
                self._loop
            )

    async def _process(self, text: str, timestamp: datetime, source_app: Optional[str]):
        """
        Full processing pipeline:
        1. Fast local type detection
        2. Immediate DB insert (always)
        3. Background AI analysis (if API key available)
        4. DB update with AI results
        """
        content_type, language = detect_content_type(text)

        # Step 1: Insert immediately with basic info
        clip_id = self.storage.insert(
            content=text,
            summary="",
            tags=[],
            content_type=content_type,
            language=language,
            source_app=source_app,
        )

        logger.info(f"[{clip_id}] Saved {content_type} clip ({len(text)} chars) from {source_app}")

        # Step 2: AI enrichment
        if self.api_key:
            result = await analyze_with_claude(
                content=text,
                api_key=self.api_key,
                pre_detected_type=content_type,
                pre_detected_lang=language,
            )
        else:
            result = analyze_local(text)

        if result:
            self.storage.update_ai_fields(
                clip_id=clip_id,
                summary=result.summary,
                tags=result.tags,
                content_type=result.content_type,
                language=result.language,
            )
            logger.info(f"[{clip_id}] AI: \"{result.summary}\" tags={result.tags}")

    async def run(self):
        """Start the daemon event loop."""
        self._loop = asyncio.get_running_loop()

        # Start clipboard watcher in background thread
        watcher_thread = Thread(target=self.watcher.start, daemon=True)
        watcher_thread.start()

        logger.info("PasteMind daemon running. Press Ctrl+C to stop.")

        # Keep alive
        try:
            while True:
                await asyncio.sleep(1)
        except asyncio.CancelledError:
            pass
        finally:
            self.watcher.stop()
            self.storage.close()
            logger.info("PasteMind daemon stopped.")

    def start_background(self):
        """Fork to background and write PID file."""
        PID_FILE.parent.mkdir(parents=True, exist_ok=True)

        pid = os.fork()
        if pid > 0:
            # Parent — write pid and exit
            PID_FILE.write_text(str(pid))
            print(f"✓ PasteMind daemon started (PID {pid})")
            print(f"  Logs: {LOG_FILE}")
            sys.exit(0)

        # Child — redirect output and run
        os.setsid()
        sys.stdout.flush()
        sys.stderr.flush()

        with open(LOG_FILE, "a") as log:
            os.dup2(log.fileno(), sys.stdout.fileno())
            os.dup2(log.fileno(), sys.stderr.fileno())

        asyncio.run(self.run())

    @staticmethod
    def stop_background():
        if not PID_FILE.exists():
            print("PasteMind daemon is not running.")
            return
        pid = int(PID_FILE.read_text().strip())
        try:
            os.kill(pid, signal.SIGTERM)
            PID_FILE.unlink()
            print(f"✓ PasteMind daemon stopped (PID {pid})")
        except ProcessLookupError:
            PID_FILE.unlink()
            print("Daemon was not running (stale PID file cleaned up).")

    @staticmethod
    def status() -> bool:
        if not PID_FILE.exists():
            return False
        pid = int(PID_FILE.read_text().strip())
        try:
            os.kill(pid, 0)
            return True
        except ProcessLookupError:
            return False
