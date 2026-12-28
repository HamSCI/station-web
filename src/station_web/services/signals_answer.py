"""The WWV/H page: which time stations arrive, when, and how strong.

A row in ``L2_timing_measurements`` says hf-timestd timed a tick and gave it
to a station by its tone.  That alone doesn't prove the station was heard.
On AC0G-ND (2026-12-28) most rows named WWVH arrived 2.6 ms after WWV's,
where the longer path calls for 18 ms, about 8 dB below WWV and rising and
falling with it: WWV's own tick, leaking through the filter for WWVH's tone.
So a minute counts as heard only when its tick came within ``ON_TIME_MS`` of
the moment that station's path calls for.  The rest are counted and named.

``L2_detection_attempts`` can't answer the question at all: on a dead 25 MHz
channel its "detected" column reads 100 %, for noise 368 ms off the mark.
It serves here only to show that the recorder still listens.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta, timezone
from statistics import median
from typing import Any, Dict, List, Optional

from station_web import heavy, projected
from station_web.broadcast import DEFAULT_STATIONS
from station_web.config import Settings
from station_web.services import wwvb
from station_web.services.channels import discover_channels
from station_web.services.station_answer import ago
from station_web.timeutil import utcnow

TABLE = "L2_timing_measurements"
LISTEN = "L2_detection_attempts"
FAMILY = "time station strengths"
COLUMNS = ("minute_boundary_utc", "station", "frequency_mhz", "snr_db", "clock_offset_ms",
           "propagation_mode")
#: A tick this far from its expected arrival belongs to something else.  The
#: modes of one path differ by a few ms; WWV and WWVH by 18 ms here.
ON_TIME_MS = 5.0
CELL_S = 1800
CELLS = 48
#: A half hour counts, and has a strength, with this many minutes heard: over
#: a day a stray minute can land on time by chance.
CELL_MIN = 3
#: "Arrives" means heard in this many of the last 60 minutes.
NOW_MIN = 5
SILENT_S = 900.0


def _listening(settings: Settings, now: datetime) -> Dict[str, Any]:
    """The frequencies recorded, each with the one station its channel names
    (None on a shared channel), and the age of the newest attempt."""
    chans, newest = {}, None
    conn = projected.connect()
    if conn is None:
        return {"channels": {}, "age_s": None}
    try:
        for ch in discover_channels(settings, table=LISTEN):
            row = conn.execute(f"SELECT timestamp_utc FROM {LISTEN} WHERE channel = ? "
                               "ORDER BY timestamp_utc DESC LIMIT 1", (ch["name"],)).fetchone()
            t = projected._parse(row[0])
            if now - t > timedelta(hours=24):
                continue
            newest = t if newest is None or t > newest else newest
            if ch["frequency_hz"]:
                own = ch["name"].rsplit("_", 1)[0]
                chans[ch["name"]] = (ch["frequency_hz"] / 1e6, None if own == "SHARED" else own)
    finally:
        conn.close()
    return {"channels": chans,
            "age_s": None if newest is None else (now - newest).total_seconds()}


def _words(n: int) -> str:
    return ("no", "one", "two", "three", "four", "five", "six")[n] if n < 7 else str(n)


def sentence(rows: List[dict], age_s: Optional[float]) -> Dict[str, str]:
    if not rows:
        return {"state": "none", "text": "No record of time stations here yet."}
    if age_s is None or age_s > SILENT_S:
        return {"state": "attention",
                "text": f"The recorder last listened for time stations {ago(age_s)}."}
    now = [r for r in rows if r["now"]]
    parts = []
    for st in dict.fromkeys(r["station"] for r in rows):
        mine = [r for r in now if r["station"] == st]
        if mine:
            best = max(mine, key=lambda r: r["snr_db"])
            f = f"{best['mhz']:g} MHz"
            parts.append(f"{st} arrives on {f}." if len(mine) == 1 else
                         f"{st} arrives on {_words(len(mine))} frequencies, strongest on {f}.")
    text = "  ".join(parts) or "No time station arrives right now."
    quiet = [st for st in dict.fromkeys(r["station"] for r in rows)
             if not any(r["station"] == st for r in now)]
    late = []
    for st in quiet:
        last = max((r["last"] for r in rows if r["station"] == st and r["last"]), default=None)
        late.append(f"{st} hasn't come through in 24 hours." if last is None else
                    f"{st} last came through {_clock(last)}.")
    return {"state": "ok" if parts else "none", "text": text, "detail": "  ".join(late)}


def _clock(epoch: float) -> str:
    return "at " + datetime.fromtimestamp(epoch, timezone.utc).strftime("%H:%M") + " UTC"


def _wwvb(settings: Settings, now: datetime) -> Optional[str]:
    """WWVB sends a code, not ticks we time, so it gets a line and no box."""
    try:
        d = wwvb.summary(settings, n=0)
    except (OSError, ValueError):
        return None
    if not d.get("available"):
        return None
    last = (d["frames"]["last_plausible"] or {})
    named, at = last.get("minute"), wwvb._parse_ts(last.get("ts"))
    if not named or at is None:
        return "WWVB, on 60 kHz: no minute decoded yet today."
    return (f"WWVB, on 60 kHz, last named the minute {ago((now - at).total_seconds())}: "
            f"{str(named)[11:16]} UTC.")


def answer(settings: Settings, now: Optional[datetime] = None) -> Dict[str, Any]:
    now = now or utcnow()
    end_s = now.timestamp()
    first = (int(end_s) // CELL_S - CELLS + 1) * CELL_S
    start = datetime.fromtimestamp(first, now.tzinfo)
    listen = _listening(settings, now)
    heard: Dict[tuple, List[tuple]] = defaultdict(list)
    other: Dict[tuple, int] = defaultdict(int)
    with heavy.guard(FAMILY):
        for ch in listen["channels"]:
            for part in projected.iter_rows(TABLE, ch, start, now, COLUMNS):
                for minute, st, mhz, snr, off, mode in part:
                    if minute is None or mhz is None or snr is None or off is None:
                        continue
                    key = (st, round(float(mhz), 3))
                    if abs(off) <= ON_TIME_MS:
                        heard[key].append((float(minute), float(snr), mode))
                    else:
                        other[key] += 1
    rows = []
    where = {s.name: s for s in DEFAULT_STATIONS}
    for s in DEFAULT_STATIONS:
        for mhz in s.frequencies_mhz:
            if not any(f == mhz and own in (None, s.name) for f, own in listen["channels"].values()):
                continue
            got = heard.get((s.name, round(mhz, 3)), [])
            hour = [g for g in got if g[0] >= end_s - 3600]
            cells = defaultdict(list)
            for g in got:
                cells[int((g[0] - first) // CELL_S)].append(g[1])
            modes = [g[2] for g in hour if g[2]]
            rows.append({
                "station": s.name, "mhz": mhz, "now": len(hour) >= NOW_MIN,
                "minutes": len(hour), "snr_db": round(median(g[1] for g in hour), 1) if hour else None,
                "mode": max(set(modes), key=modes.count) if modes else None,
                "last": max((g[0] for g in got
                             if len(cells[int((g[0] - first) // CELL_S)]) >= CELL_MIN), default=None),
                "other": other.get((s.name, round(mhz, 3)), 0), "day": len(got),
                "cells": [[round(median(cells[i]), 1), len(cells[i])]
                          if len(cells.get(i, ())) >= CELL_MIN else None for i in range(CELLS)]})
    here = settings.station_metadata
    placed = bool(here["latitude"] or here["longitude"])
    return {"sentence": sentence(rows, listen["age_s"]), "age_s": listen["age_s"], "rows": rows,
            "start": first, "cell_s": CELL_S, "on_time_ms": ON_TIME_MS, "wwvb": _wwvb(settings, now),
            "set_aside": sum(r["other"] for r in rows),
            "here": {"lat": here["latitude"], "lon": here["longitude"]} if placed else None,
            "places": [{"name": n, "lat": where[n].latitude, "lon": where[n].longitude,
                        "now": any(r["now"] for r in rows if r["station"] == n)}
                       for n in dict.fromkeys(r["station"] for r in rows)]}
