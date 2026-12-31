"""The new pages' data: one answer for Station, one for Science, and where
the framed pages live.  Each reads what station-web already reads."""
import logging

from fastapi import APIRouter, HTTPException, Request

from station_web.config import config
from station_web.errors import internal_error
from station_web.security import same_origin
from station_web.services import path_answer, science_list, setup_answer, station_answer, station_summary, sun_answer
from station_web.services import timing_answer, timing_authority, watch_rows, wwvb_phase_answer

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/pages", tags=["pages"])


def _facts():
    return (station_summary.station_summary(config), station_summary.check_view(config),
            timing_authority.registration_snapshot(config))


@router.get("/station")
def station():
    try:
        summary, check, reg = _facts()
        return station_answer.build(summary, check, reg) | {
            "stages": check["stages"], "rows": summary["rows"], "storage": summary["storage"],
            "setup": setup_answer.front(config)}
    except Exception as e:
        raise internal_error(logger, "station answer", e)


@router.get("/setup")
def setup():
    """A new station's four steps, as sigmond's `smd setup` found them."""
    try:
        return setup_answer.answer(config)
    except Exception as e:
        raise internal_error(logger, "setup steps", e)


@router.get("/path")
def data_path():
    """Each client's data, step by step, as sigmond's `smd path` found it."""
    try:
        return path_answer.answer(config)
    except Exception as e:
        raise internal_error(logger, "data path", e)


@router.get("/path/{key}")
def data_path_of(key: str):
    """The same rows for one client's page."""
    if key not in path_answer.PAGE_ROWS:
        raise HTTPException(status_code=404, detail="no data path for this page")
    try:
        return path_answer.answer(config, key)
    except Exception as e:
        raise internal_error(logger, "data path", e)


@router.get("/science")
def science():
    try:
        summary, check, reg = _facts()
        viewers = summary.get("viewers")
        mag = None if viewers is None else any(
            v.get("name") == "gmag-webui" and v.get("active") == "active"
            for v in viewers.get("viewers") or [] if isinstance(v, dict))
        return {"groups": science_list.science_list(summary, check, reg, mag),
                "checked_at": check["ran_at"], "age_s": check["age_s"], "stale": check["stale"],
                "identity": summary["identity"]}
    except Exception as e:
        raise internal_error(logger, "science list", e)


@router.get("/sun")
def sun():
    try:
        return sun_answer.sun_answer(config)
    except Exception as e:
        raise internal_error(logger, "space weather answer", e)


@router.post("/watch/{name}")
def watch(name: str, request: Request, since: float = 0.0):
    """A client's live rows.  A POST, because asking starts the watch."""
    if not same_origin(request.headers):
        raise HTTPException(status_code=403, detail="watch requests must come from this page")
    if name not in watch_rows.WATCHES:
        raise HTTPException(status_code=404, detail="no such watch")
    try:
        return watch_rows.watch_rows(config, name, since)
    except Exception as e:
        raise internal_error(logger, "live rows", e)


@router.get("/timing")
def timing():
    try:
        return timing_answer.answer(config)
    except Exception as e:
        raise internal_error(logger, "timing answer", e)


@router.get("/timing/{period}")
def timing_period(period: str):
    if period not in timing_answer.PERIODS:
        raise HTTPException(status_code=404, detail="no such period")
    try:
        return timing_answer.period(config, period)
    except Exception as e:
        raise internal_error(logger, "timing over a period", e)


@router.get("/wwv")
def wwv():
    try:
        # Reads the product database through hamsci-dsp, which a core-only
        # station lacks; this router must load there all the same.
        from station_web.services import signals_answer
    except ImportError:
        return {"sentence": {"state": "none", "text": "This station keeps no record of time stations."},
                "age_s": None, "rows": [], "set_aside": 0, "here": None, "places": [], "wwvb": None}
    try:
        return signals_answer.answer(config)
    except Exception as e:
        raise internal_error(logger, "time station answer", e)


@router.get("/wwvb-phase/{period}")
def wwvb_phase(period: str):
    if period not in wwvb_phase_answer.PERIODS:
        raise HTTPException(status_code=404, detail="no such period")
    try:
        return wwvb_phase_answer.period(config, period)
    except Exception as e:
        raise internal_error(logger, "WWVB phase", e)


@router.get("/frames")
def frames():
    """Where the browser finds the pages that other programs serve."""
    return {"contesting": config.contesting_url}
