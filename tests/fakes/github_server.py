"""A fake GitHub REST API for the controller's client tests (standard library only).

Routes are ``(METHOD, path)`` keys, the path without its query string. Each
route holds a list of responses served in order; the last one repeats. A
response is ``(status, body, headers)``; a callable body is called with the
recorded request and returns the body. Every request is recorded with its
method, path, query, headers and JSON body, so tests can assert what the
client sent.
"""

from __future__ import annotations

import json
import threading
import urllib.parse
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


@dataclass
class Recorded:
    method: str
    path: str
    query: dict[str, str]
    headers: dict[str, str]
    body: object = None


@dataclass
class FakeGitHub:
    routes: dict[tuple[str, str], list] = field(default_factory=dict)
    requests: list[Recorded] = field(default_factory=list)

    def route(self, method: str, path: str, *responses) -> None:
        """Serve ``responses`` (each ``(status, body[, headers])``) in order."""
        self.routes[(method, path)] = [r if len(r) == 3 else (*r, {}) for r in responses]

    def calls(self, method: str, path: str) -> list[Recorded]:
        return [r for r in self.requests if r.method == method and r.path == path]

    def start(self) -> str:
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):  # keep test output quiet
                pass

            def _handle(self):
                parsed = urllib.parse.urlsplit(self.path)
                length = int(self.headers.get("Content-Length") or 0)
                raw = self.rfile.read(length) if length else b""
                rec = Recorded(
                    self.command,
                    parsed.path,
                    dict(urllib.parse.parse_qsl(parsed.query)),
                    {k.lower(): v for k, v in self.headers.items()},
                    json.loads(raw) if raw else None,
                )
                fake.requests.append(rec)
                queue = fake.routes.get((self.command, parsed.path))
                if not queue:
                    status, body, headers = 404, {"message": "Not Found"}, {}
                else:
                    status, body, headers = queue.pop(0) if len(queue) > 1 else queue[0]
                if callable(body):
                    body = body(rec)
                if status == "drop":  # close the connection without an answer
                    self.close_connection = True
                    return
                payload = b"" if body is None or status == 304 else json.dumps(body).encode()
                self.send_response(status)
                for key, value in headers.items():
                    self.send_header(key, value)
                if payload:
                    self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                if payload:
                    self.wfile.write(payload)

            do_GET = do_POST = do_DELETE = _handle

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, args=(0.02,), daemon=True)
        self.thread.start()
        host, port = self.server.server_address[:2]
        return f"http://{host}:{port}"

    def stop(self) -> None:
        self.server.shutdown()
        self.server.server_close()
