"""Live rows: a reader's page asks, sigmond's feed answers, station-web runs nothing."""
import json
import os
import re
import time
from pathlib import Path

import pytest

from station_web.services.science_list import PAGES
from station_web.services.watch_rows import WATCHES

JS = (Path(__file__).parents[1] / "src/station_web/static/js/pages.js").read_text()


@pytest.fixture
def feed(settings, tmp_path):
    out, req = tmp_path / "watch", tmp_path / "ask"
    out.mkdir(), req.mkdir()
    settings.raw["watch"] = {"dir": str(out), "request_dir": str(req)}

    def write(name="psk", blocks=(), error=None, age=0):
        f = out / f"{name}.json"
        f.write_text(json.dumps({"v": 1, "watch": name, "started_at": 1.0, "error": error,
                                 "blocks": list(blocks)}))
        os.utime(f, (time.time() - age,) * 2)
    write.req, write.out = req, out
    return write


B = [{"at": 30.5, "time": "00:00:30", "rows": [{"mode": "FT8"}]}, {"at": 15.0, "time": "00:00:15", "rows": []}]


def ask(client, name="psk", **k):
    return client.post(f"/api/pages/watch/{name}", **k)


def test_asking_leaves_a_fresh_request_and_reads_the_rows(client, feed):
    old = feed.req / "psk"
    old.touch()
    os.utime(old, (1, 1))
    feed(blocks=B)
    d = ask(client).json()
    assert d["state"] == "on" and d["blocks"] == B and d["command"] == "smd watch psk"
    assert time.time() - old.stat().st_mtime < 5


def test_only_newer_blocks_travel(client, feed):
    feed(blocks=B)
    assert [b["at"] for b in ask(client, params={"since": 15.0}).json()["blocks"]] == [30.5]
    assert ask(client, params={"since": 30.5}).json()["blocks"] == []


def test_waiting_until_the_feed_writes_and_when_it_died(client, feed):
    assert ask(client).json()["state"] == "waiting"
    feed(blocks=B, age=60)                          # a dead feed's rows are not "now"
    d = ask(client).json()
    assert d["state"] == "waiting" and d["blocks"] == []


@pytest.mark.parametrize("text", ["", "{", "[]", '{"blocks": 3}', '{"blocks": [{"at": "x"}]}'])
def test_a_broken_file_reads_as_waiting(client, feed, text):
    (feed.out / "psk.json").write_text(text)
    assert ask(client).json()["state"] == "waiting"


def test_an_error_reaches_the_page(client, feed):
    feed(error="no active psk-recorder")
    assert ask(client).json()["error"] == "no active psk-recorder"


def test_no_feed_on_this_station(client, settings, tmp_path):
    settings.raw["watch"] = {"dir": str(tmp_path / "no"), "request_dir": str(tmp_path / "no")}
    assert ask(client).json()["state"] == "off"


def test_a_name_picks_from_the_list_and_nothing_else(client, feed):
    for name in ("nothing", "..%2f..%2fetc", "psk.json"):
        assert ask(client, name).status_code == 404
    assert list(feed.req.iterdir()) == []


def test_a_link_in_the_request_directory_is_not_followed(client, feed, tmp_path):
    target = tmp_path / "other"
    (feed.req / "psk").symlink_to(target)
    assert ask(client).json()["state"] == "off" and not target.exists()


def test_another_site_cannot_start_a_watch(client, feed):
    r = ask(client, headers={"Origin": "http://elsewhere.example"})
    assert r.status_code == 403 and list(feed.req.iterdir()) == []


def test_the_page_draws_exactly_the_watches_with_a_feed():
    names = set(re.search(r"\^smd watch \(([a-z|]+)\)\$", JS).group(1).split("|"))
    assert names == set(WATCHES)
    commands = {c for p in PAGES for c in p["watch"]}
    assert {f"smd watch {n}" for n in names} <= commands
