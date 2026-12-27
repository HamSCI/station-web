"""What this station's station-web serves: whether the science routers
loaded, which ones the app skipped for want of their imports, and whether
the station runs the magnetometer page (gmag-webui)."""
from fastapi import APIRouter, Request

from station_web.services.snapshot import read_snapshot

router = APIRouter(prefix="/features", tags=["features"])


def _magnetometer(settings) -> bool:
    """gmag-webui runs here, by sigmond's viewer list.  A station without a
    magnetometer has it installed but stopped, so installed is not enough."""
    data = read_snapshot("viewers", settings).get("data")
    rows = data.get("viewers") if isinstance(data, dict) else None
    return any(isinstance(r, dict) and r.get("name") == "gmag-webui"
               and r.get("active") == "active"
               for r in (rows if isinstance(rows, list) else []))


@router.get("")
def features(request: Request):
    skipped = list(getattr(request.app.state, "skipped_routers", []))
    return {"science": not skipped, "skipped": skipped,
            "magnetometer": _magnetometer(request.app.state.settings)}
