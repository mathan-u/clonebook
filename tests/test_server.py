from __future__ import annotations

import http.client
import json
import threading

import pytest

from clonebook.server import make_server, render
from clonebook.store import Store

KNOWN = "github.com/o/known"
GONE = "github.com/o/gone"


def _row(rid, **kw):
    base = {"id": rid, "name": rid.rsplit("/", 1)[-1], "path": f"/tmp/{rid}", "why": "",
            "source_url": "", "source_label": "", "tags": [], "dismissed": False,
            "gone": False, "run": "", "remote": "https://" + rid, "size": 10,
            "safe_to_delete": False, "unsafe_reason": "", "status": "active"}
    base.update(kw)
    return base


@pytest.fixture
def store(tmp_path):
    s = Store(tmp_path / "s.json")
    s.load()
    s.upsert(KNOWN, path="/tmp/known", why="")
    s.upsert(GONE, path="/tmp/gone")
    return s


@pytest.fixture
def srv(store):
    rows = [_row(KNOWN, run="npm run dev"), _row(GONE, gone=True)]
    server = make_server(store, lambda: [dict(r) for r in rows], "tok", 0)
    t = threading.Thread(target=server.serve_forever, daemon=True)
    t.start()
    yield server
    server.shutdown()
    server.server_close()


def _req(srv, method, path, body=None, token="tok", host=None, raw=None, headers=None):
    port = srv.server_address[1]
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    h = {"Host": host or f"127.0.0.1:{port}"}
    if token is not None:
        h["X-Token"] = token
    h.update(headers or {})
    data = raw if raw is not None else (json.dumps(body) if body is not None else None)
    if data is not None:
        h["Content-Type"] = "application/json"
    c.request(method, path, body=data, headers=h)
    r = c.getresponse()
    r.body = r.read()
    return r


def get(srv, path, **kw):
    return _req(srv, "GET", path, **kw)


def post(srv, path, body=None, **kw):
    return _req(srv, "POST", path, body, **kw)


def test_post_requires_token(srv):
    assert post(srv, "/api/note", {"id": KNOWN, "why": "x"}, token=None).status == 403
    assert post(srv, "/api/note", {"id": KNOWN, "why": "x"}, token="nope").status == 403


def test_bad_host_rejected(srv):
    assert get(srv, "/", host="evil.example").status == 403
    assert get(srv, "/api/repos", host="localhost.evil.com").status == 403
    assert get(srv, "/", host="localhost").status == 200


def test_unknown_id(srv):
    assert post(srv, "/api/launch", {"id": "nope", "action": "folder"}).status == 404


def test_run_uses_scanned_command(srv, monkeypatch):
    calls = []
    monkeypatch.setattr("clonebook.server.launch",
                        lambda a, p, run_cmd="", **k: calls.append(run_cmd) or "ok")
    post(srv, "/api/launch", {"id": KNOWN, "action": "run", "run_cmd": "rm -rf /"})
    assert calls == ["npm run dev"]


def test_folder_passes_no_run_cmd(srv, monkeypatch):
    calls = []
    monkeypatch.setattr("clonebook.server.launch",
                        lambda a, p, run_cmd="", **k: calls.append((a, run_cmd)) or "ok")
    assert post(srv, "/api/launch", {"id": KNOWN, "action": "folder"}).status == 200
    assert calls == [("folder", "")]


def test_launch_error_is_400(srv, monkeypatch):
    from clonebook.launch import LaunchError

    def boom(*a, **k):
        raise LaunchError("no editor")
    monkeypatch.setattr("clonebook.server.launch", boom)
    r = post(srv, "/api/launch", {"id": KNOWN, "action": "editor"})
    assert r.status == 400 and "no editor" in r.body.decode()


def test_unknown_action_400(srv):
    assert post(srv, "/api/launch", {"id": KNOWN, "action": "rm"}).status == 400


def test_gone_409(srv, monkeypatch):
    monkeypatch.setattr("clonebook.server.launch", lambda *a, **k: "ok")
    assert post(srv, "/api/launch", {"id": GONE, "action": "folder"}).status == 409


