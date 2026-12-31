"""The Timing page: which clock we trust, how far off it could be, and
whether the other clocks agree.

Everything comes from what hf-timestd publishes (``timing_authority``).  Two
of its numbers need care, and this module is where that care lives:

- T3's *calibrated* offset sits near zero because its calibration pulls it
  there, whatever the clocks do.  So the radio clock's row uses the
  registration that T3 measures by itself, compared with T6
  (``registration.residual_vs_t6_ms``), and never the calibrated value.
- T4 and T2 reach us through the computer's clock.  Their rows say how far
  that clock stands from them, and carry the words "by way of the
  computer's clock".
"""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

from station_web.config import Settings
from station_web.services import timing_authority as ta
from station_web.services.station_answer import TIER, ago, duration
from station_web.timeutil import utcnow

RANK = ("T6", "T5", "T4", "T3", "T2", "T1")
PERIODS = {"6h": timedelta(hours=6), "24h": timedelta(hours=24), "7d": timedelta(days=7)}
#: The registration T3 measured counts as current for this long.
FRESH_S = 300.0


def _num(v) -> Optional[float]:
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def _last(series) -> Optional[float]:
    return next((_num(v) for v in reversed(series or []) if _num(v) is not None), None)


def sentence(reg: Dict[str, Any]) -> Dict[str, str]:
    if not reg.get("available"):
        return {"state": "none", "text": "No timing program reports on this station.", "detail": ""}
    if reg.get("stale"):
        return {"state": "unknown", "text": "We don't know how good our time is right now.",
                "detail": f"The timing program last reported {ago(reg.get('age_s'))}."}
    tier = reg.get("tier_active")
    if not tier:
        return {"state": "attention", "text": "No clock is trusted right now.", "detail": ""}
    text = f"We trust {TIER.get(tier, 'clock ' + str(tier))}."
    ns = _sigma_ns(reg)
    if ns is not None:
        text += f"  Our times could be off by {duration(ns)}."
    since = reg.get("last_transition_utc")
    return {"state": "ok", "text": text, "detail": "", "since": since}


def _sigma_ns(reg: Dict[str, Any]) -> Optional[float]:
    s = reg.get("sigma") or {}
    v = _num(s.get("value"))
    return None if v is None else v * (1e6 if s.get("unit") == "ms" else 1.0)


def clocks(reg: Dict[str, Any], hist: Dict[str, Any]) -> List[Dict[str, Any]]:
    """One row per clock, best first: ``offset_ms`` from the clock in force,
    ``sigma_ms`` as published, and where the comparison comes from."""
    if not reg.get("available"):
        return []
    active = reg.get("tier_active")
    est = hist.get("estimators") or {}
    out = []
    for tier in RANK:
        e = est.get(tier.lower()) or {}
        row = {"tier": tier, "name": TIER[tier][:1].upper() + TIER[tier][1:],
               "role": "in use" if tier == active else "witness",
               "offset_ms": None, "sigma_ms": _last((e.get("sigma_ms") or [])[-5:]), "how": ""}
        if tier == active:
            ns = _sigma_ns(reg)
            row |= {"offset_ms": 0.0, "sigma_ms": None if ns is None else ns / 1e6,
                    "how": "every other clock is compared with this one"}
        elif tier == "T3":
            r = reg.get("registration") or {}
            res, age = _num(r.get("residual_vs_t6_ms")), _num(r.get("age_s"))
            if active == "T6" and res is not None and age is not None and age <= FRESH_S:
                row |= {"offset_ms": res, "sigma_ms": _num(r.get("sigma_ms")),
                        "how": "measured from the received ticks alone"
                               + (f": {', '.join(r['stations'])}" if r.get("stations") else "")}
            elif row["sigma_ms"] is None:
                continue
            else:
                row["how"] = "no comparison of its own right now"
        else:
            w = next((w for w in (reg.get("host_clock") or {}).get("witnesses") or []
                      if w.get("name") == tier and w.get("unit") == "ms"), None)
            listed = tier in (reg.get("tiers_available") or []) + (reg.get("witnesses") or [])
            if w is None and not listed:
                continue
            if w is not None:
                row |= {"offset_ms": _num(w.get("value")), "how": "by way of the computer's clock"}
        out.append(row)
    return out


