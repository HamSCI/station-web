"""The WWVB box on the WWV/H page: does WWVB come through, and what does it say?

WWVB sends no tick we could hear.  It sends one code a minute on 60 kHz, and
each code names its minute.  So "heard" here means "read", minute by minute.

In 12 minutes of each hour (:10 to :15 and :40 to :45) WWVB sends a longer code
that this decoder doesn't count as minutes.  The other 48 are the most a
station can read, so the box counts out of 48, not 60.

Two files feed it, both written by hf-timestd: the decode ledger (what it read,
how strong) and, where hf-timestd records it (``[wwvb] arrival_rows``), the arrival time of each
minute in ``L1_metrology_measurements``.  A short disk makes the nightly trim
delete yesterday's ledger, so those rows, which last longer, also fill the half
hours the ledger no longer covers.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from statistics import median, quantiles
from typing import Any, Dict, List, Optional

from station_web import projected
from station_web.config import Settings
from station_web.services import timing_authority, wwvb
from station_web.services.station_answer import ago

TABLE = "L1_metrology_measurements"
CHANNEL = "WWVB_60"
#: A day of ledger runs near 0.9 MB; two files at most get read.
DAY_BYTES = 2 * 1024 * 1024
#: A code ends 60 s after the minute it names, and the decoder looks every
#: 30 s.  A lag from here to here means the clock and WWVB name one minute.
LAG_S = (45.0, 115.0)
#: The code needs its whole minute, then the decoder's next look.
READ_BY_S = 120
#: The longer code lasts 6 minutes; past this WWVB has gone, not paused.
QUIET_S = 900.0
#: hf-timestd weighs the mean of each second's 850-990 ms (wwvb_demod.
#: extract_pm_bits) against its scatter, so the noise it sees is what fits in
#: 1 / 0.14 s.  Known signals in white noise read back within 0.2 dB there.
SNR_BANDWIDTH_HZ = 7.1
#: A half hour gets an arrival time with this many minutes behind it.
ARRIVAL_MIN = 5


def sends_minute(epoch: int) -> bool:
    """Does WWVB name this minute in its ordinary code?"""
    return not 10 <= (int(epoch) // 60) % 30 <= 15


def _records(settings: Settings, start: datetime, now: datetime) -> Optional[List[dict]]:
    d = settings.wwvb_dir
    days = sorted({start.strftime("%Y-%m-%d"), now.strftime("%Y-%m-%d")})
    if not d.is_dir() or not any(wwvb._DAY_FILE.match(p.name) for p in d.iterdir()):
        return None
    out = []
    for day in days:
        try:
            lines = timing_authority.tail_lines(d / f"{day}.jsonl", DAY_BYTES)
        except FileNotFoundError:
            continue
        for line in lines:
            try:
                o = json.loads(line)
            except ValueError:
                continue
            if isinstance(o, dict):
                out.append(o)
    return out


def _epoch(ts: Any) -> Optional[float]:
    t = wwvb._parse_ts(ts)
    return None if t is None else t.timestamp()


def _at(epoch: float) -> str:
    return datetime.fromtimestamp(epoch, timezone.utc).strftime("%H:%M") + " UTC"


def _timed(first: int, now: datetime) -> List[tuple]:
    """(minute, arrival in ms, strength) for each minute hf-timestd timed."""
    start = datetime.fromtimestamp(first, now.tzinfo)
    return [(int(m), ms, snr)
            for part in projected.iter_rows(TABLE, CHANNEL, start, now,
                                            ("minute_boundary_utc", "raw_toa_ms", "snr_db"))
            for m, ms, snr in part if m is not None]


def _arrivals(timed: List[tuple], first: int, cell_s: int, cells: int) -> Optional[List[Any]]:
    """Each half hour's arrival, against the middle one of the day.

    The stored number still holds the receiver's own fixed delay, so only its
    changes mean anything here.
    """
    got: List[List[float]] = [[] for _ in range(cells)]
    for minute, ms, _ in timed:
        i = (minute - first) // cell_s
        if ms is not None and 0 <= i < cells:
            got[i].append(float(ms))
    everything = [v for c in got for v in c]
    if len(everything) < ARRIVAL_MIN:
        return None
    mid = median(everything)
    out: List[Any] = []
    for c in got:
        if len(c) < ARRIVAL_MIN:
            out.append(None)
            continue
        q = quantiles(c, n=4, method="inclusive")
        out.append([round(v - mid, 2) for v in q] + [len(c)])
    return out if any(out) else None


def answer(settings: Settings, now: datetime, first: int, cell_s: int, cells: int) -> Optional[Dict[str, Any]]:
    """The box, on the half hours the page's other rows use; None without a ledger."""
    end = now.timestamp()
    recs = _records(settings, datetime.fromtimestamp(first, timezone.utc), now)
    if recs is None:
        return None
    read: Dict[int, float] = {}          # minute WWVB named -> when we read it
    strength: List[List[float]] = [[] for _ in range(cells)]
    hour_snr: List[float] = []
    last_pass = None
    newest = None                        # (when read, the minute named)
    for o in recs:
        at = _epoch(o.get("ts"))
        if at is None or not first <= at <= end + 60:
            continue
        if o.get("kind") == "pass":
            last_pass = at if last_pass is None else max(last_pass, at)
            snr = o.get("snr_db")
            if isinstance(snr, (int, float)):
                i = int((at - first) // cell_s)
                if 0 <= i < cells:
                    strength[i].append(float(snr))
                if at >= end - 3600:
                    hour_snr.append(float(snr))
        elif o.get("kind") == "frame" and o.get("plausible") is True:
            m = _epoch(o.get("minute"))
            if m is None:
                continue
            if newest is None or at >= newest[0]:
                newest = (at, int(m))
            if LAG_S[0] < at - m < LAG_S[1]:
                read.setdefault(int(m), at)
    timed = _timed(first, now)
    kept = [bool(c) for c in strength]
    for minute, _, snr in timed:
        i = (minute - first) // cell_s
        if 0 <= i < cells and not kept[i]:
            read.setdefault(minute, 0.0)
            if snr is not None:
                strength[i].append(float(snr))
    due = [m for m in range(first, int(end) - READ_BY_S + 1, 60) if sends_minute(m)]
    counted = set(due) & set(read)
    grid = []
    for i in range(cells):
        mine = [m for m in due if (m - first) // cell_s == i]
        grid.append([sum(m in counted for m in mine), len(mine),
                     round(median(strength[i]), 1) if strength[i] else None]
                    if mine and strength[i] else None)
    hour = [m for m in due if m >= end - 3600 - READ_BY_S]
    out = {"cells": grid, "hour": [sum(m in counted for m in hour), len(hour)],
           "snr_db": round(median(hour_snr), 1) if hour_snr else None,
           "snr_bandwidth_hz": SNR_BANDWIDTH_HZ,
           "named": None if newest is None else _at(newest[1]),
           "age_s": None if newest is None else round(end - newest[0], 1), "agrees": None}
    if newest is not None:
        out["agrees"] = LAG_S[0] < newest[0] - newest[1] < LAG_S[1]
    if last_pass is None or end - last_pass > QUIET_S:
        out["state"] = "attention"
        out["text"] = f"The WWVB decoder last ran {ago(None if last_pass is None else end - last_pass)}."
    elif newest is None:
        out["state"], out["text"] = "none", "WWVB hasn't come through in 24 hours."
    elif end - newest[0] > QUIET_S:
        out["state"], out["text"] = "none", f"WWVB last came through at {_at(newest[0])}."
    elif not out["agrees"]:
        out["state"] = "attention"
        out["text"] = (f"WWVB named the minute {_at(newest[1])}, and this station's clock read "
                       f"{_at(newest[0])}.  One of them is wrong.")
    else:
        out["state"], out["text"] = "ok", "WWVB arrives, and it names the same minute as this station's clock."
    out["arrival"] = _arrivals(timed, first, cell_s, cells)
    #: Tells a station that has just begun from one that records no arrivals.
    out["timed"] = any(ms is not None for _, ms, _ in timed)
    return out
