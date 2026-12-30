"""Config resolution: STATION_WEB_CONFIG > /etc/station-web > absent."""
from pathlib import Path

import pytest

from station_web import config as cfgmod


def test_env_override_wins(tmp_path, monkeypatch):
    p = tmp_path / "sw.toml"
    p.write_text('[station]\ncallsign = "AC0G"\n[web]\nport = 8123\n')
    monkeypatch.setenv("STATION_WEB_CONFIG", str(p))
    s = cfgmod.load_settings()
    assert s.loaded is True
    assert s.config_path == p
    assert s.station["callsign"] == "AC0G"
    assert s.web_port == 8123
    assert s.web_bind == "0.0.0.0"          # default survives a partial file


def test_missing_config_is_not_fatal(tmp_path, monkeypatch):
    monkeypatch.setenv("STATION_WEB_CONFIG", str(tmp_path / "absent.toml"))
    s = cfgmod.load_settings()
    assert s.loaded is False
    assert s.data_root == Path("/var/lib/timestd")
    assert s.storage == {}
    assert s.fusion_dir == Path("/var/lib/timestd/phase2/fusion")


def test_storage_and_docs_roots(tmp_path, monkeypatch):
    p = tmp_path / "sw.toml"
    p.write_text(
        '[data]\nroot = "%s"\n[storage]\nsqlite_path = "%s"\n'
        '[docs]\nroots = [{ name = "a", path = "%s" }]\n'
        % (tmp_path, tmp_path / "db.sqlite", tmp_path)
    )
    monkeypatch.setenv("STATION_WEB_CONFIG", str(p))
    s = cfgmod.load_settings()
    assert s.data_root == tmp_path
    assert s.storage == {"sqlite_path": str(tmp_path / "db.sqlite")}
    # The configured root, then the checks root the Check page links into.
    assert s.docs_roots == [{"name": "a", "path": str(tmp_path)},
                            {"name": "checks",
                             "path": "/opt/git/sigmond/sigmond/docs/operator/checks"}]


def test_empty_sqlite_path_yields_empty_storage(tmp_path, monkeypatch):
    p = tmp_path / "sw.toml"
    p.write_text('[storage]\nsqlite_path = ""\n')
    monkeypatch.setenv("STATION_WEB_CONFIG", str(p))
    assert cfgmod.load_settings().storage == {}


def test_station_metadata_keys(tmp_path, monkeypatch):
    p = tmp_path / "sw.toml"
    p.write_text('[station]\ncallsign = "AC0G"\ngrid_square = "EM38ww"\n'
                 'latitude = 38.9\nlongitude = -92.3\n')
    monkeypatch.setenv("STATION_WEB_CONFIG", str(p))
    md = cfgmod.load_settings().station_metadata
    assert md["callsign"] == "AC0G"
    assert md["grid_square"] == "EM38ww"
    assert md["latitude"] == pytest.approx(38.9, abs=1 / 48 + 1e-4)
    assert set(md) >= {"callsign", "grid_square", "latitude", "longitude", "description"}


def test_proxy_swaps(tmp_path, monkeypatch):
    p = tmp_path / "sw.toml"
    p.write_text('[web]\nport = 9999\n')
    s = cfgmod.load_settings(p)
    cfgmod.config.use(s)
    assert cfgmod.config.web_port == 9999
    assert cfgmod.config.config_path == p


# N8UR, 2026-11-14: [station] gave grid_square = "EM79vr" with latitude = longitude = 0.0 (as the
# wizard writes them), and the propagation page drew the station at 0,0.  A grid with no real
# position falls back to that grid square's centre.
@pytest.mark.parametrize("latlon", ["latitude = 0.0\nlongitude = 0.0\n", ""])
def test_grid_without_position_falls_back_to_grid_centre(tmp_path, monkeypatch, latlon):
    p = tmp_path / "sw.toml"
    p.write_text('[station]\ncallsign = "N8UR"\ngrid_square = "EM79vr"\n' + latlon)
    monkeypatch.setenv("STATION_WEB_CONFIG", str(p))
    md = cfgmod.load_settings().station_metadata
    assert md["latitude"] == pytest.approx(39.7292, abs=1e-3)
    assert md["longitude"] == pytest.approx(-84.2083, abs=1e-3)


