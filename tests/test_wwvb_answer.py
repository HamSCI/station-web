"""The WWVB box: minutes read out of the minutes WWVB sends, and the clock check."""
import json
import sqlite3
from datetime import datetime, timedelta, timezone

import pytest

from station_web.services import wwvb_answer as wa

NOW = datetime(2026, 12, 28, 14, 20, 30, tzinfo=timezone.utc)
CELL, CELLS = 1800, 48
FIRST = (int(NOW.timestamp()) // CELL - CELLS + 1) * CELL


def iso(t):
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


@pytest.fixture
def ledger(settings):
    settings.wwvb_dir.mkdir(parents=True, exist_ok=True)

    def put(at, **o):
        with open(settings.wwvb_dir / f"{at:%Y-%m-%d}.jsonl", "a") as fh:
            fh.write(json.dumps({"ts": iso(at), **o}) + "\n")

    def run(minutes, snr=30.0, lag=84, skip=lambda m: False, plausible=True):
        """The last ``minutes`` minutes: a pass for each, a frame where WWVB names one."""
        base = NOW.replace(second=0)
        for k in range(minutes, 1, -1):
            m = base - timedelta(minutes=k)
            at = m + timedelta(seconds=lag)
            put(at, kind="pass", snr_db=snr, frames=1)
            if wa.sends_minute(int(m.timestamp())) and not skip(m):
                put(at, kind="frame", minute=iso(m), plausible=plausible)
    put.run = run
    return put


def ask(settings):
    return wa.answer(settings, NOW, FIRST, CELL, CELLS)


def test_no_ledger_no_box(settings):
    assert ask(settings) is None


def test_wwvb_names_48_minutes_an_hour():
    hour = [wa.sends_minute(FIRST + 60 * i) for i in range(60)]
    assert sum(hour) == 48 and not any(hour[10:16]) and not any(hour[40:46]) and hour[9] and hour[16]


def test_a_full_hour_reads_as_full(settings, ledger):
    ledger.run(180)
    b = ask(settings)
    assert b["hour"][0] == b["hour"][1] >= 46
    assert b["cells"][-2] == [24, 24, 30.0]
    assert b["state"] == "ok" and b["agrees"] is True and b["snr_db"] == 30.0
    assert b["snr_bandwidth_hz"] == 7.1
    assert b["named"] == "14:18 UTC"
    assert b["arrival"] is None and b["timed"] is False


def test_the_day_reaches_into_yesterdays_file(settings, ledger):
    ledger.run(23 * 60)
    b = ask(settings)
    assert sum(1 for c in b["cells"] if c and c[0] == 24) >= 44
    assert b["cells"][0] is None                         # before the record began


def test_minutes_missed_show(settings, ledger):
    ledger.run(120, skip=lambda m: m.minute % 2 == 0)
    b = ask(settings)
    assert b["cells"][-2][:2] == [12, 24]


def test_one_minute_read_twice_counts_once(settings, ledger):
    ledger.run(180)
    ledger.run(180)
    assert ask(settings)["cells"][-2][:2] == [24, 24]


@pytest.mark.parametrize("wrong", [-3600, -60, 60, 3600])
def test_a_clock_on_the_wrong_minute_disagrees(settings, ledger, wrong):
    ledger.run(60)
    at = NOW - timedelta(seconds=1)
    ledger(at, kind="frame", plausible=True, minute=iso(at - timedelta(seconds=84 + wrong)))
    b = ask(settings)
    assert b["agrees"] is False and b["state"] == "attention" and "One of them is wrong" in b["text"]


@pytest.mark.parametrize("lag", [61, 97])
def test_the_decoders_usual_lag_agrees(settings, ledger, lag):
    ledger.run(60, lag=lag)
    assert ask(settings)["agrees"] is True


def test_implausible_frames_count_for_nothing(settings, ledger):
    ledger.run(60, plausible=False)
    b = ask(settings)
    assert b["named"] is None and b["hour"][0] == 0 and b["text"] == "WWVB hasn't come through in 24 hours."


def test_the_long_code_does_not_read_as_silence_but_an_hour_does(settings, ledger):
    ledger.run(120, skip=lambda m: m > NOW - timedelta(minutes=12))
    assert ask(settings)["state"] == "ok"
    ledger_file = settings.wwvb_dir / f"{NOW:%Y-%m-%d}.jsonl"
    ledger_file.unlink()
    ledger.run(120, skip=lambda m: m > NOW - timedelta(minutes=60))
    b = ask(settings)
    assert b["state"] == "none" and b["text"].startswith("WWVB last came through at 13:")


def test_a_stopped_decoder_says_so(settings, ledger):
    at = NOW - timedelta(hours=2)
    ledger(at, kind="pass", snr_db=20.0)
    b = ask(settings)
    assert b["state"] == "attention" and "decoder last ran" in b["text"]


def test_a_broken_line_costs_only_itself(settings, ledger):
    ledger.run(60)
    with open(settings.wwvb_dir / f"{NOW:%Y-%m-%d}.jsonl", "a") as fh:
        fh.write('{"ts": "2026-12\n[1]\nnull\n')
    assert ask(settings)["state"] == "ok"


def test_arrivals_measure_from_the_days_middle_and_shrug_off_strays(settings, ledger):
    ledger.run(60)
    c = sqlite3.connect(settings.storage["sqlite_path"])
    c.execute("CREATE TABLE L1_metrology_measurements (channel, timestamp_utc, minute_boundary_utc, raw_toa_ms, snr_db)")
    for i in range(240):
        t = NOW - timedelta(minutes=240 - i)
        ms = 15.0 if i < 200 else 18.0
        if i % 20 == 0:
            ms = -389.0
        c.execute("INSERT INTO L1_metrology_measurements VALUES ('WWVB_60',?,?,?,31.0)",
                  (t.isoformat(), int(t.timestamp()) // 60 * 60, ms))
        c.execute("INSERT INTO L1_metrology_measurements VALUES ('SHARED_5000',?,?,99,9)",
                  (t.isoformat(), int(t.timestamp()) // 60 * 60))
    c.commit(), c.close()
    assert ask(settings)["timed"] is True
    a = ask(settings)["arrival"]
    assert a[0] is None
    assert a[-4][1] == 0.0 and a[-1][1] == 3.0
    # The ledger covers the last hour only: the timed minutes fill the rest, and stay out of it.
    cells = ask(settings)["cells"]
    assert cells[-4] == [24, 24, 31.0] and cells[-1][2] == 30.0 and cells[0] is None


def test_timed_minutes_do_not_speak_for_a_silent_decoder(settings, ledger):
    ledger(NOW - timedelta(hours=2), kind="pass", snr_db=20.0)
    c = sqlite3.connect(settings.storage["sqlite_path"])
    c.execute("CREATE TABLE L1_metrology_measurements (channel, timestamp_utc, minute_boundary_utc, raw_toa_ms, snr_db)")
    t = NOW - timedelta(minutes=5)
    c.execute("INSERT INTO L1_metrology_measurements VALUES ('WWVB_60',?,?,15,30)", (t.isoformat(), int(t.timestamp())))
    c.commit(), c.close()
    assert ask(settings)["state"] == "attention"
