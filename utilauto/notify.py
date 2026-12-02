"""macOS notification banner via osascript. Silently does nothing elsewhere."""
from __future__ import annotations

import json
import logging
import shutil
import subprocess

log = logging.getLogger(__name__)


def notify(title: str, message: str) -> None:
    if not shutil.which("osascript"):
        return
    # json.dumps gives a double-quoted string with escapes AppleScript accepts.
    script = f"display notification {json.dumps(message)} with title {json.dumps(title)}"
    try:
        subprocess.run(["osascript", "-e", script], check=False, capture_output=True, timeout=15)
    except Exception as exc:  # never let a notification failure break the run
        log.debug("Notification failed: %s", exc)
