"""The new pages' data: one answer for Station, one for Science, and where
the framed pages live.  Each reads what station-web already reads."""
import logging

from fastapi import APIRouter

from station_web.config import config
from station_web.errors import internal_error
from station_web.services import science_list, station_answer, station_summary, sun_answer
from station_web.services import timing_authority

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
            "stages": check["stages"], "rows": summary["rows"], "storage": summary["storage"]}
    except Exception as e:
        raise internal_error(logger, "station answer", e)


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


@router.get("/frames")
def frames():
    """Where the browser finds the pages that other programs serve."""
    return {"contesting": config.contesting_url}
