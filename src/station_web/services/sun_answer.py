"""Science's opening answer: is the Sun quiet, and is the magnetic field?

The FRC contesting dashboard on this station already fetches NOAA's readings
and offers one summary at ``/api/spacewx``.  station-web reads that summary
over the loopback and never calls NOAA itself.  A station without the
dashboard falls back to the Kp and solar flux hamsci-physics keeps.

Every reading carries its own time.  One older than its limit still shows,
marked old, and the sentence leaves it out.
"""
from __future__ import annotations

import ipaddress
import logging
import math
import threading
import time
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlsplit

import httpx

from station_web.services.space_weather_cache import SpaceWeatherCache, _parse_utc

logger = logging.getLogger(__name__)

#: One fetch serves every reader for this long.
CACHE_S = 60.0
TIMEOUT_S = 4.0
MAX_BYTES = 1024 * 1024
#: Older than this, a reading makes no claim about now (seconds).  Kp counts
#: from the start of its three hours, so it gets that much more.
LIMIT = {"xray": 1800, "kp": 7 * 3600, "wind": 3600, "imf": 3600,
         "protons": 3600, "f107": 2 * 86400, "scales": 3600}

_lock = threading.Lock()
_cache: Dict[str, Tuple[float, Optional[dict]]] = {}


def _on_this_station(url: str) -> bool:
    """station-web asks no other machine for anything.  Only a numeric
    loopback address counts, since a name could lead elsewhere."""
    try:
        parts = urlsplit(url)
        return parts.scheme == "http" and ipaddress.ip_address(parts.hostname or "").is_loopback
    except ValueError:
        return False


def fetch(url: str, now: Optional[float] = None) -> Optional[dict]:
    """The dashboard's summary, or None when it does not answer."""
    if not _on_this_station(url):
        logger.warning("dashboard_url must name this station's loopback address; not asking")
        return None
    t = time.monotonic() if now is None else now
    with _lock:
        hit = _cache.get(url)
        if hit and t - hit[0] < CACHE_S:
            return hit[1]
        data = None
        try:
            r = httpx.get(url, timeout=TIMEOUT_S, trust_env=False)
            if r.status_code == 200 and len(r.content) <= MAX_BYTES:
                got = r.json()
                if isinstance(got, dict) and got.get("enabled"):
                    data = got
        except (httpx.HTTPError, ValueError) as exc:
            logger.info("no space-weather summary from the dashboard (%s)",
                        exc.__class__.__name__)
        # The dashboard fetches only when somebody asks, so its first answer
        # can be hours old.  Keep an old answer for 5 s, then ask again.
        fresh = data is not None and _age(data.get("xray"), time.time()) < LIMIT["xray"]
        _cache[url] = (t if fresh else t - CACHE_S + 5.0, data)
        return data


def _num(v: Any) -> Optional[float]:
    ok = isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)
    return float(v) if ok else None


def _age(part: Any, now: float, key: str = "time") -> float:
    t = _num(part.get(key)) if isinstance(part, dict) else None
    return math.inf if t is None else max(0.0, now - t)


def _reading(name: str, value: str, note: str, age: float, limit: float) -> Dict[str, Any]:
    return {"name": name, "value": value, "note": note,
            "age_s": None if math.isinf(age) else age, "old": age > limit}


def field_words(kp: float) -> Tuple[bool, str]:
    """(quiet?, clause) for one Kp.  NOAA calls Kp 5 a G1 storm, 6 a G2..."""
    if kp >= 5:
        return False, f"a G{min(5, int(kp) - 4)} geomagnetic storm is under way"
    if kp >= 4:
        return False, "the magnetic field is unsettled"
    return True, "the magnetic field is quiet"


def sun_words(peak: str) -> Tuple[bool, str]:
    """(quiet?, clause) for the strongest X-ray class of the last 6 hours.
    M and X flares can black out HF; C and below seldom do."""
    if peak[:1].upper() in ("M", "X"):
        return False, f"the Sun flared to {peak} in the last 6 hours"
    return True, "the Sun is quiet"


def _join(clauses: List[str]) -> str:
    text = clauses[0] if len(clauses) == 1 else ", ".join(clauses[:-1]) + " and " + clauses[-1]
    return text[:1].upper() + text[1:] + "."


def sentence(peak: Optional[str], kp: Optional[float], p10: Optional[float]) -> Dict[str, Any]:
    """Each argument is None when no recent reading backs it."""
    sun = sun_words(peak) if peak else None
    field = field_words(kp) if kp is not None else None
    storm = p10 is not None and p10 >= 10
    if sun is None and field is None and not storm:
        return {"state": "unknown", "text": "We have no recent reading of the Sun or the magnetic field.",
                "detail": ""}
    if sun and field and sun[0] and field[0] and not storm:
        return {"state": "ok", "text": "The Sun and the magnetic field are quiet.", "detail": ""}
    clauses = [c[1] for c in (sun, field) if c]
    if storm:
        clauses.append("a radiation storm is under way")
    missing = ([] if sun else ["the Sun's X-rays"]) + ([] if field else ["the magnetic field"])
    quiet = all(c[0] for c in (sun, field) if c) and not storm
    return {"state": "ok" if quiet else "attention", "text": _join(clauses),
            "detail": f"We have no recent reading of {' or '.join(missing)}." if missing else ""}


