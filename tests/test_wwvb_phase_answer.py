"""The WWVB phase chart: each count from its own zero, and what it can't say."""
import json
from datetime import datetime, timedelta, timezone

import pytest

from station_web.services import wwvb_phase_answer as pa

NOW = datetime(2026, 12, 28, 14, 20, 30, tzinfo=timezone.utc)
END = NOW.timestamp()
US = 1 / pa.CYCLE_US                                     # one microsecond, in cycles


@pytest.fixture
def put(settings):
    d = settings.data_root / "wwvb_phase"
    d.mkdir()

    def put(ago_s, cycles, run=1, weak=False, gpsdo="locked", level=-100.0, **o):
        t = END - ago_s
        day = datetime.fromtimestamp(t, timezone.utc)
        with open(d / f"phase-{day:%Y%m%d}.jsonl", "a") as fh:
            fh.write(json.dumps({"kind": "phase", "t": t, "run": run, "cycles": cycles, "weak": weak,
                                 "level_db": level, "gpsdo": gpsdo, **o}) + "\n")
    return put


def ask(settings, name="24h"):
    return pa.period(settings, name, NOW)


def test_no_folder_no_chart(settings):
    d = ask(settings)
    assert d["kept"] is False and d["points"] == []


def test_a_station_that_listens_to_wwvb_is_told_apart(settings):
    assert ask(settings)["listens"] is False
    settings.wwvb_dir.mkdir(parents=True)
    d = ask(settings)
    assert d["listens"] is True and d["kept"] is False      # the page says "doesn't record it yet"


def test_a_quiet_period_still_shows_the_part(settings, put):
    put(10 * 86400, 0.0)
    assert ask(settings)["kept"] is True and ask(settings)["points"] == []


def test_rising_cycles_read_as_earlier_in_microseconds(settings, put):
    for ago in range(3600, 0, -10):
        put(ago, 7.0 + (3 * US if ago < 1800 else 0))
    d = ask(settings)
    assert d["points"][0][1] == 0 and d["points"][-1][1] == pytest.approx(3.0, abs=0.01)
    assert "within 3.0 µs" in d["text"] and "0.9 km" in d["text"] and "last reading" not in d["text"]


def test_each_count_starts_from_its_own_zero(settings, put):
    for ago in range(3600, 1800, -10):
        put(ago, 100.0, run=1)
    for ago in range(1800, 0, -10):
        put(ago, 5.0, run=2)
    d = ask(settings)
    assert d["counts"] == 2 and {p[1] for p in d["points"]} == {0.0}


def test_two_counts_in_one_cell_stay_two_points(settings, put):
    put(1000, 1.0, run=1)
    put(999, 9.0, run=2)
    assert [p[4] for p in ask(settings, "7d")["points"]] == [1, 2]


def test_a_clear_reading_outranks_a_weak_one_and_weak_alone_says_so(settings, put):
    base = END - END % 60 - 600
    for k, (c, weak) in enumerate([(0.0, False), (0.5, True), (0.5, True)]):
        put(END - (base + 10 * k), c, weak=weak)
    put(END - (base + 70), 0.5, weak=True)
    d = ask(settings)
    assert [p[3] for p in d["points"]] == [False, True] and d["points"][0][1] == 0
    assert d["points"][1][1] == pytest.approx(8.33, abs=0.01)


def test_every_reading_weak(settings, put):
    put(20, 0.0, weak=True)
    put(10, 0.0, weak=True)
    assert ask(settings)["text"] == "Every reading in this period was weak."


def test_it_reads_yesterday_and_leaves_out_what_came_before(settings, put):
    put(23 * 3600, 0.0)
    put(25 * 3600, 0.0)
    put(60, 0.0)
    assert len(ask(settings)["points"]) == 2 and len(ask(settings, "6h")["points"]) == 1
    assert len(ask(settings, "7d")["points"]) == 3


def test_a_stopped_record_says_when(settings, put):
    put(7200, 0.0)
    put(3600, 0.0)
    assert "The last reading came at Dec 28, 13:20 UTC." in ask(settings)["text"]


@pytest.mark.parametrize("said,words", [
    (["locked"] * 4, None), (["absent"] * 4, "Nothing here says"), ([None] * 4, "Nothing here says"),
    (["locked"] * 3 + ["holdover"], "For 25 % of this period"),
    (["absent"] * 3 + ["unlocked"], "For 25 % of this period"),
    (["locked"] * 3 + ["absent"], "For part of this period")])
def test_the_receivers_clock(settings, put, said, words):
    for k, g in enumerate(said):
        put(100 - 10 * k, 0.0, gpsdo=g)
    got = ask(settings)["gps"]
    assert got is None if words is None else words in got


def test_broken_rows_are_left_out(settings, put):
    put(28, 0.0)
    put(26, None)
    put(24, float("nan"))
    with open(settings.data_root / "wwvb_phase" / "phase-20261228.jsonl", "a") as fh:
        fh.write("{half a li\n[1]\n")
    put(20, 0.0, level=None)
    d = ask(settings)
    assert len(d["points"]) == 1 and d["points"][0][2] == -100.0


def test_night_at_both_ends(settings, put):
    pytest.importorskip("hamsci_physics.solar_zenith")
    put(60, 0.0)
    # Fort Collins sees this window open just before its sunrise: a scrap of night too.
    fc, here = [s for s in ask(settings)["dark"] if s[1] - s[0] > 3600]
    # Columbia MO on 28 December: the sun sets near 22:55 and rises near 13:27 UTC.
    at = lambda h, m, day: datetime(2026, 12, day, h, m, tzinfo=timezone.utc).timestamp()
    assert here[0] == pytest.approx(at(22, 55, 27), abs=900)
    assert here[1] == pytest.approx(at(13, 27, 28), abs=900)
    assert fc[0] > here[0] and fc[1] > here[1]            # Fort Collins lies west


def test_the_route(client, put):
    r = client.get("/api/pages/wwvb-phase/24h")
    assert r.status_code == 200 and r.json()["kept"] is True
    assert client.get("/api/pages/wwvb-phase/9y").status_code == 404