def agreement(rows: List[Dict[str, Any]]) -> Dict[str, str]:
    """Do the bars overlap?  Each bar runs twice the published sigma, and a
    clock without one is named, never counted as agreeing."""
    ref = next((r for r in rows if r["role"] == "in use"), None)
    others = [r for r in rows if r is not ref and r["offset_ms"] is not None and r["sigma_ms"]]
    if ref is None or ref["sigma_ms"] is None or not others:
        return {"state": "none", "text": "No other clock is here to compare with."}
    out = [r["tier"] for r in others
           if abs(r["offset_ms"]) > 2 * r["sigma_ms"] + 2 * ref["sigma_ms"]]
    if out:
        return {"state": "attention",
                "text": f"{' and '.join(out)} disagree{'s' if len(out) == 1 else ''} with {ref['tier']}."}
    if len(others) == 1:
        return {"state": "ok", "text": f"{others[0]['tier']} agrees with {ref['tier']}."}
    return {"state": "ok", "text": f"All {len(others) + 1} agree.  We use {ref['tier']}, the narrowest."
            if ref["sigma_ms"] <= min(r["sigma_ms"] for r in others) else f"All {len(others) + 1} agree."}


def why_doubt(reg: Dict[str, Any]) -> str:
    """What stands behind the number in the sentence."""
    if reg.get("tier_active") == "T6":
        return ("That is the largest of three things: how much the pulse's timing jitters, how far "
                "the last pulse landed from a whole second, and a fixed floor for what we can't see.")
    return "That is one standard deviation, as the timing program publishes it."


def answer(settings: Settings, now: Optional[datetime] = None) -> Dict[str, Any]:
    now = now or utcnow()
    reg = ta.registration_snapshot(settings, now)
    hist = ta.history(settings, now - timedelta(minutes=15), now)
    rows = clocks(reg, hist)
    r = reg.get("registration") or {}
    hc = reg.get("host_clock") or {}
    return {"sentence": sentence(reg), "age_s": reg.get("age_s"), "clocks": rows,
            "agreement": agreement(rows), "doubt": why_doubt(reg) if reg.get("available") else "",
            "flags": [f["text"] for f in reg.get("disagreement_flags") or []],
            "budget": reg.get("u_epoch") not in (None, ta.NOT_PUBLISHED),
            "radio": {"state": r.get("state"), "stations": r.get("stations") or [],
                      "channels": r.get("contributing") or []},
            "computer": {"verdict": hc.get("verdict"), "reason": hc.get("reason"),
                         "witnesses": hc.get("witnesses") or []}}


def period(settings: Settings, name: str, now: Optional[datetime] = None) -> Dict[str, Any]:
    """The doubt over a period: ``[epoch s, sigma ms, tier]`` for each point,
    and every change of clock."""
    now = now or utcnow()
    h = ta.history(settings, now - PERIODS[name], now)
    if not h.get("available"):
        return {"available": False, "reason": h.get("reason"), "points": [], "changes": []}
    pts = []
    for t, tier, s in zip(h["time"], h["tier_active"], h["sigma_ns"]):
        v = _num(s)
        pts.append([round(datetime.fromisoformat(t.replace("Z", "+00:00")).timestamp()),
                    None if v is None or not tier else round(v / 1e6, 7), tier])
    held = [p[2] for p in pts if p[2]]
    share = {t: held.count(t) / len(pts) for t in dict.fromkeys(held)}
    return {"available": True, "share": share, "start": (now - PERIODS[name]).timestamp(), "end": now.timestamp(),
            "points": pts, "changes": h["transitions"][-50:],
            "n_changes": len(h["transitions"])}