def _points(rows: Any) -> List[List[float]]:
    out = []
    for r in rows if isinstance(rows, list) else []:
        if isinstance(r, (list, tuple)) and len(r) == 2:
            t, v = _num(r[0]), _num(r[1])
            if t is not None and v is not None:
                out.append([t, v])
    return sorted(out)


def _dict(v: Any) -> dict:
    return v if isinstance(v, dict) else {}


def from_dashboard(d: Dict[str, Any], now: float) -> Dict[str, Any]:
    kp, xr = _dict(d.get("kp")), _dict(d.get("xray"))
    wind, imf = _dict(d.get("wind")), _dict(d.get("imf"))
    pro, flux = _dict(d.get("protons")), _dict(d.get("f107"))
    scales = _dict(d.get("scales"))
    readings: List[Dict[str, Any]] = []
    kp3, kage = _num(kp.get("kp3h")), _age(kp, now, "time3h")
    if kp3 is not None:
        readings.append(_reading("Kp", f"{kp3:.1f}", "how much the magnetic field moves, 0 to 9",
                                 kage, LIMIT["kp"]))
    xage = _age(xr, now)
    peak = xr.get("peak6h") if isinstance(xr.get("peak6h"), str) else None
    if xr.get("class"):
        readings.append(_reading("X-rays", str(xr["class"]),
                                 f"from GOES; strongest in 6 hours, {peak or 'unknown'}",
                                 xage, LIMIT["xray"]))
    if _num(flux.get("flux")) is not None:
        readings.append(_reading("Solar flux", f"{flux['flux']:.0f}", "at 10.7 cm, in sfu",
                                 _age(flux, now), LIMIT["f107"]))
    if _num(wind.get("speed")) is not None:
        readings.append(_reading("Solar wind", f"{wind['speed']:.0f} km/s", "",
                                 _age(wind, now), LIMIT["wind"]))
    bz = _num(imf.get("bz"))
    if bz is not None:
        way = "south, which couples to our own field" if bz < 0 else "north" if bz > 0 else "neither way"
        readings.append(_reading("Solar wind field", f"{bz:+.0f} nT", f"Bz, points {way}",
                                 _age(imf, now), LIMIT["imf"]))
    p10 = _num(pro.get("p10"))
    if p10 is not None:
        readings.append(_reading("Protons", f"{p10:.1f} pfu", "a radiation storm starts at 10",
                                 _age(pro, now), LIMIT["protons"]))
    sage = _age({"time": d.get("scales_time")}, now)
    noaa = [{"scale": k, "level": int(_num(_dict(scales.get(k)).get("scale")) or 0), "name": n}
            for k, n in (("R", "radio blackouts"), ("S", "radiation storms"),
                         ("G", "geomagnetic storms"))
            if _num(_dict(scales.get(k)).get("scale")) is not None]
    est = _num(kp.get("est")) if _age(kp, now) <= 3600 else None
    now_kp = max([v for v in (kp3 if kage <= LIMIT["kp"] else None, est) if v is not None],
                 default=None)
    return {"sentence": sentence(peak if xage <= LIMIT["xray"] else None, now_kp,
                                 p10 if _age(pro, now) <= LIMIT["protons"] else None),
            "readings": readings,
            "scales": {"rows": noaa, "age_s": None if math.isinf(sage) else sage,
                       "old": sage > LIMIT["scales"]},
            "xray": _points(xr.get("spark")), "kp": _points(kp.get("bars")),
            "source": "NOAA, by way of this station's contesting dashboard"}


def _epoch(text: Any) -> Optional[float]:
    try:
        return _parse_utc(text).timestamp() if isinstance(text, str) else None
    except ValueError:
        return None


def from_physics(c: Dict[str, Any], now: float) -> Dict[str, Any]:
    kp, flux = _num(c.get("kp")), _num(c.get("f107"))
    kage = _age({"time": _epoch(c.get("kp_time"))}, now)
    readings = []
    if kp is not None:
        readings.append(_reading("Kp", f"{kp:.1f}", "how much the magnetic field moves, 0 to 9",
                                 kage, LIMIT["kp"]))
    if flux is not None:
        readings.append(_reading("Solar flux", f"{flux:.0f}", "at 10.7 cm, in sfu",
                                 _age({"time": _epoch(c.get("f107_time"))}, now), LIMIT["f107"]))
    return {"sentence": sentence(None, kp if kage <= LIMIT["kp"] else None, None),
            "readings": readings, "scales": {"rows": [], "age_s": None, "old": False},
            "xray": [], "kp": [], "source": "NOAA, by way of hamsci-physics" if readings else None}


def sun_answer(settings, now: Optional[float] = None) -> Dict[str, Any]:
    t = time.time() if now is None else now
    data = fetch(settings.dashboard_url.rstrip("/") + "/api/spacewx")
    if data is not None:
        return from_dashboard(data, t)
    return from_physics(SpaceWeatherCache(settings.data_root).current(), t)
