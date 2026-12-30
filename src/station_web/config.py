"""station-web settings: one TOML file, never fatal when absent.

Resolution order mirrors hamsci-physics: $STATION_WEB_CONFIG, then
/etc/station-web/config.toml.  A missing file yields defaults and
``loaded = False``; ``validate`` reports it, the app still serves the
pages so an operator can read the documentation.
"""
from __future__ import annotations

import logging
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import tomllib

logger = logging.getLogger(__name__)

DEFAULT_CONFIG_PATH = Path("/etc/station-web/config.toml")
DEFAULT_DASHBOARD_URL = "http://127.0.0.1:8000/frc"
DEFAULT_DATA_ROOT = Path("/var/lib/timestd")
DEFAULT_AUTHORITY_PATH = Path("/run/hf-timestd/authority.json")
DEFAULT_SNAPSHOT_DIR = Path("/run/sigmond/snapshot")
DEFAULT_SNAPSHOT_REQUEST_DIR = Path("/run/sigmond/snapshot-request")
DEFAULT_WATCH_DIR = Path("/run/sigmond/watch")
DEFAULT_WATCH_REQUEST_DIR = Path("/run/sigmond/watch-request")
#: A docs folder named by sigmond's snapshot counts only under this path.
DEFAULT_DOCS_ALLOWED_BASE = Path("/opt/git/sigmond")
DEFAULT_DOCS_ROOTS = [
    {"name": "hf-timestd",     "path": "/opt/git/sigmond/hf-timestd/docs"},
    {"name": "hamsci-physics", "path": "/opt/git/sigmond/hamsci-physics/docs"},
    {"name": "hamsci-dsp",     "path": "/opt/git/sigmond/hamsci-dsp/docs"},
    {"name": "sigmond",        "path": "/opt/git/sigmond/sigmond/docs/scientist"},
    {"name": "checks",         "path": "/opt/git/sigmond/sigmond/docs/operator/checks"},
]


def grid_centre(grid: str) -> tuple[float, float] | None:
    """(lat, lon) at the centre of a 4- or 6-character Maidenhead square, or None."""
    g = (grid or "").strip()
    if len(g) not in (4, 6):
        return None
    g = g[:2].upper() + g[2:4] + g[4:].lower()
    if not ("A" <= g[0] <= "R" and "A" <= g[1] <= "R" and g[2:4].isdigit()):
        return None
    lon = (ord(g[0]) - 65) * 20 - 180 + int(g[2]) * 2
    lat = (ord(g[1]) - 65) * 10 - 90 + int(g[3])
    if len(g) == 4:
        return lat + 0.5, lon + 1.0
    if not ("a" <= g[4] <= "x" and "a" <= g[5] <= "x"):
        return None
    return (lat + (ord(g[5]) - 97) / 24 + 1 / 48,
            lon + (ord(g[4]) - 97) * 2 / 24 + 1 / 24)


