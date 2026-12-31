"""The Setup page (/setup): a new station's four steps, from sigmond's snapshot."""
import copy
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from station_web.services import setup_answer as sa

FIX = json.loads((Path(__file__).parent / "fixtures" / "snapshot" / "setup.json").read_text())
STATIC = Path(__file__).resolve().parents[1] / "src" / "station_web" / "static"


@pytest.fixture
def put(settings, tmp_path):
    d, req = tmp_path / "snap", tmp_path / "req"
    d.mkdir()
    req.mkdir()
    settings.raw["status"] = {"snapshot_dir": str(d), "snapshot_request_dir": str(req)}

    def write(age_s=5, data=FIX["data"]):
        when = datetime.now(timezone.utc) - timedelta(seconds=age_s)
        (d / "setup.json").write_text(json.dumps({**FIX, "ran_at": when.isoformat(), "data": data}))
    write.requests = lambda: sorted(p.name for p in req.iterdir())
    return write


def doc(**over):
    return {**copy.deepcopy(FIX["data"]), **over}


def test_the_page_is_served_and_belongs_to_station(client):
    assert client.get("/setup").text == (STATIC / "setup.html").read_text()
    assert "'/setup'" in (STATIC / "js" / "common.js").read_text()


def test_a_fresh_look_passes_through_and_asks_for_nothing(client, put):
    put()
    d = client.get("/api/pages/setup").json()
    assert d["available"] and d["data"]["lines"] and d["identity"]["callsign"] == "AC0G"
    assert put.requests() == []


def test_a_look_older_than_30_s_asks_for_its_own_snapshot_only(client, put):
    put(age_s=45)
    assert client.get("/api/pages/setup").json()["available"]
    assert put.requests() == ["setup"]


@pytest.mark.parametrize("data", [None, [], {"schema": 1}, {**FIX["data"], "schema": 99}])
def test_a_missing_or_odd_answer_never_reads_as_a_pass(client, put, data):
    put(data=data)
    d = client.get("/api/pages/setup").json()
    assert d["available"] is False and "sensors" not in d
    assert client.get("/api/pages/station").json()["setup"]["new_station"] is False


def test_a_stale_answer_shows_no_result(client, put):
    put(age_s=3600)
    d = client.get("/api/pages/setup").json()
    assert d["available"] is False and "too old" in d["detail"] and put.requests() == ["setup"]


def test_the_front_page_points_a_new_station_to_setup(client, put):
    put()
    assert client.get("/api/pages/station").json()["setup"]["new_station"] is True
    put(data=doc(new_station=False, switch={"state": "upload"}))
    assert client.get("/api/pages/station").json()["setup"]["new_station"] is False


def test_the_sentence_names_the_next_thing():
    one = FIX["data"]["configure"]
    up = FIX["data"]["uploads"]
    say = sa.sentence
    assert "still need a look" in say(doc())
    assert say(doc(uploads={**up, "doubts": []})).startswith("Everything works")
    assert "check who and where" in say(doc(configure={**one, "confirmed": None}))
    assert "correct who and where" in say(doc(configure={**one, "problems": ["x"]}))
    assert "in the way" in say(doc(uploads={**up, "blocked": ["x"]}))
    assert "sending" in say(doc(switch={"state": "upload"}))
    assert "paused" in say(doc(new_station=False))
