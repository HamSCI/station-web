"""The Data path page: each client's data, step by step, from sigmond's
`path` snapshot.

sigmond decides every cell (its ``data_path.py``); this module checks the
document, asks for a fresh one while somebody looks, and picks the rows that
belong on a client's own page.  A missing or old snapshot shows no table.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from station_web.config import Settings
from station_web.services import snapshot

#: The table costs the station about 3 s of CPU, so an open page asks once a
#: minute and a half and no more.
LOOK_AGAIN_S = 90.0
STEPS = ("received", "decoded", "stored", "sent", "arrived")
STATES = ("yes", "no", "wait", "unknown", "unused", "blocked")
#: A client's page (science_list key) -> the rows it shows.
PAGE_ROWS = {"wspr": ("wspr-recorder",), "ft8": ("psk-recorder", "meteor-scatter"),
             "chirps": ("chirp-recorder",), "hfdl": ("hfdl-recorder",),
             "vtec": ("hamsci-physics",), "magnetometer": ("mag-recorder",),
             "grape": ("hf-timestd",)}


def _good_row(r: Any) -> bool:
    return (isinstance(r, dict) and isinstance(r.get("label"), str)
            and isinstance(r.get("cells"), dict)
            and all(isinstance(r["cells"].get(s), dict)
                    and r["cells"][s].get("state") in STATES for s in STEPS))


def answer(settings: Settings, key: Optional[str] = None) -> Dict[str, Any]:
    """The whole table, or with `key` the rows of one client's page."""
    env = snapshot.read_snapshot("path", settings)
    if not env["available"] or (env["age_s"] or 0.0) > LOOK_AGAIN_S:
        snapshot.drop_request(settings, snapshot.PATH_REQUEST)
    st = settings.station
    out: Dict[str, Any] = {"identity": {
        "callsign": st.get("callsign"),
        "grid_square": str(st.get("grid_square") or "")[:6] or None}}
    doc = env.get("data")
    good = (env["available"] and isinstance(doc, dict) and doc.get("schema") == 1
            and isinstance(doc.get("rows"), list) and all(map(_good_row, doc["rows"])))
    if not good or env["stale"]:
        return out | {"available": False, "sentence": "Following the data...", "rows": [],
                      "detail": ("The last look is too old to trust.  " if good else "")
                      + "A new one takes about half a minute.  If this stays, the station's "
                        "software may be older than this page."}
    rows: List[dict] = doc["rows"]
    if key is not None:
        rows = [r for r in rows if r.get("client") in PAGE_ROWS.get(key, ())]
    return out | {"available": True, "age_s": env["age_s"], "steps": list(STEPS), "rows": rows,
                  "sentence": doc.get("sentence") or "", "machine": doc.get("machine"),
                  "given_up": doc.get("given_up") or []}