def grid_square(lat: float, lon: float) -> str:
    """The 6-character Maidenhead square that holds a position."""
    lon = min(max(lon + 180.0, 0.0), 359.999999)
    lat = min(max(lat + 90.0, 0.0), 179.999999)
    return (chr(65 + int(lon // 20)) + chr(65 + int(lat // 10))
            + str(int(lon % 20 // 2)) + str(int(lat % 10))
            + chr(97 + int(lon % 2 * 12)) + chr(97 + int(lat % 1 * 24)))


def resolve_config_path() -> Path:
    env = os.environ.get("STATION_WEB_CONFIG")
    return Path(env).resolve() if env else DEFAULT_CONFIG_PATH


@dataclass
class Settings:
    config_path: Path
    loaded: bool
    raw: dict = field(default_factory=dict)

    # ── derived views the routers read ─────────────────────────────
    @property
    def station(self) -> dict:
        return dict(self.raw.get("station", {}) or {})

    @property
    def station_metadata(self) -> dict:
        # The pages answer anyone, so the position every router reads is the centre of the
        # station's 6-character square, within about 5 km, and never the exact one.  hf-timestd
        # does the timing from its own configuration.  With no real position (absent, or the 0,0
        # the wizard writes) the configured grid's centre stands in, or every page would draw
        # the station at 0,0 (N8UR, 2026-11-14).
        s = self.station
        lat = float(s.get("latitude", 0.0) or 0.0)
        lon = float(s.get("longitude", 0.0) or 0.0)
        square = s.get("grid_square", "") if lat == 0.0 and lon == 0.0 else grid_square(lat, lon)
        centre = grid_centre(square)
        if centre:
            lat, lon = round(centre[0], 4), round(centre[1], 4)
        return {
            "callsign": s.get("callsign", ""),
            "grid_square": s.get("grid_square", ""),
            "latitude": lat,
            "longitude": lon,
            "description": s.get("description", ""),
        }

    @property
    def data_root(self) -> Path:
        return Path((self.raw.get("data", {}) or {}).get("root", DEFAULT_DATA_ROOT))

    # ── the timing authority's files, outside the product database ──
    # hf-timestd writes the current registration snapshot under /run and
    # its history and watchdog under the data root.  Read-only, each one;
    # every path is configurable so tests can point at fixtures.
    @property
    def authority_path(self) -> Path:
        return Path((self.raw.get("data", {}) or {}).get("authority_path",
                                                          DEFAULT_AUTHORITY_PATH))

    @property
    def authority_history_path(self) -> Path:
        p = (self.raw.get("data", {}) or {}).get("authority_history_path")
        return Path(p) if p else self.data_root / "authority_history.db"

    @property
    def timing_status_dir(self) -> Path:
        p = (self.raw.get("data", {}) or {}).get("status_dir")
        return Path(p) if p else self.data_root / "status"

    @property
    def wwvb_dir(self) -> Path:
        """hf-timestd's WWVB decode ledger, one JSONL file per UTC day."""
        p = (self.raw.get("data", {}) or {}).get("wwvb_dir")
        return Path(p) if p else self.data_root / "wwvb"

    # ── sigmond's snapshots, and the one request file station-web writes ──
    @property
    def snapshot_dir(self) -> Path:
        return Path((self.raw.get("status", {}) or {}).get("snapshot_dir",
                                                            DEFAULT_SNAPSHOT_DIR))

    @property
    def snapshot_request_dir(self) -> Path:
        return Path((self.raw.get("status", {}) or {}).get(
            "snapshot_request_dir", DEFAULT_SNAPSHOT_REQUEST_DIR))

    # ── sigmond's watch feed: rows out, and a request file in ──
    @property
    def watch_dir(self) -> Path:
        return Path((self.raw.get("watch", {}) or {}).get("dir", DEFAULT_WATCH_DIR))

    @property
    def watch_request_dir(self) -> Path:
        return Path((self.raw.get("watch", {}) or {}).get(
            "request_dir", DEFAULT_WATCH_REQUEST_DIR))

    @property
    def fusion_dir(self) -> Path:
        return self.data_root / "phase2" / "fusion"

    @property
    def storage(self) -> dict:
        st = dict(self.raw.get("storage", {}) or {})
        if not st.get("sqlite_path"):
            st.pop("sqlite_path", None)
        return st

    @property
    def web_bind(self) -> str:
        return str((self.raw.get("web", {}) or {}).get("bind", "0.0.0.0"))

    @property
    def web_port(self) -> int:
        return int((self.raw.get("web", {}) or {}).get("port", 8000))

    # ── the FRC contesting dashboard, which nginx serves at /frc/ ──
    @property
    def dashboard_url(self) -> str:
        """Where station-web itself reads the dashboard: loopback only."""
        return str((self.raw.get("pages", {}) or {}).get("dashboard_url",
                                                          DEFAULT_DASHBOARD_URL))

    @property
    def contesting_url(self) -> str:
        """Where the reader's browser finds the dashboard."""
        return str((self.raw.get("pages", {}) or {}).get("contesting_url", "/frc/"))

    @property
    def docs_roots(self) -> list[dict[str, Any]]:
        roots = (self.raw.get("docs", {}) or {}).get("roots")
        if not roots:
            return [dict(r) for r in DEFAULT_DOCS_ROOTS]
        out = [dict(r) for r in roots]
        # The Check page links every line into "checks".  A config rendered
        # before that root existed never re-renders, so supply it here.
        if not any(r.get("name") == "checks" for r in out):
            out.append(next(dict(r) for r in DEFAULT_DOCS_ROOTS
                            if r["name"] == "checks"))
        return out

    @property
    def docs_allowed_base(self) -> Path:
        base = (self.raw.get("docs", {}) or {}).get("allowed_base")
        return Path(base) if base else DEFAULT_DOCS_ALLOWED_BASE

    @property
    def log_level(self) -> str:
        return str((self.raw.get("logging", {}) or {}).get("level", "INFO"))


def load_settings(path: Path | None = None) -> Settings:
    # §12.3: config_path is always absolute, whether it came from -c/--config
    # (possibly a relative flag), STATION_WEB_CONFIG, or the compiled default.
    p = (Path(path) if path is not None else resolve_config_path()).resolve()
    if not p.exists():
        logger.warning("station-web: no config at %s — serving with defaults", p)
        return Settings(config_path=p, loaded=False, raw={})
    with open(p, "rb") as fh:
        return Settings(config_path=p, loaded=True, raw=tomllib.load(fh))


class _ConfigProxy:
    """Forwards attribute access to the current Settings; tests swap it with use()."""
    def __init__(self, settings: Settings):
        object.__setattr__(self, "_current", settings)

    def use(self, settings: Settings) -> None:
        object.__setattr__(self, "_current", settings)

    def __getattr__(self, name):
        return getattr(object.__getattribute__(self, "_current"), name)


#: Module singleton the moved routers import as ``from station_web.config import config``.
config = _ConfigProxy(load_settings())