def test_four_character_grid_falls_back_to_its_centre(tmp_path, monkeypatch):
    p = tmp_path / "sw.toml"
    p.write_text('[station]\ngrid_square = "EM79"\n')
    monkeypatch.setenv("STATION_WEB_CONFIG", str(p))
    md = cfgmod.load_settings().station_metadata
    assert (md["latitude"], md["longitude"]) == pytest.approx((39.5, -85.0))


def test_a_real_position_picks_the_square(tmp_path, monkeypatch):
    p = tmp_path / "sw.toml"
    p.write_text('[station]\ngrid_square = "EM79vr"\nlatitude = 39.7\nlongitude = -84.1\n')
    monkeypatch.setenv("STATION_WEB_CONFIG", str(p))
    md = cfgmod.load_settings().station_metadata
    assert (md["latitude"], md["longitude"]) == pytest.approx((39.7, -84.1), abs=1 / 24 + 1e-4)


def test_no_grid_no_position_stays_zero(tmp_path, monkeypatch):
    p = tmp_path / "sw.toml"
    p.write_text('[station]\ncallsign = "X"\ngrid_square = "bogus!"\n')
    monkeypatch.setenv("STATION_WEB_CONFIG", str(p))
    md = cfgmod.load_settings().station_metadata
    assert (md["latitude"], md["longitude"]) == (0.0, 0.0)


# ── the pages answer anyone, so they never hold the exact position ──
def _meta(**station):
    from station_web.config import Settings
    return Settings(config_path=Path("x"), loaded=True, raw={"station": station}).station_metadata


def test_exact_position_becomes_its_grid_square_centre():
    m = _meta(callsign="W1AW", grid_square="FN31pr", latitude=41.7147753, longitude=-72.7272601)
    assert (m["latitude"], m["longitude"]) == (41.7292, -72.7083)


def test_the_position_picks_the_square_when_the_grid_is_short_or_missing():
    for grid in ("FN31", ""):
        m = _meta(grid_square=grid, latitude=41.7147753, longitude=-72.7272601)
        assert (m["latitude"], m["longitude"]) == (41.7292, -72.7083)


def test_southern_and_western_positions_stay_in_their_square():
    m = _meta(latitude=-41.2923456, longitude=174.7787654)          # RE78jr
    assert abs(m["latitude"] + 41.2923456) <= 1 / 48 + 1e-4
    assert abs(m["longitude"] - 174.7787654) <= 1 / 24 + 1e-4


def test_no_page_answer_carries_the_exact_position(tmp_path, monkeypatch):
    """W3USR-06 gave it to seven places on four addresses (2026-12-30)."""
    from fastapi.testclient import TestClient
    from station_web.app import create_app
    from station_web.routers import dashboard, stations
    for m in (dashboard, stations):          # each keeps the first station it meets
        monkeypatch.setattr(m, "_broadcast_registry", None)
    f = tmp_path / "config.toml"
    f.write_text('[station]\ncallsign = "W1AW"\ngrid_square = "FN31pr"\n'
                 'latitude = 41.7147753\nlongitude = -72.7272601\n'
                 f'[data]\nroot = "{tmp_path}"\n')
    monkeypatch.setenv("STATION_WEB_CONFIG", str(f))
    s = cfgmod.load_settings()
    cfgmod.config.use(s)
    c = TestClient(create_app(s, control_socket=None))
    for p in ("/api/station/metadata", "/api/stations/", "/api/dashboard/broadcasts/24h",
              "/api/dashboard/solar-zenith/24h"):
        t = c.get(p).text
        assert "41.714" not in t and "72.727" not in t, p
