"""The WWVB phase chart: how the trip from Fort Collins grows and shrinks.

hf-timestd counts the cycles of WWVB's 60 kHz carrier and writes a row every
10 s (its docs/WWVB-INTEGRATION.md, section 13).  A count shows change and
never the whole trip, so each unbroken count starts here from zero, and two
counts never join into one line.
"""
from __future__ import annotations

import json
import math
from collections import Counter
from datetime import datetime, timedelta, timezone
from statistics import median
from typing import Any, Dict, List, Optional

from station_web.config import Settings
from station_web.services import timing_authority
from station_web.timeutil import utcnow

#: Each period, and the seconds that one point on the chart covers.
PERIODS = {"6h": (timedelta(hours=6), 20), "24h": (timedelta(hours=24), 60),
           "7d": (timedelta(days=7), 600)}
CYCLE_US = 1e6 / 60000
#: A day of rows runs near 1.7 MB.
DAY_BYTES = 4 * 1024 * 1024
#: A count starts from the middle of its first five minutes, not one reading.
ZERO_S = 300
#: No row for this long means the record has stopped.
STALE_S = 300
#: Light covers this much path in a microsecond.
KM_PER_US = 0.299792
#: NIST Radio Station WWVB, Fort Collins, Colorado.
WWVB = (40.678, -105.047)
#: The sun's upper edge on the horizon, with the usual bending of its light.
HORIZON_DEG = -0.833


def _num(v: Any) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def _rows(settings: Settings, start: float, end: float) -> List[dict]:
    out = []
    day = datetime.fromtimestamp(start, timezone.utc).date()
    last = datetime.fromtimestamp(end, timezone.utc).date()
    while day <= last:
        path = settings.data_root / "wwvb_phase" / f"phase-{day:%Y%m%d}.jsonl"
        day += timedelta(days=1)
        try:
            lines = timing_authority.tail_lines(path, DAY_BYTES)
        except FileNotFoundError:
            continue
        for line in lines:
            try:
                o = json.loads(line)
            except ValueError:
                continue
            if (isinstance(o, dict) and all(_num(o.get(k)) for k in ("t", "run", "cycles"))
                    and start <= o["t"] <= end):
                out.append(o)
    return sorted(out, key=lambda o: o["t"])


def _points(rows: List[dict], cell: int) -> List[list]:
    """[time, us earlier than its count's start, strength in dB, weak, run]"""
    first: Dict[Any, float] = {}
    early: Dict[Any, List[dict]] = {}
    cells: Dict[tuple, List[dict]] = {}
    for r in rows:
        run = r["run"]
        first.setdefault(run, r["t"])
        if r["t"] < first[run] + ZERO_S:
            early.setdefault(run, []).append(r)
        cells.setdefault((int(r["t"] // cell), run), []).append(r)
    # A clear reading outranks the weak ones that share its stretch of time.
    best = lambda got: [r for r in got if not r.get("weak")] or got
    zero = {run: median(r["cycles"] for r in best(v)) for run, v in early.items()}
    out = []
    for (_, run), got in cells.items():
        use = best(got)
        level = [r["level_db"] for r in use if _num(r.get("level_db"))]
        out.append([round(sum(r["t"] for r in use) / len(use)),
                    round((median(r["cycles"] for r in use) - zero[run]) * CYCLE_US, 2),
                    round(median(level), 1) if level else None, bool(use[0].get("weak")), run])
    return sorted(out, key=lambda p: p[0])


def _dark(lat: float, lon: float, start: float, end: float) -> List[List[int]]:
    """The spans when the sun is down, to five minutes; none without the sun's place."""
    try:
        from hamsci_physics.solar_zenith import solar_position
    except ImportError:
        return []
    out: List[List[int]] = []
    was = False
    for t in range(int(start), int(end) + 1, 300):
        down = solar_position(datetime.fromtimestamp(t, timezone.utc), lat, lon)[1] <= HORIZON_DEG
        if down and was:
            out[-1][1] = t
        elif down:
            out.append([t, t])
        was = down
    return out


def _utc(t: float) -> str:
    return datetime.fromtimestamp(t, timezone.utc).strftime("%b %-d, %H:%M UTC")


def _sentence(points: List[list], end: float) -> str:
    """How far the longest count moved, on its clear readings."""
    runs: Dict[Any, List[list]] = {}
    for p in points:
        if not p[3]:
            runs.setdefault(p[4], []).append(p)
    if not runs:
        return "Every reading in this period was weak."
    run = max(runs.values(), key=lambda v: v[-1][0] - v[0][0])
    moved = max(p[1] for p in run) - min(p[1] for p in run)
    text = (f"From {_utc(run[0][0])} to {_utc(run[-1][0])} the arrival moved within {moved:.1f} µs, "
            f"as if the path had changed by {moved * KM_PER_US:.1f} km.")
    if end - points[-1][0] > STALE_S:
        text += f"  The last reading came at {_utc(points[-1][0])}."
    return text


def _gps(rows: List[dict]) -> Optional[str]:
    """What stands between this line and the path: the receiver's own clock."""
    said = Counter(r.get("gpsdo") or "absent" for r in rows)
    n = len(rows)
    off = n - said["locked"] - said["absent"]
    if off:
        share = "under 1" if off / n < 0.01 else f"{100 * off / n:.0f}"
        return (f"For {share} % of this period the receiver's clock wasn't locked to GPS.  "
                "Then the line shows that clock drifting too.")
    if said["absent"] == n:
        return ("Nothing here says whether GPS steers the receiver's clock.  "
                "If it doesn't, the line shows that clock drifting, not the path.")
    if said["absent"]:
        return "For part of this period nothing said whether GPS steered the receiver's clock."
    return None


def period(settings: Settings, name: str, now: Optional[datetime] = None) -> Dict[str, Any]:
    length, cell = PERIODS[name]
    end = (now or utcnow()).timestamp()
    start = end - length.total_seconds()
    rows = _rows(settings, start, end)
    kept = (settings.data_root / "wwvb_phase").is_dir()
    listens = settings.wwvb_dir.is_dir()
    if not rows:
        return {"kept": kept, "listens": listens, "start": start, "end": end, "points": []}
    points = _points(rows, cell)
    here = settings.station_metadata
    lat, lon = here["latitude"], here["longitude"]
    dark = _dark(*WWVB, start, end)
    if lat or lon:
        dark += _dark(lat, lon, start, end)
    return {"kept": True, "listens": listens, "start": start, "end": end, "points": points,
            "text": _sentence(points, end), "gps": _gps(rows), "dark": dark,
            "counts": len({p[4] for p in points})}
