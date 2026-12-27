"""The clients under Science: which this station runs, and one line for each.

The groups and the plain names live here until each client declares its own
page in ``deploy.toml`` (redesign, step 6).  Everything else comes from
sigmond's snapshots, so a line never says more than sigmond's check found.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from station_web.services.station_answer import _FIX, _lines, clock_line

#: key, title, question, the clients that feed it, the watch commands, and
#: today's pages that hold its charts until its own page takes them in.
PAGES: List[Dict[str, Any]] = [
    {"key": "timing", "group": "Time", "title": "Timing", "clients": ["hf-timestd"],
     "question": "Which clock do we trust, and how far off could it be?",
     "watch": ["smd timing"],
     "links": [["Clocks, registration and budget", "/static/metrology.html"]]},
    {"key": "wwv", "group": "Time", "title": "WWV/H", "clients": ["hf-timestd"],
     "question": "How do WWV, WWVH, BPM and WWVB arrive here?", "watch": [],
     "links": [["Signal, modes and paths", "/static/propagation.html"],
               ["Doppler, phase and TEC", "/static/ionosphere.html"],
               ["Test signal", "/static/test_signal.html"]]},
    {"key": "wspr", "group": "Spots", "title": "WSPR", "clients": ["wspr-recorder"],
     "question": "Which beacons do we hear, and how strong?", "watch": ["smd watch wspr"],
     "links": []},
    {"key": "ft8", "group": "Spots", "title": "FT8, FT4 and MSK144",
     "clients": ["psk-recorder", "meteor-scatter"],
     "question": "Who do we hear, and from where?  Who came by way of a meteor?",
     "watch": ["smd watch psk", "smd watch meteor"], "links": []},
    {"key": "chirps", "group": "Soundings", "title": "Chirps", "clients": ["chirp-recorder"],
     "question": "Which CODAR sweeps do we hear, and with what delays?",
     "watch": ["smd watch chirp"], "links": []},
    {"key": "hfdl", "group": "Soundings", "title": "HFDL", "clients": ["hfdl-recorder"],
     "question": "Which aircraft ground stations do we hear, and with what delay?",
     "watch": ["smd watch hfdl"], "links": []},
    {"key": "digisonde", "group": "Soundings", "title": "Digisonde",
     "clients": ["digisonde-recorder"],
     "question": "What did each sounder's sweep show?", "watch": [], "links": []},
    {"key": "hf-tec", "group": "Soundings", "title": "HF-TEC", "clients": ["hf-tec"],
     "question": "How many electrons lie along each beacon's path?",
     "watch": ["smd watch hf-tec"], "links": []},
    {"key": "superdarn", "group": "Soundings", "title": "SuperDARN",
     "clients": ["superdarn-sounder"], "question": "Which SuperDARN radars do we hear?",
     "watch": ["smd watch superdarn"], "links": []},
    {"key": "vtec", "group": "Sky and field", "title": "GNSS VTEC",
     "clients": ["hamsci-physics"], "question": "How many electrons stand overhead?",
     "watch": [], "links": [["Electron content", "/static/ionosphere.html"]]},
    {"key": "magnetometer", "group": "Sky and field", "title": "Magnetometer",
     "clients": ["mag-recorder"], "question": "What did the magnetic field do today?",
     "watch": ["smd watch mag"], "links": [["Live readings", "/viewer/gmag-webui/"]]},
    {"key": "grape", "group": "Sky and field", "title": "GRAPE", "clients": ["hamsci-physics"],
     "question": "Did yesterday's Doppler data arrive?", "watch": [],
     "links": [["Days recorded and sent", "/static/grape.html"]]},
]
GROUPS = ("Time", "Spots", "Soundings", "Sky and field")
#: Check lines that speak for one page, where a client feeds more than one.
CHECK_IDS = {"grape": ("sink.grape",), "vtec": ()}


def _cap(text: Any) -> str:
    t = _FIX.sub("", str(text or "")).strip()
    return t[:1].upper() + t[1:] + ("" if t.endswith((".", "?")) or not t else ".")


def _held(client: str, summary: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """The client's largest holding on disk, from the storage ledger.  Its
    ``days_held`` divides that size by the present writing rate, so it says
    nothing about how old the data is, and no page shows it."""
    rows = [c for c in (summary.get("storage") or {}).get("clients") or []
            if c.get("client") == client and c.get("held")]
    return max(rows, key=lambda c: c["held"], default=None)


def _client(name: str, page: str, summary: Dict[str, Any], lines: List[dict]) -> Optional[dict]:
    row = next((r for r in summary.get("rows") or []
                if r.get("name") == name and r.get("installed")), None)
    if row is None:
        return None
    own = [ln for ln in lines if ln.get("client") == name
           and (page not in CHECK_IDS or ln.get("id") in CHECK_IDS[page])]
    inst = row.get("instances") or {}
    held = _held(name, summary)
    return {"name": name, "version": row.get("local"), "active": inst.get("active"),
            "instances": inst.get("rows"),
            "checks": [{"mark": ln.get("mark"), "label": ln.get("label"),
                        "text": _cap(ln.get("text")), "id": ln.get("id")} for ln in own],
            "held": held.get("held") if held else None,
            "stopped_by_storage": bool(held and held.get("stopped_by_storage"))}


def _say(page: Dict[str, Any], clients: List[dict], reg: Dict[str, Any]) -> Dict[str, Any]:
    """(state, text): the page's one line.  Silence never reads as a pass."""
    if page["key"] == "timing" and reg.get("available"):
        line = clock_line(reg)
        return {"state": line["state"], "text": line["text"]}
    marks = [c for cl in clients for c in cl["checks"]]
    rank = {"FAIL": 3, "wait": 2, "ok": 1}
    if marks:
        worst = max(rank.get(m["mark"], 0) for m in marks)
        state = {3: "attention", 2: "watch", 1: "ok"}.get(worst, "none")
        return {"state": state, "text": "  ".join(m["text"] for m in marks if m["text"])}
    if any(cl["stopped_by_storage"] for cl in clients):
        return {"state": "attention", "text": "Stopped, because the disk is too full."}
    if any(cl["active"] or cl["held"] for cl in clients):
        return {"state": "none", "text": page["question"]}
    return {"state": "idle", "text": "Installed, with nothing to show yet."}


def science_list(summary: Dict[str, Any], check: Dict[str, Any], reg: Dict[str, Any],
                 magnetometer: Optional[bool] = None) -> List[Dict[str, Any]]:
    """Each group with the pages this station has.  A page whose clients are
    not installed is left out; one that is installed and idle says so."""
    lines = _lines(check)
    out = []
    for group in GROUPS:
        rows = []
        for page in (p for p in PAGES if p["group"] == group):
            clients = [c for c in (_client(n, page["key"], summary, lines)
                                   for n in page["clients"]) if c]
            if not clients or (page["key"] == "magnetometer" and magnetometer is False):
                continue
            rows.append({k: page[k] for k in ("key", "title", "question", "watch", "links")}
                        | {"say": _say(page, clients, reg), "clients": clients})
        if rows:
            out.append({"group": group, "pages": rows})
    return out
