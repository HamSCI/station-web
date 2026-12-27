"""Science's opening sentence: quiet, disturbed, old and missing."""
import importlib

import httpx
import pytest

from station_web.services import sun_answer as sun

NOW = 1798411315.0
U = "http://127.0.0.1:8000/frc/api/spacewx"


def dash(**kw):
    d = {"enabled": True, "kp": {"kp3h": 2.0, "est": 1.33, "time": NOW - 200, "time3h": NOW - 9000,
                                 "bars": [[NOW - 9000, 2.0]]},
         "xray": {"class": "B4.0", "peak6h": "C1.2", "time": NOW - 300,
                  "spark": [[NOW - 600, 4e-7], [NOW - 300, 4e-7]]},
         "f107": {"flux": 103, "time": NOW - 9000}, "wind": {"speed": 414, "time": NOW - 200},
         "imf": {"bz": -3, "time": NOW - 200}, "protons": {"p10": 0.36, "time": NOW - 700},
         "scales": {k: {"scale": 0} for k in "RSG"}, "scales_time": NOW - 200}
    for k, v in kw.items():
        d[k] = (d[k] | v) if isinstance(v, dict) else v
    return d


def say(**kw):
    return sun.from_dashboard(dash(**kw), NOW)["sentence"]


def test_quiet():
    assert say()["text"] == "The Sun and the magnetic field are quiet."


@pytest.mark.parametrize("kw,text", [
    ({"kp": {"kp3h": 6.33}}, "The Sun is quiet and a G2 geomagnetic storm is under way."),
    ({"kp": {"kp3h": 4.0}}, "The Sun is quiet and the magnetic field is unsettled."),
    ({"kp": {"est": 5.0}}, "The Sun is quiet and a G1 geomagnetic storm is under way."),
    ({"xray": {"peak6h": "M2.3"}}, "The Sun flared to M2.3 in the last 6 hours and the magnetic field is quiet."),
])
def test_disturbed(kw, text):
    s = say(**kw)
    assert s["text"] == text and s["state"] == "attention"


def test_a_proton_storm_ends_the_quiet():
    s = say(protons={"p10": 25.0})
    assert "radiation storm" in s["text"] and s["state"] == "attention"


def test_old_xrays_leave_the_sun_out():
    s = say(xray={"time": NOW - 7200})
    assert s["text"] == "The magnetic field is quiet."
    assert "the Sun's X-rays" in s["detail"]


def test_all_old_claims_nothing():
    s = say(xray={"time": NOW - 9e4}, kp={"time": NOW - 9e4, "time3h": NOW - 9e4},
            protons={"time": NOW - 9e4})
    assert s["state"] == "unknown" and "no recent reading" in s["text"]


def test_old_readings_still_show_and_say_so():
    r = {x["name"]: x for x in sun.from_dashboard(dash(xray={"time": NOW - 7200}), NOW)["readings"]}
    assert r["X-rays"]["old"] and r["X-rays"]["age_s"] == 7200
    assert not r["Kp"]["old"]


@pytest.mark.parametrize("junk", [{"enabled": True}, {"enabled": True, "kp": None, "xray": [], "wind": "x"},
                                  dash(kp={"kp3h": "2"}, xray={"spark": [[1], None, ["a", 2]]})])
def test_malformed_answers_do_not_raise(junk):
    assert sun.from_dashboard(junk, NOW)["sentence"]["text"]


def _clear():
    """test_core_split imports the package afresh, so the app may hold another
    copy of the module than this file does.  Empty both caches."""
    for mod in (sun, importlib.import_module("station_web.routers.pages").sun_answer):
        mod._cache.clear()


@pytest.fixture
def web(monkeypatch):
    _clear()
    calls = []

    def install(answer):
        def get(url, **kw):
            calls.append(url)
            if isinstance(answer, Exception):
                raise answer
            return httpx.Response(200, json=answer)
        monkeypatch.setattr(sun.httpx, "get", get)
        return calls
    yield install
    _clear()


def test_one_fetch_serves_every_reader(web, monkeypatch):
    monkeypatch.setattr(sun.time, "time", lambda: NOW)
    calls = web(dash())
    assert sun.fetch(U, 100.0) and sun.fetch(U, 150.0)
    assert len(calls) == 1
    sun.fetch(U, 161.0)
    assert len(calls) == 2


def test_an_old_answer_is_asked_again_soon(web, monkeypatch):
    monkeypatch.setattr(sun.time, "time", lambda: NOW + 9000)
    calls = web(dash())
    sun.fetch(U, 100.0), sun.fetch(U, 103.0), sun.fetch(U, 106.0)
    assert len(calls) == 2


def test_without_the_dashboard_physics_answers(web, seeded_client):
    web(httpx.ConnectError("no"))
    d = seeded_client.get("/api/pages/sun").json()
    assert "hamsci-physics" in d["source"]
    assert {r["name"] for r in d["readings"]} == {"Kp", "Solar flux"}
    assert "X-rays" in d["sentence"]["detail"] or d["sentence"]["state"] == "unknown"


def test_with_neither_the_page_says_so(web, client):
    web(httpx.ConnectError("no"))
    d = client.get("/api/pages/sun").json()
    assert d["readings"] == [] and d["sentence"]["state"] == "unknown"


def test_only_the_station_itself_is_asked(web, client):
    calls = web(httpx.ConnectError("no"))
    client.get("/api/pages/sun")
    assert calls == ["http://127.0.0.1:8000/frc/api/spacewx"]


@pytest.mark.parametrize("url", ["https://services.swpc.noaa.gov/x", "http://10.0.0.5/x", "http://localhost/x",
                                 "http://127.0.0.1.example.org/x", "http://127.0.0.1@example.org/x",
                                 "ftp://127.0.0.1/x", "", "http://["])
def test_no_other_machine_is_ever_asked(web, url):
    calls = web(dash())
    assert sun.fetch(url, 100.0) is None and calls == []


def test_ipv6_loopback_counts(web):
    assert web(dash()) == [] and sun.fetch("http://[::1]:8000/x", 100.0)
