"""Local JSON service and same-origin task board."""

from __future__ import annotations

import hmac
import json
import re
import secrets
import sqlite3
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .demo import seed
from .store import Store
from .workflow import Problem

PUBLIC_FILES = {
    "/": ("index.html", "text/html"),
    "/static/mark.svg": ("mark.svg", "image/svg+xml"),
    "/static/app.js": ("app.js", "text/javascript"),
    "/static/style.css": ("style.css", "text/css"),
}
MAX_BODY = 65536


def _object(pairs):
    data = dict(pairs)
    if len(data) != len(pairs):
        raise Problem(422, "Duplicate field")
    return data


class LocalServer(ThreadingHTTPServer):
    store: Store
    demo_key: str | None = None
    tokens: dict[str, str]


class Handler(BaseHTTPRequestHandler):
    server: LocalServer
    server_version = "ACP Core"
    sys_version = ""

    def setup(self):
        super().setup()
        self.connection.settimeout(10)

    def log_message(self, *_):
        # Even malformed requests may contain credentials.
        pass

    def respond(self, status, obj, media="application/json"):
        body = obj if isinstance(obj, bytes) else json.dumps(obj).encode()
        self.send_response(status)
        self.send_header("Content-Type", media + "; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; frame-ancestors 'none'; object-src 'none'; "
            "base-uri 'none'; form-action 'none'",
        )
        self.end_headers()
        self.wfile.write(body)

    def payload(self):
        if self.headers.get_content_type() != "application/json":
            raise Problem(415, "Use application/json")
        lengths = self.headers.get_all("Content-Length", [])
        if (
            "Transfer-Encoding" in self.headers
            or len(lengths) != 1
            or not re.fullmatch(r"[0-9]{1,10}", lengths[0])
        ):
            raise Problem(400, "Invalid message length")
        size = int(lengths[0])
        if size > MAX_BODY:
            raise Problem(413, "Request is too large")
        raw = self.rfile.read(size)
        try:
            if len(raw) != size:
                raise ValueError
            data = json.loads(raw.decode("utf-8"), object_pairs_hook=_object)
            json.dumps(data, allow_nan=False, ensure_ascii=False).encode()
        except (ValueError, RecursionError) as err:
            raise Problem(400, "Invalid JSON") from err
        if not isinstance(data, dict):
            raise Problem(422, "Expected a JSON object")
        return data

    def handle_api(self):
        host = f"127.0.0.1:{self.server.server_port}"
        if (
            self.headers.get_all("Host") != [host]
            or self.headers.get("Origin", "http://" + host) != "http://" + host
        ):
            raise Problem(403, "Use the local URL printed at startup")
        if self.command == "GET" and self.path in PUBLIC_FILES:
            filename, media = PUBLIC_FILES[self.path]
            return self.respond(200, (Path(__file__).parent / "static" / filename).read_bytes(), media)

        bearer = re.fullmatch(r"Bearer ([!-~]{1,256})", self.headers.get("Authorization", ""))
        if not bearer or len(self.headers.get_all("Authorization")) != 1:
            raise Problem(401, "Supply a bearer token")
        token = bearer[1]
        if self.command == "GET":
            if self.path == "/api/demo":
                if not self.server.demo_key or not hmac.compare_digest(self.server.demo_key, token):
                    raise Problem(403, "Demo unavailable")
                return self.respond(200, {"tokens": self.server.tokens})
            route = re.fullmatch(r"/api/(me|tasks|tasks/T-[0-9]+)", self.path)
            if route:
                return self.respond(200, self.server.store.read(token, route[1].split("/")[-1]))
        elif self.command == "POST":
            route = re.fullmatch(r"/api/tasks(?:/(T-[0-9]+)/actions)?", self.path)
            if route:
                keys = self.headers.get_all("Idempotency-Key", [])
                if len(keys) != 1:
                    raise Problem(422, "One Idempotency-Key header is required")
                result = self.server.store.write(token, keys[0], route[1], self.payload())
                return self.respond(200 if route[1] else 201, result)
        raise Problem(404, "Unknown route")

    def do_GET(self):
        try:
            self.handle_api()
        except Problem as err:
            self.respond(err.status, {"error": str(err)})
        except sqlite3.Error:
            self.respond(503, {"error": "Storage unavailable. Retry with the original key"})

    do_POST = do_GET


def make_server(db_path: Path, port: int = 8765, *, demo: bool = False) -> LocalServer:
    server = LocalServer(("127.0.0.1", port), Handler)
    try:
        server.store = Store(db_path)
        if demo:
            server.tokens = seed(server.store)
            server.demo_key = secrets.token_urlsafe(32)
        return server
    except BaseException:
        server.server_close()
        raise