def test_github_action(srv, monkeypatch):
    opened = []
    monkeypatch.setattr("clonebook.server.webbrowser.open", lambda u: opened.append(u) or True)
    assert post(srv, "/api/launch", {"id": KNOWN, "action": "github"}).status == 200
    assert opened == ["https://github.com/o/known"]


def test_note_persists_and_cache_patched(srv, store):
    assert post(srv, "/api/note", {"id": KNOWN, "why": "demo", "tags": ["a"]}).status == 200
    store.load()
    assert store.repos[KNOWN]["why"] == "demo"
    rows = json.loads(get(srv, "/api/repos").body)
    assert [r for r in rows if r["id"] == KNOWN][0]["why"] == "demo"


def test_cleared_why_persists(srv, store):
    post(srv, "/api/note", {"id": KNOWN, "why": "demo"})
    post(srv, "/api/note", {"id": KNOWN, "why": ""})
    store.load()
    assert store.repos[KNOWN]["why"] == ""
    rows = json.loads(get(srv, "/api/repos").body)
    assert [r for r in rows if r["id"] == KNOWN][0]["why"] == ""


def test_note_validation(srv):
    for bad in ({"source_url": "javascript:alert(1)"}, {"why": "x" * 2001}, {"why": 5},
                {"tags": "a"}, {"tags": ["x"] * 21}, {"tags": ["y" * 51]}, {"source_label": "z" * 2001}):
        assert post(srv, "/api/note", {"id": KNOWN, **bad}).status == 400, bad
    assert post(srv, "/api/note", {"id": KNOWN, "source_url": "https://ok.example/x"}).status == 200
    assert post(srv, "/api/note", {"id": KNOWN, "source_url": ""}).status == 200


def test_body_limit_413(srv):
    r = post(srv, "/api/note", raw=json.dumps({"id": KNOWN, "why": "x" * 70000}))
    assert r.status == 413


def test_bad_json_400(srv):
    assert post(srv, "/api/note", raw="[1,2]").status == 400
    assert post(srv, "/api/note", raw="{nope").status == 400


def test_dismiss(srv, store):
    assert post(srv, "/api/dismiss", {"id": KNOWN, "dismissed": True}).status == 200
    store.load()
    assert store.repos[KNOWN]["dismissed"] is True
    assert post(srv, "/api/dismiss", {"id": KNOWN, "dismissed": "yes"}).status == 400


