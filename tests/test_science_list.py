"""Science lists what a station runs, and says no more than its check found."""
from station_web.services.science_list import GROUPS, PAGES, science_list


def row(name, installed=True, active=0):
    return {"name": name, "installed": installed, "local": "abc1234",
            "instances": {"rows": active, "active": active}}


def summary(*rows, clients=()):
    return {"rows": list(rows), "storage": {"clients": list(clients)}}


def check(*lines):
    return {"stages": [{"lines": [dict(zip(("client", "mark", "id", "text"), ln)) for ln in lines]}]}


def pages(*a, **k):
    return {p["key"]: p for g in science_list(*a, **k) for p in g["pages"]}


NO_REG = {"available": False}


def test_a_client_that_is_not_installed_has_no_page():
    got = pages(summary(row("wspr-recorder"), row("hf-tec", installed=False)), check(), NO_REG)
    assert set(got) == {"wspr"}


def test_the_line_is_what_the_check_found():
    got = pages(summary(row("wspr-recorder")),
                check(("wspr-recorder", "ok", "decode.wspr", "155 spots in the last 10 min")), NO_REG)
    assert got["wspr"]["say"] == {"state": "ok", "text": "155 spots in the last 10 min."}


def test_the_worst_mark_wins():
    got = pages(summary(row("psk-recorder"), row("meteor-scatter")),
                check(("psk-recorder", "ok", "decode.psk", "many"),
                      ("meteor-scatter", "FAIL", "decode.meteor", "no decodes.  Fix: smd restart")), NO_REG)
    assert got["ft8"]["say"] == {"state": "attention", "text": "Many.  No decodes."}


def test_silence_never_reads_as_a_pass():
    got = pages(summary(row("hf-tec"), row("chirp-recorder", active=1)), check(), NO_REG)
    assert got["hf-tec"]["say"] == {"state": "idle", "text": "Installed, with nothing to show yet."}
    assert got["chirps"]["say"]["state"] == "none"


def test_grapes_check_speaks_for_grape_alone():
    got = pages(summary(row("hamsci-physics", active=1)),
                check(("hamsci-physics", "ok", "sink.grape", "all 6 channels wrote")), NO_REG)
    assert got["grape"]["say"]["state"] == "ok"
    assert got["vtec"]["say"]["state"] == "none"


def test_a_stopped_magnetometer_page_is_left_out():
    s = summary(row("mag-recorder"))
    assert "magnetometer" in pages(s, check(), NO_REG, True)
    assert "magnetometer" in pages(s, check(), NO_REG, None)      # no viewer list: don't guess
    assert "magnetometer" not in pages(s, check(), NO_REG, False)


def test_every_page_has_a_group_and_an_address(client):
    assert {p["group"] for p in PAGES} == set(GROUPS)
    for p in PAGES:
        assert client.get(f"/science/{p['key']}").status_code == 200
        for _, href in p["links"]:
            if href.startswith("/static/"):
                assert client.get(href).status_code == 200, href
    assert client.get("/science/nothing").status_code == 404


def test_the_front_pages_answer(client):
    for path in ("/", "/science", "/contesting", "/check", "/static/home.html"):
        assert client.get(path).status_code == 200, path
    assert client.get("/api/pages/science").json()["groups"] == []
    assert client.get("/api/pages/frames").json() == {"contesting": "/frc/"}


def test_pages_js_never_writes_markup():
    from pathlib import Path
    js = (Path(__file__).parents[1] / "src/station_web/static/js/pages.js").read_text()
    assert "innerHTML" not in js and "insertAdjacentHTML" not in js and "toLocale" not in js
