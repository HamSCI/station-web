"""The Station page's answer: one sentence, the problems behind it, and four
short lines (receiver, clock, uploads, disk).

Each sentence comes from sigmond's own check and storage snapshots and from
hf-timestd's registration, by the rules written here.  Three rules hold:

- a fault never hides: any FAIL line makes the sentence say so;
- an old check makes no claim about now: the sentence says how old it is;
- a missing check says that it is missing.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

from .snapshot import NOT_WRITTEN

#: What each stage's fault can cost, in words that hold for every client.
EFFECT = {
    "sensor": "This station may not be recording that sensor.",
    "decode": "This station may be missing that program's results.",
    "sink": "Results may not reach this station's store.",
    "upload": "Results may not be reaching the server.",
}
#: Plain titles for checks whose own label says little to a newcomer.
TITLE = {
    "platform.drift": "The installed software differs from its release",
    "platform.services": "A program needs a look",
    "platform.topology": "The running programs differ from the ones enabled",
    "platform.storage": "The disk is filling",
}
#: How each kind of clock reads to someone who has never met a tier.
TIER = {
    "T6": "a GPS pulse injected at the receiver's input",
    "T5": "a GPS receiver on USB",
    "T4": "a GPS time server on the network",
    "T3": "the time stations we receive by radio",
    "T2": "time servers on the internet",
    "T1": "a steady oscillator, coasting from its last good time",
}
_FIX = re.compile(r"\s*Fix:.*$", re.S)


def ago(seconds: Optional[float]) -> str:
    """How long ago, in words: "just now", "12 minutes ago", "3 hours ago"."""
    if seconds is None:
        return "at an unknown time"
    s = max(0.0, float(seconds))
    if s < 90:
        return "just now"
    for limit, size, word in ((5400, 60, "minute"), (129600, 3600, "hour"),
                              (float("inf"), 86400, "day")):
        if s < limit:
            n = round(s / size)
            return f"{n} {word}{'' if n == 1 else 's'} ago"
    return "at an unknown time"


def _count(n: int, noun: str) -> str:
    words = ("No", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine")
    return f"{words[n] if n < len(words) else n} {noun}{'' if n == 1 else 's'}"


def _lines(check: Dict[str, Any]) -> List[dict]:
    return [ln for st in check.get("stages") or [] for ln in st.get("lines") or []]


def problem(line: Dict[str, Any]) -> Dict[str, Any]:
    """One check line as a problem: what, what it can cost, what to do."""
    cid = line.get("id") or ""
    label = str(line.get("label") or cid or "unnamed check")
    what = _FIX.sub("", str(line.get("text") or "")).strip()
    return {"id": cid or None, "title": TITLE.get(cid, label[:1].upper() + label[1:]),
            "what": what, "effect": EFFECT.get(line.get("stage")),
            "fix": line.get("fix"), "client": line.get("client")}


def sentence(check: Dict[str, Any], faults: int, watch: int) -> Dict[str, Any]:
    """The page's first sentence and its state: ok, attention or unknown."""
    if not check.get("available") or not _lines(check):
        # The page itself says that a check is on its way.
        error = check.get("error") or ""
        return {"state": "unknown", "text": "This station hasn't checked itself yet.",
                "detail": "" if error == NOT_WRITTEN else error}
    found = (f"{_count(faults, 'thing')} need{'s' if faults == 1 else ''} attention."
             if faults else "Working.")
    if check.get("stale"):
        # An old pass is not a pass: say what the check found, and when.
        old = ("found nothing wrong" if not faults
               else f"found {_count(faults, 'thing').lower()} to attend to")
        return {"state": "unknown", "text": f"The last check {old}, {ago(check.get('age_s'))}.",
                "detail": "This says nothing about now."}
    detail = ("Every check passed." if not faults and not watch
              else f"{_count(watch, 'thing')} to keep an eye on." if watch else "")
    return {"state": "attention" if faults else "ok", "text": found, "detail": detail}


def duration(ns: float) -> str:
    """A time span given in nanoseconds, in the unit that reads best."""
    for size, unit in ((1e9, "s"), (1e6, "ms"), (1e3, "µs")):
        if abs(ns) >= size:
            v = ns / size
            return f"{v:.0f} {unit}" if v >= 10 else f"{v:.1f} {unit}"
    return f"{ns:.0f} ns"


