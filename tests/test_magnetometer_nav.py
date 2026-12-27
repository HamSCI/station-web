"""/api/features says whether this station runs the magnetometer page."""
import pytest
from fastapi.testclient import TestClient

from station_web.app import create_app

ROW = {"name": "gmag-webui", "label": "Magnetometer", "port": 8082}


@pytest.mark.parametrize("rows,shown", [
    ([ROW | {"active": "active"}], True),
    # installed on a station with no magnetometer: sigmond keeps it stopped
    ([ROW | {"active": "inactive"}], False),
    ([{"name": "ka9q-web", "port": 8081, "active": "active"}], False),
    ([], False),
    (["not a row", None], False),
])
def test_features_reports_a_running_magnetometer_page(tmp_settings, write_viewers, rows, shown):
    write_viewers(rows)
    with TestClient(create_app(tmp_settings)) as c:
        assert c.get("/api/features").json()["magnetometer"] is shown


def test_features_answers_without_a_viewer_list(tmp_settings):
    with TestClient(create_app(tmp_settings)) as c:
        assert c.get("/api/features").json()["magnetometer"] is False
