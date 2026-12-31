"""A viewer's live data keeps the /viewer/<name>/ prefix, however the viewer
writes its WebSocket address.

The proxy used to swap one exact line of each viewer's code, checked against
copies of that code kept here.  ka9q-web reworded its line; the copy here did
not, so the tests passed while every station's spectrum stood blank.  Now the
proxy adds a script of its own to the page, and these tests run that script.
"""
from __future__ import annotations

import gzip
import json
import shutil
import subprocess
import threading
import time

import pytest
import uvicorn
from fastapi.testclient import TestClient
from starlette.applications import Starlette
from starlette.responses import Response
from starlette.routing import Route

from station_web import app as appmod
from station_web.services.viewer_proxy import LIVE_FEED_SCRIPT, with_live_feed

SCRIPT = LIVE_FEED_SCRIPT.encode()
JS = LIVE_FEED_SCRIPT[len("<script>"):-len("</script>")]


# ------------------------------------------------- the script, run in node

def _opened(page: str, wrote: list[str]) -> list[str]:
    """The addresses a page at ``page`` really opens for what it wrote."""
    code = f"""
      const location = new URL({json.dumps(page)});
      class Real {{ constructor(u, p) {{ this.url = u; this.sub = p; }} static OPEN = 1; }}
      const window = {{ WebSocket: Real }};
      {JS}
      const W = window.WebSocket;
      if (W.OPEN !== 1 || !(new W('ws://x/') instanceof W)) throw new Error('constants or instanceof lost');
      if (new W('ws://x/', 'mqtt').sub !== 'mqtt') throw new Error('subprotocol lost');
      console.log(JSON.stringify({json.dumps(wrote)}.map(u => new W(u).url)));"""
    r = subprocess.run(["node", "-e", code], capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")


@needs_node
def test_every_way_of_writing_the_address_lands_under_the_prefix():
    page = "http://h:8000/viewer/ka9q-web/index.html"
    want = "ws://h:8000/viewer/ka9q-web"
    assert _opened(page, ["ws://h:8000", "ws://h:8000/", "ws://h:8000/ws", "ws://h:8000/ws?a=1", "/ws"]) == [
        want + "/", want + "/", want + "/ws", want + "/ws?a=1", want + "/ws"]


@needs_node
def test_an_address_already_right_or_on_another_host_stays():
    page = "https://h/viewer/gmag-webui/"
    keep = ["wss://h/viewer/gmag-webui/ws", "wss://elsewhere/ws", "wss://h:9001/ws"]
    assert _opened(page, keep) == keep
    assert _opened(page, ["ws"]) == ["wss://h/viewer/gmag-webui/ws"]


@needs_node
def test_a_name_that_begins_like_another_is_not_taken_for_it():
    assert _opened("http://h/viewer/ka9q/", ["ws://h/viewer/ka9q-web/ws"]) == [
        "ws://h/viewer/ka9q/viewer/ka9q-web/ws"]


@needs_node
def test_on_the_viewers_own_port_nothing_changes():
    assert _opened("http://h:8081/", ["ws://h:8081/ws"]) == ["ws://h:8081/ws"]


# ------------------------------------------------------ where the script goes

@pytest.mark.parametrize("page, want", [
    (b"<!doctype html><html><head><script>a</script></head>",
     b"<!doctype html><html><head>" + SCRIPT + b"<script>a</script></head>"),
    (b'<HEAD lang="en"><title>', b'<HEAD lang="en">' + SCRIPT + b"<title>"),
    (b"<!DOCTYPE html>\n<header>x</header>", b"<!DOCTYPE html>" + SCRIPT + b"\n<header>x</header>"),
    (b"<p>x", SCRIPT + b"<p>x"),
])
def test_the_script_comes_before_the_viewers_own(page, want):
    assert with_live_feed(page) == want


# ---------------------------------------------------------- through the route

PAGE = b"<!doctype html><html><head><meta charset=utf-8></head><body>hi</body></html>"
HTML = {"Accept": "text/html,application/xhtml+xml"}
CODE_GZ = gzip.compress(b"ws = new WebSocket('ws://' + location.host + '/ws');")


def _upstream_app(seen: list):
    async def any_path(request):
        seen.append({"path": request.url.path, "headers": dict(request.headers)})
        p = request.url.path
        if p == "/radio.js":
            return Response(CODE_GZ, media_type="application/javascript",
                            headers={"content-encoding": "gzip"})
        if p == "/gone":
            return Response(PAGE, status_code=404, media_type="text/html")
        if p == "/data":
            return Response(b"{}", media_type="application/json")
        if "if-none-match" in request.headers:
            return Response(status_code=304)
        # gzip whatever was asked: the proxy must still decode.
        return Response(gzip.compress(PAGE), media_type="text/html",
                        headers={"content-encoding": "gzip", "etag": '"v1"',
                                 "last-modified": "Wed, 30 Dec 2026 00:00:00 GMT"})

    return Starlette(routes=[Route("/{p:path}", any_path, methods=["GET", "HEAD"])])


@pytest.fixture(scope="module")
def upstream():
    seen: list = []
    server = uvicorn.Server(uvicorn.Config(_upstream_app(seen), host="127.0.0.1", port=0,
                                           log_level="warning", lifespan="off"))
    t = threading.Thread(target=server.run, daemon=True)
    t.start()
    deadline = time.monotonic() + 10
    while not server.started and time.monotonic() < deadline:
        time.sleep(0.02)
    assert server.started, "upstream did not start"
    yield server.servers[0].sockets[0].getsockname()[1], seen
    server.should_exit = True
    t.join(timeout=5)


@pytest.fixture
def proxy(tmp_settings, write_viewers, upstream):
    port, seen = upstream
    seen.clear()
    write_viewers([{"name": "ka9q-web", "port": port, "active": "active"},
                   {"name": "gmag-webui", "port": port, "active": "active"},
                   {"name": "up", "port": port, "active": "active"}])
    with TestClient(appmod.create_app(tmp_settings, control_socket=None)) as c:
        yield c, seen


def _raw(c, url, **kw):
    with c.stream("GET", url, **kw) as r:
        return r.status_code, r.headers, b"".join(r.iter_raw())


def test_the_page_carries_the_script(proxy):
    c, seen = proxy
    for name in ("ka9q-web", "gmag-webui", "up"):
        status, headers, body = _raw(c, f"/viewer/{name}/", headers={**HTML, "Accept-Encoding": "gzip"})
        assert status == 200 and body == with_live_feed(PAGE)
        assert headers["content-length"] == str(len(body))
        assert not {"content-encoding", "etag", "last-modified"} & set(headers)
        assert seen[-1]["headers"]["accept-encoding"] == "identity"


def test_a_browsers_saved_copy_never_stands_in_for_the_page(proxy):
    c, seen = proxy
    r = c.get("/viewer/ka9q-web/", headers={**HTML, "If-None-Match": '"v1"', "Range": "bytes=0-9"})
    assert r.status_code == 200 and SCRIPT in r.content
    assert not {"if-none-match", "range"} & set(seen[-1]["headers"])


def test_everything_else_streams_untouched(proxy):
    c, seen = proxy
    status, headers, body = _raw(c, "/viewer/ka9q-web/radio.js", headers={"Accept": "*/*", "Accept-Encoding": "gzip"})
    assert status == 200 and headers["content-encoding"] == "gzip" and body == CODE_GZ
    assert seen[-1]["headers"]["accept-encoding"] == "gzip"
    assert c.get("/viewer/ka9q-web/data", headers=HTML).content == b"{}"
    r = c.get("/viewer/ka9q-web/gone", headers=HTML)
    assert r.status_code == 404 and r.content == PAGE


def test_head_streams_untouched(proxy):
    c, _ = proxy
    r = c.head("/viewer/ka9q-web/", headers=HTML)
    assert r.status_code == 200 and r.headers["etag"] == '"v1"'
