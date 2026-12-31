"""The Setup page: a new station's four steps, from sigmond's `setup` snapshot.

sigmond decides every line (its ``setup_status.py``); this module adds one
opening sentence and asks for a fresh look while the page stays open.  A
missing or malformed snapshot says so and never reads as a pass.
"""
from __future__ import annotations

from typing import Any, Dict

from station_web.config import Settings
from station_web.services import snapshot

#: The open page asks again once the snapshot is this old.  sigmond answers
#: requests at most once per 30 s, whatever the page does.
LOOK_AGAIN_S = 30.0
STEPS = ("configure", "sensors", "data", "uploads", "switch")


def _read(settings: Settings) -> Dict[str, Any]:
    env = snapshot.read_snapshot("setup", settings)
    doc = env.get("data")
    good = (env["available"] and isinstance(doc, dict) and doc.get("schema") == 1
            and all(isinstance(doc.get(k), dict) for k in STEPS))
    return {"env": env, "doc": doc if good else None}


def sentence(doc: Dict[str, Any]) -> str:
    """The one thing to do next."""
    state, up = doc["switch"].get("state"), doc["uploads"]
    if state == "upload":
        return "This station is set up and sending."
    if not doc.get("new_station"):
        return "Someone paused this station's uploads."
    if doc["configure"].get("problems"):
        return "First, correct who and where this station is."
    if not doc["configure"].get("confirmed"):
        return "First, check who and where this station is."
    if up.get("blocked"):
        return "Something stands in the way of sending."
    if up.get("doubts"):
        return "Storing data.  Some things still need a look."
    return "Everything works.  Send the data when you are ready."


def front(settings: Settings) -> Dict[str, Any]:
    """What the Station page says about a new station; not new when unknown."""
    doc = _read(settings)["doc"]
    if doc is None:
        return {"new_station": False, "sentence": None}
    return {"new_station": bool(doc.get("new_station")), "sentence": sentence(doc)}


def answer(settings: Settings) -> Dict[str, Any]:
    got = _read(settings)
    env, doc = got["env"], got["doc"]
    if not env["available"] or (env["age_s"] or 0.0) > LOOK_AGAIN_S:
        snapshot.drop_request(settings, snapshot.SETUP_REQUEST)
    st = settings.station
    who = {"callsign": st.get("callsign"), "grid_square": str(st.get("grid_square") or "")[:6] or None}
    if doc is None or env["stale"]:
        old = doc is not None
        return {"available": False, "identity": who,
                "sentence": "Looking at the station...",
                "detail": ("The last look is too old to trust.  " if old else "")
                + "A new one takes about half a minute.  If this stays, the station's "
                  "software may be older than this page."}
    return {**doc, "available": True, "identity": who, "age_s": env["age_s"],
            "sentence": sentence(doc)}
