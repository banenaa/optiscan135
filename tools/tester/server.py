"""The scanner tester's page and its requests, on this computer only.

    python -m tools.tester.server --pretend 1b00      a made-up 120 Pro, nothing is recorded from a real one
    python -m tools.tester.server                     the real thing, in a browser

The application (tools/tester/entry.py) shows the same page in a window of its own. What it does: tools/tester/README.md."""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from socketserver import TCPServer
from pathlib import Path

from .mac import Mac, Pretend, Problem
from .run import Run

HERE = Path(__file__).resolve().parent
STATIC = HERE / "static"
FILES = {"/": ("index.html", "text/html"), "/tester.js": ("tester.js", "text/javascript"), "/tester.css": ("tester.css", "text/css")}
RECORDER = HERE.parents[1] / "local/build/libusbtrace-universal.dylib"


class Handler(BaseHTTPRequestHandler):
    run: Run
    static = STATIC

    def log_message(self, *args):
        pass

    def _send(self, code: int, body: bytes, kind: str) -> None:
        self.send_response(code)
        self.send_header("Content-Type", f"{kind}; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, value, code: int = 200) -> None:
        self._send(code, json.dumps(value).encode(), "application/json")

    def _ours(self) -> bool:
        """Other sites open in a browser must not reach this server, by a name of their own or by a form."""
        host = self.headers.get("Host", "")
        origin = self.headers.get("Origin")
        port = self.server.server_address[1]
        return host in (f"127.0.0.1:{port}", f"localhost:{port}") and origin in (None, f"http://{host}")

    def do_GET(self):
        if not self._ours():
            return self._json({"error": "not allowed"}, 403)
        try:
            if self.path == "/api/state":
                return self._json(self.run.snapshot())
            if self.path == "/api/look":
                return self._json(self.run.look())
        except Exception as e:   # an answer in any case: a dropped connection looks like a tester that has stopped
            return self._json({"error": f"The tester could not look ({type(e).__name__}: {e}). Try again."}, 500)
        if self.path not in FILES:
            return self._json({"error": "not found"}, 404)
        name, kind = FILES[self.path]
        self._send(200, (self.static / name).read_bytes(), kind)

    def do_POST(self):
        if not self._ours() or self.headers.get("Content-Type") != "application/json":
            return self._json({"error": "not allowed"}, 403)
        run = self.run
        try:
            size = int(self.headers.get("Content-Length") or 0)
            if size > 100_000:
                raise ValueError("too long")
            body = json.loads(self.rfile.read(size) or b"{}")
            actions = {
                "/api/scanner": lambda: run.choose_scanner(int(body["product"])),
                "/api/program": lambda: run.choose_program(str(body["path"])),
                "/api/checks": lambda: run.choose_checks(list(body["checks"]), str(body.get("label", ""))),
                "/api/recorder": run.recorder, "/api/cycle": run.cycle, "/api/stop": run.stop,
                "/api/skip": lambda: run.skip(body["step"]),
                "/api/record": lambda: run.record(body["step"]),
                "/api/answer": lambda: run.answer(body["step"], bool(body["odd"]), str(body.get("note", ""))),
                "/api/pictures": run.look_for_pictures,
                "/api/pack": lambda: run.pack(list(body.get("pictures", [])), bool(body.get("every"))),
                "/api/reread": lambda: run.reread(body["step"]),
                "/api/leftovers": run.remove_leftovers,
                "/api/reveal": run.reveal, "/api/tell": run.tell,
                "/api/drive": lambda: run.drive(str(body["step"]), str(body["command"])),
            }
            if self.path not in actions:
                return self._json({"error": "not found"}, 404)
            actions[self.path]()
        except Problem as e:
            return self._json({"error": str(e)}, 409)
        except (KeyError, TypeError, ValueError, AttributeError) as e:
            return self._json({"error": f"bad request: {e}"}, 400)
        self._json(run.snapshot())


class Server(ThreadingHTTPServer):
    def server_bind(self):
        """Without the standard one's lookup of the computer's name, which can hold the start for half a minute."""
        TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address[:2]


def make(run: Run, port: int = 0, static: Path = STATIC) -> ThreadingHTTPServer:
    handler = type("TesterHandler", (Handler,), {"run": run, "static": static})
    return Server(("127.0.0.1", port), handler)


def here(recorder: Path) -> Run:
    """A test on this computer."""
    home = Path.home() / "OptiScan Scanner Tester"
    home.mkdir(exist_ok=True)
    if sys.platform == "win32":
        from . import windows
        run = Run(windows.Windows(), home, windows.desktop())
    else:
        run = Run(Mac(recorder), home, Path.home() / "Desktop")
    run.start()
    return run


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--port", type=int, default=8150)
    ap.add_argument("--pretend", metavar="ID", type=lambda s: int(s, 16), help="a made-up scanner with this USB product id")
    ap.add_argument("--windows", action="store_true", help="with --pretend: the pages as they are on Windows")
    args = ap.parse_args(argv)
    if args.pretend is not None:
        home = Path(tempfile.mkdtemp(prefix="scanner-tester-"))
        run = Run(Pretend(args.pretend, windows=args.windows), home, home, off_seconds=5)
    else:
        run = here(RECORDER)
        home = run.home
    httpd = make(run, args.port)
    print(f"http://127.0.0.1:{httpd.server_address[1]}/  files in {home}", flush=True)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        run.stop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
