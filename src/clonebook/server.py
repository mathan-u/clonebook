"""Local dashboard server. Binds to 127.0.0.1 only; mutating routes need a token."""
from __future__ import annotations

import hmac
import json
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Callable
from urllib.parse import urlsplit

from .launch import launch, LaunchError
from .store import Store, normalize_remote

MAX_BODY = 64 * 1024
ACTIONS = ("folder", "editor", "terminal", "run", "github")
CSP = ("default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; "
       "connect-src 'self'; img-src 'self' data:; base-uri 'none'; form-action 'none'; "
       "frame-ancestors 'none'")


class _HttpError(Exception):
    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status, self.message = status, message


def render(rows: list, token: str | None) -> str:
    """Fill the page template with rows and token (None = static, read-only export)."""
    html = (Path(__file__).with_name("ui.html")).read_text(encoding="utf-8")
    data = json.dumps(rows).replace("</", "<\\/").replace("<!--", "<\\!--")
    tok = json.dumps(token).replace("</", "<\\/")
    return html.replace("/*__DATA__*/null", data, 1).replace("/*__TOKEN__*/null", tok, 1)


def _check_text(body: dict, key: str, limit: int) -> None:
    v = body[key]
    if not isinstance(v, str) or len(v) > limit:
        raise _HttpError(400, f"{key} must be text up to {limit} characters")


def _validate_note(body: dict) -> dict:
    fields: dict = {}
    for key in ("why", "source_label"):
        if key in body:
            _check_text(body, key, 2000)
            fields[key] = body[key]
    if "source_url" in body:
        _check_text(body, "source_url", 2000)
        url = body["source_url"]
        if url and not url.startswith(("http://", "https://")):
            raise _HttpError(400, "source_url must start with http:// or https://")
        fields["source_url"] = url
    if "tags" in body:
        tags = body["tags"]
        if (not isinstance(tags, list) or len(tags) > 20
                or any(not isinstance(t, str) or len(t) > 50 for t in tags)):
            raise _HttpError(400, "tags must be a list of up to 20 short strings")
        fields["tags"] = tags
    return fields