def clock_line(reg: Dict[str, Any]) -> Dict[str, Any]:
    out = {"name": "Clock", "href": "/science/timing"}
    if not reg.get("available"):
        return out | {"state": "none", "text": "No timing program reports on this station."}
    if reg.get("stale"):
        return out | {"state": "unknown",
                      "text": f"The timing program last reported {ago(reg.get('age_s'))}."}
    tier = reg.get("tier_active")
    if not tier:
        return out | {"state": "attention", "text": "No clock is trusted right now."}
    text = f"Set by {TIER.get(tier, 'clock ' + str(tier))} ({tier})"
    sig = reg.get("sigma") or {}
    if isinstance(sig.get("value"), (int, float)) and sig.get("unit") == "ns":
        text += f", good to about {duration(sig['value'])}"
    return out | {"state": "ok", "text": text + "."}


def _stage_line(name: str, lines: List[dict], href: Optional[str], absent: str) -> Dict[str, Any]:
    if not lines:
        return {"name": name, "href": href, "state": "none", "text": absent}
    rank = {"FAIL": 2, "wait": 1}
    worst = max(lines, key=lambda ln: rank.get(ln.get("mark"), 0))
    state = {"FAIL": "attention", "wait": "watch", "ok": "ok"}.get(worst.get("mark"), "none")
    text = _FIX.sub("", str(worst.get("text") or "")).strip()
    return {"name": name, "href": href, "state": state, "text": text[:1].upper() + text[1:]}


def disk_line(storage: Dict[str, Any]) -> Dict[str, Any]:
    out = {"name": "Disk", "href": "#disk"}
    stores = [s for s in storage.get("stores") or []
              if isinstance(s.get("used_pct"), (int, float))]
    if not storage.get("available") or not stores:
        return out | {"state": "unknown", "text": "The storage record hasn't been read yet."}
    worst = max(stores, key=lambda s: s["used_pct"])
    stage = worst.get("stage") or "unknown"
    state = "ok" if stage == "OK" else "watch" if stage == "WATCH" else "attention"
    where = "The main disk" if worst.get("name") == "root" else str(worst.get("name"))
    return out | {"state": state, "text": f"{where} is {worst['used_pct']:.0f} % full."}


def receiver_line(lines: List[dict], rows: List[dict]) -> Dict[str, Any]:
    """The receiver has no check of its own.  Fresh decodes prove it feeds
    the programs; without them this line claims nothing."""
    dec = [ln for ln in lines if ln.get("stage") == "decode"]
    good = [ln for ln in dec if ln.get("mark") == "ok"]
    href = "/viewer/ka9q-web/" if any(r.get("name") == "ka9q-web" and r.get("installed")
                                      for r in rows) else None
    if good:
        return {"name": "Receiver", "href": href, "state": "ok",
                "text": f"Feeding {len(good)} of {len(dec)} decoding programs."}
    if dec:
        return {"name": "Receiver", "href": href, "state": "attention",
                "text": "None of the decoding programs reports results."}
    return {"name": "Receiver", "href": href, "state": "none",
            "text": "No decoding program reports here, so we can't tell."}


def build(summary: Dict[str, Any], check: Dict[str, Any], reg: Dict[str, Any]) -> Dict[str, Any]:
    lines = _lines(check)
    faults = [problem(ln) for ln in lines if ln.get("mark") == "FAIL"]
    watch = [problem(ln) for ln in lines if ln.get("mark") == "wait"]
    storage = summary.get("storage") or {}
    disk = disk_line(storage)
    # sigmond's check and its storage ledger draw the line at different
    # levels.  A disk either one doubts belongs in the list, once.
    known = {p["id"] for p in faults + watch}
    if disk["state"] in ("watch", "attention") and "platform.storage" not in known:
        entry = {"id": "platform.storage", "title": TITLE["platform.storage"],
                 "what": disk["text"], "effect": None, "fix": None, "client": None}
        (watch if disk["state"] == "watch" else faults).append(entry)
    uploads = [ln for ln in lines if ln.get("stage") == "upload"]
    return {"sentence": sentence(check, len(faults), len(watch)),
            "checked_at": check.get("ran_at"), "age_s": check.get("age_s"),
            "stale": bool(check.get("stale")),
            "faults": faults, "watch": watch,
            "lines": [receiver_line(lines, summary.get("rows") or []), clock_line(reg),
                      _stage_line("Uploads", uploads, "/path", "Nothing uploads from this station."),
                      disk],
            "identity": summary.get("identity"), "refresh": check.get("refresh")}
