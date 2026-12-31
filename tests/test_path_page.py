"""The Data path page (/path), from sigmond's `path` snapshot."""
import copy
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from station_web.services import path_answer as pa
from station_web.services import science_list

FIX = json.loads((Path(__file__).parent / "fixtures" / "snapshot" / "path.json").read_text())
STATIC = Path(__file__).resolve().parents[1] / "src" / "station_web" / "static"


@pytest.fixture
def put(settings, tmp_path):
    d, req = tmp_path / "snap", tmp_path / "req"
    d.mkdir()
    req.mkdir()
    settings.raw["status"] = {"snapshot_dir": str(d), "snapshot_request_dir": str(req)}

    def write(age_s=5, data=FIX["data"]):
        when = datetime.now(timezone.utc) - timedelta(seconds=age_s)
        (d / "path.json").write_text(json.dumps({**FIX, "ran_at": when.isoformat(), "data": data}))
    write.requests = lambda: sorted(p.name for p in req.iterdir())
    return write


def test_the_page_is_served_and_belongs_to_station(client):
    assert client.get("/path").text == (STATIC / "path.html").read_text()
    assert "'/path'" in (STATIC / "js" / "common.js").read_text()


def test_a_fresh_table_passes_through_and_asks_for_nothing(client, put):
    put()
    d = client.get("/api/pages/path").json()
    assert d["available"] and d["steps"] == list(pa.STEPS) and d["identity"]["callsign"] == "AC0G"
    by = {r["client"]: r for r in d["rows"]}
    assert by["psk-recorder"]["stopped"] == "decoded" and by["mag-recorder"]["stopped"] == "arrived"
    assert d["given_up"][0]["uploads"] == 3 and put.requests() == []


def test_an_older_table_still_shows_and_asks_for_its_own_snapshot_only(client, put):
    put(age_s=120)
    assert client.get("/api/pages/path").json()["available"]
    assert put.requests() == ["path"]


def _odd_cell():
    d = copy.deepcopy(FIX["data"])
    d["rows"][0]["cells"]["sent"]["state"] = "splendid"
    return d


@pytest.mark.parametrize("data", [None, [], {"schema": 1}, {**FIX["data"], "schema": 99}, _odd_cell()])
def test_a_missing_or_odd_answer_shows_no_table(client, put, data):
    put(data=data)
    d = client.get("/api/pages/path").json()
    assert d["available"] is False and d["rows"] == []


def test_no_snapshot_and_a_stale_one_show_no_table(client, put):
    assert client.get("/api/pages/path").json()["available"] is False
    put(age_s=3600)
    d = client.get("/api/pages/path").json()
    assert d["available"] is False and d["rows"] == [] and "too old" in d["detail"]
    assert put.requests() == ["path"]


def test_each_client_page_gets_its_own_rows(client, put):
    put()
    got = client.get("/api/pages/path/ft8").json()
    assert [r["client"] for r in got["rows"]] == ["psk-recorder", "meteor-scatter"]
    assert client.get("/api/pages/path/grape").json()["rows"][0]["client"] == "hf-timestd"
    assert client.get("/api/pages/path/nonsense").status_code == 404


def test_every_row_has_a_page_and_the_script_knows_the_same_pages():
    keys = {p["key"] for p in science_list.PAGES}
    assert set(pa.PAGE_ROWS) <= keys
    shown = {c for rows in pa.PAGE_ROWS.values() for c in rows}
    assert shown == {r["client"] for r in FIX["data"]["rows"]}
    js = (STATIC / "js" / "pages.js").read_text()
    line = next(ln for ln in js.splitlines() if "const PATH_KEYS" in ln)
    assert {k for k in pa.PAGE_ROWS if f"'{k}'" in line} == set(pa.PAGE_ROWS)


def test_the_front_page_uploads_tile_links_here(client, put):
    put()
    lines = client.get("/api/pages/station").json()["lines"]
    assert next(ln for ln in lines if ln["name"] == "Uploads")["href"] == "/path"