class _Handler(BaseHTTPRequestHandler):
    server_version = "clonebook"
    protocol_version = "HTTP/1.0"

    def log_message(self, *args) -> None:  # keep the terminal quiet
        pass

    # --- plumbing -----------------------------------------------------------
    def _send(self, status: int, body: bytes, ctype: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Security-Policy", CSP)
        self.end_headers()
        self.wfile.write(body)

    def _json(self, status: int, obj) -> None:
        self._send(status, json.dumps(obj).encode("utf-8"), "application/json; charset=utf-8")

    def _check_host(self) -> None:
        host = (self.headers.get("Host") or "").strip().lower()
        name, _, port = host.partition(":")
        port_ok = port in ("", str(self.server.server_address[1]))
        if name not in ("127.0.0.1", "localhost") or not port_ok:
            raise _HttpError(403, "forbidden host")

    def _check_token(self) -> None:
        sent = self.headers.get("X-Token") or ""
        if not hmac.compare_digest(sent.encode("utf-8"), self.server.token.encode("utf-8")):
            raise _HttpError(403, "bad token")
        origin = self.headers.get("Origin")
        if origin and urlsplit(origin).netloc.lower() != (self.headers.get("Host") or "").lower():
            raise _HttpError(403, "bad origin")

    def _read_body(self) -> dict:
        try:
            length = int(self.headers.get("Content-Length") or "0")
        except ValueError:
            raise _HttpError(400, "bad Content-Length")
        if length == 0:
            return {}
        if length < 0:
            raise _HttpError(400, "bad Content-Length")
        if length > MAX_BODY:
            remaining = min(length, 1024 * 1024)  # drain so the client sees the 413
            while remaining > 0:
                chunk = self.rfile.read(min(65536, remaining))
                if not chunk:
                    break
                remaining -= len(chunk)
            raise _HttpError(413, "request too large")
        try:
            body = json.loads(self.rfile.read(length).decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            raise _HttpError(400, "body must be JSON")
        if not isinstance(body, dict):
            raise _HttpError(400, "body must be a JSON object")
        return body

    # --- routes -------------------------------------------------------------
    def do_GET(self) -> None:
        try:
            self._check_host()
            path = urlsplit(self.path).path
            if path == "/":
                page = render(self.server.snapshot(), self.server.token)
                self._send(200, page.encode("utf-8"), "text/html; charset=utf-8")
            elif path == "/api/repos":
                self._json(200, self.server.snapshot())
            else:
                raise _HttpError(404, "not found")
        except _HttpError as e:
            self._json(e.status, {"error": e.message})

    def do_POST(self) -> None:
        try:
            self._check_host()
            self._check_token()
            body = self._read_body()
            path = urlsplit(self.path).path
            srv = self.server
            if path == "/api/rescan":
                self._json(200, {"ok": True, "rows": srv.rescan()})
                return
            handler = {"/api/note": srv.note, "/api/dismiss": srv.dismiss,
                       "/api/launch": srv.launch}.get(path)
            if handler is None:
                raise _HttpError(404, "not found")
            rid = body.get("id")
            if not isinstance(rid, str) or not srv.has_row(rid):
                raise _HttpError(404, "unknown repo")
            self._json(200, handler(rid, body))
        except _HttpError as e:
            self._json(e.status, {"error": e.message})
        except Exception as e:  # never leak a traceback page
            self._json(500, {"error": f"internal error: {e}"})


class _Server(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, addr, store: Store, provider: Callable[[], list], token: str) -> None:
        super().__init__(addr, _Handler)
        self.store, self.provider, self.token = store, provider, token
        self.lock = threading.RLock()
        self.rows: list[dict] = list(provider())

    def snapshot(self) -> list[dict]:
        with self.lock:
            return [dict(r) for r in self.rows]

    def has_row(self, rid: str) -> bool:
        with self.lock:
            return any(r.get("id") == rid for r in self.rows)

    def _row(self, rid: str) -> dict:
        return next(r for r in self.rows if r.get("id") == rid)

    def rescan(self) -> int:
        rows = list(self.provider())
        with self.lock:
            self.rows = rows
        return len(rows)

    def note(self, rid: str, body: dict) -> dict:
        fields = _validate_note(body)
        with self.lock:
            if fields:
                self.store.set_fields(rid, **fields)
                self._row(rid).update(fields)
        return {"ok": True}

    def dismiss(self, rid: str, body: dict) -> dict:
        value = body.get("dismissed")
        if not isinstance(value, bool):
            raise _HttpError(400, "dismissed must be true or false")
        with self.lock:
            self.store.set_fields(rid, dismissed=value)
            self._row(rid)["dismissed"] = value
        return {"ok": True}

    def launch(self, rid: str, body: dict) -> dict:
        action = body.get("action")
        if action not in ACTIONS:
            raise _HttpError(400, "unknown action")
        with self.lock:
            row = dict(self._row(rid))
        if action == "github":
            norm = normalize_remote(row.get("remote"))
            if not norm or not norm.startswith("github.com/"):
                raise _HttpError(400, "this repo has no GitHub remote")
            webbrowser.open("https://" + norm)
            return {"ok": True, "message": "Opened on GitHub"}
        if row.get("gone"):
            raise _HttpError(409, "folder no longer exists")
        cfg = self._config()
        try:
            msg = launch(action, Path(row["path"]),
                         run_cmd=row.get("run", "") if action == "run" else "",
                         editor=cfg.get("editor"), terminal=cfg.get("terminal"))
        except LaunchError as e:
            raise _HttpError(400, str(e))
        return {"ok": True, "message": msg}

    @staticmethod
    def _config() -> dict:
        from . import core
        return core.load_config()


def make_server(store: Store, rows_provider: Callable[[], list], token: str,
                port: int = 0) -> ThreadingHTTPServer:
    return _Server(("127.0.0.1", port), store, rows_provider, token)
