"""The Station page's sentence: with good data, old data and no data."""
import pytest

from station_web.services import station_answer as sa

IDENT = {"identity": {"callsign": "AC0G"}, "rows": [{"name": "ka9q-web", "installed": True}],
         "storage": {"available": True, "stores": [{"name": "root", "stage": "OK", "used_pct": 41.2}]}}
REG = {"available": True, "stale": False, "tier_active": "T6", "sigma": {"value": 3954, "unit": "ns"}}


def line(mark, stage="decode", cid="decode.psk", text="100 spots", fix=None):
    return {"mark": mark, "stage": stage, "id": cid, "label": "PSK", "text": text, "fix": fix,
            "client": "psk-recorder"}


def check(*lines, **kw):
    return {"available": True, "stale": False, "age_s": 30.0, "ran_at": "2026-12-27T20:00:00Z",
            "stages": [{"stage": "x", "lines": list(lines)}]} | kw


def say(chk, summary=IDENT, reg=REG):
    return sa.build(summary, chk, reg)


def test_all_good_says_working():
    d = say(check(line("ok")))
    assert d["sentence"] == {"state": "ok", "text": "Working.", "detail": "Every check passed."}
    assert d["faults"] == d["watch"] == []


def test_a_fault_never_hides():
    d = say(check(line("ok"), line("FAIL", text="no spots.  Fix: smd restart", fix="smd restart")))
    assert d["sentence"]["text"] == "One thing needs attention."
    p = d["faults"][0]
    assert p["what"] == "no spots." and p["fix"] == "smd restart" and "missing" in p["effect"]


def test_two_faults_count():
    assert say(check(line("FAIL"), line("FAIL")))["sentence"]["text"] == "Two things need attention."


def test_a_waiting_line_is_mentioned_but_no_fault():
    d = say(check(line("wait")))
    assert d["sentence"]["state"] == "ok" and d["sentence"]["detail"] == "One thing to keep an eye on."


@pytest.mark.parametrize("mark,words", [("ok", "found nothing wrong"),
                                        ("FAIL", "found one thing to attend to")])
def test_an_old_check_claims_nothing_about_now(mark, words):
    s = say(check(line(mark), stale=True, age_s=7300))["sentence"]
    assert s["state"] == "unknown"
    assert s["text"] == f"The last check {words}, 2 hours ago."
    assert "Working" not in s["text"]


@pytest.mark.parametrize("chk", [
    {"available": False, "stages": [], "error": "snapshot not written yet"},
    {"available": True, "stages": [], "stale": False}])
def test_no_check_never_reads_as_a_pass(chk):
    s = say(chk)["sentence"]
    assert s["state"] == "unknown" and "hasn't checked" in s["text"]
    assert s["detail"] == ""        # the page adds that a check is on its way


def test_a_check_that_cannot_be_read_says_why():
    s = say({"available": False, "stages": [], "error": "snapshot unreadable (OSError)"})["sentence"]
    assert s["detail"] == "snapshot unreadable (OSError)"


def test_the_disk_joins_the_list_when_only_the_ledger_worries():
    full = IDENT | {"storage": {"available": True, "stores": [
        {"name": "root", "stage": "WATCH", "used_pct": 80.7}]}}
    d = say(check(line("ok")), full)
    assert [p["id"] for p in d["watch"]] == ["platform.storage"]
    assert d["watch"][0]["what"] == "The main disk is 81 % full."
    both = say(check(line("FAIL", "platform", "platform.storage")), full)
    assert [p["id"] for p in both["faults"] + both["watch"]] == ["platform.storage"]


def test_a_disk_past_watch_counts_as_a_fault():
    full = IDENT | {"storage": {"available": True, "stores": [
        {"name": "root", "stage": "CRITICAL", "used_pct": 96}]}}
    assert say(check(line("ok")), full)["sentence"]["text"] == "One thing needs attention."


@pytest.mark.parametrize("reg,state,words", [
    (REG, "ok", "Set by a GPS pulse injected at the receiver's input (T6), good to about 4.0 µs."),
    ({"available": False}, "none", "No timing program"),
    (REG | {"stale": True, "age_s": 7300}, "unknown", "last reported 2 hours ago"),
    (REG | {"tier_active": None}, "attention", "No clock is trusted"),
])
def test_clock_line(reg, state, words):
    c = sa.clock_line(reg)
    assert c["state"] == state and words in c["text"]


def test_receiver_line_rests_on_decodes():
    r = lambda *ls: sa.receiver_line(list(ls), [])
    assert r(line("ok"), line("FAIL"))["text"] == "Feeding 1 of 2 decoding programs."
    assert r(line("FAIL"))["state"] == "attention"
    assert r()["state"] == "none"


def test_ago():
    assert [sa.ago(s) for s in (3, 600, 3600 * 3, 86400 * 4, None)] == [
        "just now", "10 minutes ago", "3 hours ago", "4 days ago", "at an unknown time"]


def test_route_answers_on_an_empty_station(client):
    d = client.get("/api/pages/station").json()
    assert d["sentence"]["state"] == "unknown"
