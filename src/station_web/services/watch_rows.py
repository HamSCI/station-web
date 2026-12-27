"""What each `smd watch` shows now, for the client pages.

sigmond's feed runs a watch while its request file is fresh and keeps the
latest blocks in one JSON file (sigmond.watch_feed).  station-web runs no
command itself: it touches the request, reads the file, and passes both on.
A name only ever picks from WATCHES, so no request reaches another file.
"""
from __future__ import annotations

import json
import os
import time
from typing import Any, Dict, Optional

from station_web.config import Settings

#: The watches with a feed.  ``per`` holds the row keys N counts within, and
#: ``each`` says so in words, as the command's own help does.
WATCHES: Dict[str, Dict[str, Any]] = {
    "wspr": {"title": "WSPR", "per": ["band"], "each": "on each band", "band": True},
    "psk": {"title": "FT8 and FT4", "per": ["mode"], "each": "of each mode", "band": True},
    "meteor": {"title": "MSK144, by way of meteors", "per": [], "each": "", "band": False},
    "chirp": {"title": "Echoes", "per": ["mhz", "sweep_khz_s"], "each": "of each sweep", "band": False},
    "hfdl": {"title": "Frames", "per": ["band"], "each": "on each band", "band": False},
    "mag": {"title": "Samples", "per": [], "each": "", "band": False},
}
#: The feed moves its file's time every 5 s, rows or none.
DEAD_AFTER_S = 20.0
MAX_BYTES = 4 * 1024 * 1024


def _ask(settings: Settings, name: str) -> bool:
    """Touch the request.  False when this station has no feed to ask."""
    try:
        fd = os.open(settings.watch_request_dir / name,
                     os.O_WRONLY | os.O_CREAT | os.O_NOFOLLOW, 0o660)
    except OSError:
        return False
    try:
        os.utime(fd)
        return True
    except OSError:
        return False
    finally:
        os.close(fd)


def watch_rows(settings: Settings, name: str, since: float = 0.0,
               now: Optional[float] = None) -> Dict[str, Any]:
    """The blocks newer than ``since``, newest first, and how the feed stands:
    ``off`` (no feed here), ``waiting`` (asked, nothing yet) or ``on``."""
    out: Dict[str, Any] = {"watch": name, "command": f"smd watch {name}", **WATCHES[name],
                           "state": "waiting", "error": None, "started_at": None, "blocks": []}
    if not _ask(settings, name):
        return out | {"state": "off"}
    path = settings.watch_dir / f"{name}.json"
    try:
        st = path.stat()
        if st.st_size > MAX_BYTES or (now or time.time()) - st.st_mtime > DEAD_AFTER_S:
            return out
        doc = json.loads(path.read_text(encoding="utf-8"))
        blocks = [b for b in doc["blocks"]
                  if isinstance(b, dict) and float(b.get("at") or 0) > since]
    except (OSError, ValueError, KeyError, TypeError):
        return out
    return out | {"state": "on", "error": doc.get("error"),
                  "started_at": doc.get("started_at"), "blocks": blocks}
