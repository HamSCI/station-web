"""The Timing page's answer: honest about which numbers can disagree."""
import pytest

from station_web.services import timing_answer as ta


def reg(**k):
    return {"available": True, "stale": False, "age_s": 5.0, "tier_active": "T6",
            "tiers_available": ["T6", "T4"], "witnesses": ["T4", "T2"],
            "sigma": {"value": 3974, "unit": "ns"}, "last_transition_utc": "2026-12-27T20:02:04Z",
            "registration": {"residual_vs_t6_ms": 0.989, "sigma_ms": 0.707, "age_s": 0.1,
                             "stations": ["WWV"]},
            "host_clock": {"verdict": "ok", "witnesses": [
                {"name": "T4", "value": 0.034, "unit": "ms"}, {"name": "T2", "value": 9.3, "unit": "ms"}]},
            } | k


HIST = {"estimators": {"t4": {"offset_ms": [-0.03], "sigma_ms": [2.0]},
                       "t3": {"offset_ms": [-0.0107], "sigma_ms": [0.81]}}}


def by_tier(r, h=HIST):
    return {c["tier"]: c for c in ta.clocks(r, h)}


def test_the_sentence_names_the_clock_and_the_doubt():
    assert ta.sentence(reg())["text"] == ("We trust a GPS pulse injected at the receiver's input.  "
                                          "Our times could be off by 4.0 µs.")


@pytest.mark.parametrize("r,state,start", [
    ({"available": False}, "none", "No timing program"),
    (reg(stale=True, age_s=7200), "unknown", "We don't know"),
    (reg(tier_active=None), "attention", "No clock is trusted")])
def test_silence_never_reads_as_a_good_clock(r, state, start):
    s = ta.sentence(r)
    assert s["state"] == state and s["text"].startswith(start)


def test_radio_uses_its_own_registration_never_the_calibrated_value():
    t3 = by_tier(reg())["T3"]
    assert (t3["offset_ms"], t3["sigma_ms"]) == (0.989, 0.707)      # not -0.0107
    old = reg(registration={"residual_vs_t6_ms": 0.989, "sigma_ms": 0.7, "age_s": 4000.0})
    assert by_tier(old)["T3"]["offset_ms"] is None                  # and none, once it is old


def test_network_clocks_say_they_come_by_way_of_the_computer():
    c = by_tier(reg())
    assert "computer" in c["T4"]["how"] and c["T4"]["offset_ms"] == 0.034
    assert c["T2"]["sigma_ms"] is None and "T5" not in c


def test_agreement_needs_a_doubt_on_both_sides():
    assert ta.agreement(ta.clocks(reg(), HIST)) == {"state": "ok", "text": "All 3 agree.  We use T6, the narrowest."}
    off = reg(registration={"residual_vs_t6_ms": 5.0, "sigma_ms": 0.7, "age_s": 1.0})
    assert ta.agreement(ta.clocks(off, HIST))["text"] == "T3 disagrees with T6."
    alone = reg(registration={}, host_clock={})
    assert ta.agreement(ta.clocks(alone, {}))["state"] == "none"


def test_radio_in_use_compares_with_itself():
    c = by_tier(reg(tier_active="T3", tiers_available=["T3"], witnesses=[], host_clock={},
                    sigma={"value": 0.8, "unit": "ms"}))
    assert c["T3"]["offset_ms"] == 0.0 and c["T3"]["role"] == "in use" and set(c) == {"T3"}


def test_routes_answer_without_any_timing_program(client):
    d = client.get("/api/pages/timing").json()
    assert d["sentence"]["state"] == "none" and d["clocks"] == []
    p = client.get("/api/pages/timing/24h").json()
    assert p["available"] is False and p["points"] == []
    assert client.get("/api/pages/timing/9y").status_code == 404


def test_period_carries_the_history(client, settings, tmp_path):
    from datetime import timedelta
    import timing_fixture as tf
    from station_web.timeutil import utcnow
    now = utcnow()
    rows = [tf.history_row(now - timedelta(minutes=10 - i), i, "T4" if i < 3 else "T6") for i in range(10)]
    settings.authority_history_path.parent.mkdir(parents=True, exist_ok=True)
    tf.write_history(settings.authority_history_path, rows)
    p = client.get("/api/pages/timing/6h").json()
    assert len(p["points"]) == 10 and p["n_changes"] == 1 and p["changes"][0]["to"] == "T6"
    assert p["points"][-1][2] == "T6" and p["points"][-1][1] == pytest.approx(rows[-1]["sigma_ns"] / 1e6, rel=1e-3)