def test_rescan_refreshes_cache(store):
    state = {"n": 0}

    def provider():
        state["n"] += 1
        return [_row(KNOWN, name=f"v{state['n']}")]
    server = make_server(store, provider, "tok", 0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        assert json.loads(get(server, "/api/repos").body)[0]["name"] == "v1"
        assert post(server, "/api/rescan").status == 200
        assert json.loads(get(server, "/api/repos").body)[0]["name"] == "v2"
    finally:
        server.shutdown()
        server.server_close()


def test_security_headers(srv):
    r = get(srv, "/")
    assert r.status == 200
    csp = r.getheader("Content-Security-Policy")
    assert "default-src 'none'" in csp and "frame-ancestors 'none'" in csp
    assert r.getheader("X-Content-Type-Options") == "nosniff"
    assert r.getheader("Referrer-Policy") == "no-referrer"
    assert b"tok" in r.body  # page carries the token


def test_render_escapes_script_close():
    assert "</script><script>" not in render([{"name": "</script><script>"}], "t")


def test_render_static_has_null_token():
    html = render([], None)
    assert "/*__DATA__*/" not in html and "/*__TOKEN__*/" not in html


def test_render_markers_in_data_do_not_break_page():
    import re
    m = "/*__TOKEN__*/null /*__DATA__*/null"
    rows = [{"name": m, "summary": m, "why": m}]
    html = render(rows, "tok123")
    assert html.count('const TOKEN = "tok123"') == 1
    assert "/*__TOKEN__*/" not in html.replace(m, "")
    data = re.search(r"const D = (.*);\nconst TOKEN", html).group(1)
    got = json.loads(data.replace("<\\/", "</"))[0]
    assert (got["name"], got["summary"], got["why"]) == (m, m, m)


def test_origin_mismatch_403(srv):
    r = post(srv, "/api/note", {"id": KNOWN, "why": "x"}, headers={"Origin": "http://evil.example"})
    assert r.status == 403


def test_wrong_port_host_403(srv):
    port = srv.server_address[1]
    assert get(srv, "/", host=f"127.0.0.1:{port + 1}").status == 403


def test_github_action_on_gitlab_400(store):
    rows = [_row("gitlab.com/o/r", remote="https://gitlab.com/o/r")]
    store.upsert("gitlab.com/o/r", path="/tmp/r")
    server = make_server(store, lambda: rows, "tok", 0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        assert post(server, "/api/launch", {"id": "gitlab.com/o/r", "action": "github"}).status == 400
    finally:
        server.shutdown(); server.server_close()


def test_concurrent_rescan_409(store):
    started, release = threading.Event(), threading.Event()
    first = [True]

    def provider():
        if first[0]:
            first[0] = False
            return [_row(KNOWN)]
        started.set(); release.wait(5)
        return [_row(KNOWN)]
    server = make_server(store, provider, "tok", 0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        t = threading.Thread(target=lambda: post(server, "/api/rescan")); t.start()
        assert started.wait(5)
        assert post(server, "/api/rescan").status == 409
        release.set(); t.join()
    finally:
        release.set(); server.shutdown(); server.server_close()


def test_note_on_vanished_row_is_200(store):
    state = {"n": 0}

    def provider():
        state["n"] += 1
        return [_row(KNOWN)] if state["n"] == 1 else []
    server = make_server(store, provider, "tok", 0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        # row vanishes from the cache between lookup and patch
        server.rows = [_row(KNOWN)]
        orig = server._row
        calls = {"n": 0}

        def flaky(rid):
            calls["n"] += 1
            return orig(rid) if calls["n"] == 1 else None
        server._row = flaky
        assert post(server, "/api/note", {"id": KNOWN, "why": "w"}).status == 200
    finally:
        server.shutdown(); server.server_close()


def test_github_url_in_payload(srv):
    rows = json.loads(get(srv, "/api/repos").body)
    assert rows[0]["github_url"] == "https://github.com/o/known"


def test_forget_gone_row(srv, store):
    r = post(srv, "/api/forget", {"id": GONE})
    assert r.status == 200
    store.load()
    assert GONE not in store.repos and KNOWN in store.repos
    ids = {x["id"] for x in json.loads(get(srv, "/api/repos").body)}
    assert GONE not in ids
    assert post(srv, "/api/forget", {"id": GONE}).status == 404


def test_forget_needs_token_and_host(srv):
    assert post(srv, "/api/forget", {"id": GONE}, token=None).status == 403
    assert post(srv, "/api/forget", {"id": GONE}, host="evil.com").status == 403
    assert post(srv, "/api/forget", {"id": GONE},
                headers={"Origin": "http://evil.com"}).status == 403


def test_forget_existing_folder_409(store, tmp_path):
    rows = [_row(KNOWN, path=str(tmp_path))]
    server = make_server(store, lambda: [dict(r) for r in rows], "tok", 0)
    t = threading.Thread(target=server.serve_forever, daemon=True)
    t.start()
    try:
        assert post(server, "/api/forget", {"id": KNOWN}).status == 409
        store.load()
        assert KNOWN in store.repos
    finally:
        server.shutdown()
        server.server_close()


def test_undismiss(srv, store):
    post(srv, "/api/dismiss", {"id": KNOWN, "dismissed": True})
    assert post(srv, "/api/dismiss", {"id": KNOWN, "dismissed": False}).status == 200
    store.load()
    assert store.repos[KNOWN]["dismissed"] is False


def test_ui_has_forget_and_unskip_controls():
    page = render([], "tok")
    assert '"forget"' in page and '"undismiss"' in page and "/api/forget" in page
