"""The Magnetometer entry in the top bar: shown where gmag-webui runs."""
import json
import subprocess

import pytest
from fastapi.testclient import TestClient

from station_web.app import create_app
from test_s2d_pages import COMMON, _run, needs_node

ROW = {"name": "gmag-webui", "label": "Magnetometer", "port": 8082}


@pytest.mark.parametrize("rows,shown", [
    ([ROW | {"active": "active"}], True),
    # installed on a station with no magnetometer: sigmond keeps it stopped
    ([ROW | {"active": "inactive"}], False),
    ([{"name": "ka9q-web", "port": 8081, "active": "active"}], False),
    ([], False),
    (["not a row", None], False),
])
def test_features_reports_a_running_magnetometer_page(tmp_settings, write_viewers, rows, shown):
    write_viewers(rows)
    with TestClient(create_app(tmp_settings)) as c:
        assert c.get("/api/features").json()["magnetometer"] is shown


def test_features_answers_without_a_viewer_list(tmp_settings):
    with TestClient(create_app(tmp_settings)) as c:
        assert c.get("/api/features").json()["magnetometer"] is False


@needs_node
def test_the_entry_uses_the_front_door_and_sits_before_documentation():
    without, core, full = _run(
        "[siteNavHTML('/'), siteNavHTML('/', false, true), siteNavHTML('/', true, true)]")
    assert "Magnetometer" not in without
    for nav in (core, full):
        assert 'href="/viewer/gmag-webui/"' in nav and ">Magnetometer<" in nav
        assert nav.index(">Magnetometer<") < nav.index(">Contesting<") < nav.index(">Documentation<")


@needs_node
@pytest.mark.parametrize("answer,mag,science", [
    ({"science": False, "magnetometer": True}, True, False),
    ({"science": True, "magnetometer": False}, False, True),
    ({"science": True, "magnetometer": True}, True, True),
    ({"science": False}, False, False),
])
def test_the_bar_follows_the_features_answer(answer, mag, science):
    script = """
const nav = { id: '', innerHTML: '', closest: () => null, parentElement: null };
const window = globalThis;
globalThis.location = { origin: 'http://x', pathname: '/', search: '' };
globalThis.document = { readyState: 'loading', title: 't', addEventListener() {},
  querySelectorAll() { return []; }, querySelector: s => (s === 'nav[data-site-nav]' ? nav : null) };
globalThis.fetch = async () => ({ ok: true, json: async () => (%s) });
""" % json.dumps(answer) + COMMON.read_text() + """
renderSiteNav();
setTimeout(() => { console.log(JSON.stringify(nav.innerHTML)); process.exit(0); }, 20);
"""
    r = subprocess.run(["node", "-e", script], capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stderr
    html = json.loads(r.stdout.strip().splitlines()[-1])
    assert (">Magnetometer<" in html) is mag
    assert (">Timing<" in html) is science
