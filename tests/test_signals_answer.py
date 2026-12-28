"""WWV/H: a station is heard when its tick comes when its path says it should."""
import sqlite3
from datetime import datetime, timedelta, timezone

import pytest

from station_web.services import signals_answer as sa

NOW = datetime(2026, 12, 28, 0, 20, 30, tzinfo=timezone.utc)
CH = {5.0: "SHARED_5000", 10.0: "SHARED_10000", 25.0: "WWV_25000"}


@pytest.fixture
def db(settings):
    path = settings.storage["sqlite_path"]
    c = sqlite3.connect(path)
    c.execute("CREATE TABLE L2_timing_measurements (channel, timestamp_utc, minute_boundary_utc, station, "
              "frequency_mhz, snr_db, clock_offset_ms, propagation_mode)")
    c.execute("CREATE TABLE L2_detection_attempts (channel, timestamp_utc, detected)")

    def heard(st, mhz, ago_min, snr=20.0, off=0.2, n=1, mode="1F"):
        for i in range(n):
            t = NOW - timedelta(minutes=ago_min + i)
            c.execute("INSERT INTO L2_timing_measurements VALUES (?,?,?,?,?,?,?,?)",
                      (CH[mhz], t.isoformat(), int(t.timestamp()) // 60 * 60, st, mhz, snr, off, mode))
        c.commit()

    def listen(mhz, ago_min=1):
        c.execute("INSERT INTO L2_detection_attempts VALUES (?,?,1)",
                  (CH[mhz], (NOW - timedelta(minutes=ago_min)).isoformat()))
        c.commit()
    heard.listen = listen
    yield heard
    c.close()


def rows(settings):
    d = sa.answer(settings, NOW)
    return d, {(r["station"], r["mhz"]): r for r in d["rows"]}


def test_strength_and_the_sentence(settings, db):
    db.listen(5.0), db.listen(10.0)
    db("WWV", 5.0, 1, snr=27.0, n=20)
    db("WWV", 10.0, 1, snr=12.0, n=20)
    d, r = rows(settings)
    assert d["sentence"]["text"] == "WWV arrives on two frequencies, strongest on 5 MHz."
    assert "WWVH hasn't come through in 24 hours." in d["sentence"]["detail"]
    assert d["snr_bandwidth_hz"] == 100
    assert r["WWV", 5.0]["snr_db"] == 27.0 and r["WWV", 5.0]["minutes"] == 20


def test_a_leaked_tick_is_not_its_station(settings, db):
    db.listen(5.0)
    db("WWV", 5.0, 1, snr=27.0, n=20)
    db("WWVH", 5.0, 1, snr=18.0, off=-15.7, n=20)       # AC0G-ND: WWV's tick in WWVH's filter
    d, r = rows(settings)
    h = r["WWVH", 5.0]
    assert not h["now"] and h["minutes"] == 0 and h["other"] == 20 and d["set_aside"] == 20
    assert "WWVH arrives" not in d["sentence"]["text"]


def test_a_real_wwvh_counts_and_a_past_one_keeps_its_time(settings, db):
    db.listen(10.0)
    db("WWVH", 10.0, 120, off=-0.9, n=6)
    d, r = rows(settings)
    assert d["sentence"]["detail"].endswith("BPM hasn't come through in 24 hours.")
    assert "WWVH last came through at 22:20 UTC." in d["sentence"]["detail"]
    assert d["sentence"]["text"] == "No time station arrives right now."


def test_listening_is_not_hearing(settings, db):
    db.listen(25.0)                                     # "detected" on a dead channel
    d, r = rows(settings)
    assert set(r) == {("WWV", 25.0)} and r["WWV", 25.0]["cells"] == [None] * sa.CELLS


def test_a_silent_recorder_says_so(settings, db):
    db.listen(5.0, ago_min=60)
    db("WWV", 5.0, 60, n=10)
    d, _ = rows(settings)
    assert d["sentence"] == {"state": "attention", "text": "The recorder last listened for time stations 60 minutes ago."}


def test_half_hours_need_three_minutes(settings, db):
    db.listen(5.0)
    db("WWV", 5.0, 1, snr=20.0, n=2)
    db("WWV", 5.0, 60, snr=30.0, n=5)
    _, r = rows(settings)
    c = r["WWV", 5.0]["cells"]
    assert len(c) == 48 and c[47] is None and c[45] == [30.0, 5]


def test_a_stray_minute_did_not_come_through(settings, db):
    db.listen(10.0)
    db("WWVH", 10.0, 300, n=1)
    d, r = rows(settings)
    assert r["WWVH", 10.0]["last"] is None and "WWVH hasn't come through" in d["sentence"]["detail"]


def test_no_database(client):
    d = client.get("/api/pages/wwv").json()
    assert d["rows"] == [] and d["sentence"]["state"] == "none"


def test_the_page_draws_the_registry_and_no_other_coordinates(settings, db):
    from station_web.broadcast import DEFAULT_STATIONS
    db.listen(5.0)
    d, _ = rows(settings)
    want = {s.name: (s.latitude, s.longitude) for s in DEFAULT_STATIONS}
    assert all((p["lat"], p["lon"]) == want[p["name"]] for p in d["places"]) and d["here"]
