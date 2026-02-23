"""
PasteMind — Clipboard Watcher Daemon
Polls the macOS clipboard and fires events when content changes.
"""

import time
import hashlib
import logging
import subprocess
from datetime import datetime
from typing import Callable, Optional

logger = logging.getLogger(__name__)


def _read_clipboard() -> Optional[str]:
    """Read clipboard via pbpaste — no native deps, works on every Mac."""
    try:
        result = subprocess.run(
            ["pbpaste"],
            capture_output=True,
            text=True,
            timeout=2
        )
        return result.stdout if result.returncode == 0 else None
    except Exception as e:
        logger.debug(f"Clipboard read error: {e}")
        return None


def _content_hash(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()[:16]


class ClipboardWatcher:
    """
    Polls the macOS clipboard every `interval` seconds.
    Fires `on_change(text, timestamp)` when content changes.
    Ignores empty content and duplicates.
    """

    def __init__(
        self,
        on_change: Callable[[str, datetime], None],
        interval: float = 0.8,
        min_length: int = 3,
        max_length: int = 50_000,
    ):
        self.on_change = on_change
        self.interval = interval
        self.min_length = min_length
        self.max_length = max_length
        self._last_hash: Optional[str] = None
        self._running = False

    def start(self):
        """Block and poll. Run in a thread."""
        self._running = True
        logger.info("Clipboard watcher started")

        while self._running:
            try:
                text = _read_clipboard()

                if text and self.min_length <= len(text) <= self.max_length:
                    h = _content_hash(text)
                    if h != self._last_hash:
                        self._last_hash = h
                        logger.debug(f"New clipboard content ({len(text)} chars)")
                        self.on_change(text, datetime.now())

            except Exception as e:
                logger.error(f"Watcher error: {e}")

            time.sleep(self.interval)

    def stop(self):
        self._running = False
        logger.info("Clipboard watcher stopped")
