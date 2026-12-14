"""The screen model in a browser: a small HTTP server for one Model.

usage: imported by emulator.py and mirror.py (no command line)

  GET  /            the page (static/index.html, screen.js, screen.css)
  GET  /state?v=N   the model as JSON; with v=N it waits (up to 25 s)
                    until the model is newer than version N
  POST /touch       {"type": "touch", "page_id": P, "comp": C}
                    {"type": "number", "page_id": P, "comp": C, "value": V}
                    {"type": "xy", "x": X, "y": Y}
                    only when the server was given a touch handler (the
                    emulator); the mirror answers 403 (view only)

On the printer nginx serves it as /screen/ (127.0.0.1:8092, the AD5X's
screen stream port: the Neptune has no framebuffer stream there). Links
in the page are relative, so it works under /screen/ and at /.
"""
import http.server
import json
import os
import sys
import threading
import urllib.parse

STATIC = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")
FILES = {"/": ("index.html", "text/html; charset=utf-8"),
         "/index.html": ("index.html", "text/html; charset=utf-8"),
         "/screen.js": ("screen.js", "text/javascript; charset=utf-8"),
         "/screen.css": ("screen.css", "text/css; charset=utf-8")}
WAIT_MAX = 25.0
BODY_MAX = 4096


def _int_in(obj, key, low, high):
    value = obj.get(key)
    if not isinstance(value, int) or isinstance(value, bool) or \
            not low <= value <= high:
        raise ValueError("%s: a whole number %d..%d" % (key, low, high))
    return value


def check_touch(obj):
    """A touch request from the page -> (kind, numbers...); ValueError if
    it isn't one."""
    if not isinstance(obj, dict):
        raise ValueError("not an object")
    kind = obj.get("type")
    if kind == "touch":
        return (kind, _int_in(obj, "page_id", 0, 255),
                _int_in(obj, "comp", 0, 255))
    if kind == "number":
        return (kind, _int_in(obj, "page_id", 0, 255),
                _int_in(obj, "comp", 0, 255),
                _int_in(obj, "value", 0, 65535))
    if kind == "xy":
        return (kind, _int_in(obj, "x", 0, 1023), _int_in(obj, "y", 0, 1023))
    raise ValueError("type: touch, number or xy")


class Handler(http.server.BaseHTTPRequestHandler):
    server_version = "kiln-screen"
    model = None
    on_touch = None

    def log_message(self, *args):
        pass

    def _send(self, code, body, ctype="application/json"):
        if isinstance(body, (dict, list)):
            body = json.dumps(body).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        url = urllib.parse.urlsplit(self.path)
        if url.path in FILES:
            name, ctype = FILES[url.path]
            try:
                with open(os.path.join(STATIC, name), "rb") as f:
                    body = f.read()
            except OSError:
                return self._send(404, {"error": "no %s" % name})
            return self._send(200, body, ctype)
        if url.path == "/state":
            query = urllib.parse.parse_qs(url.query)
            try:
                since = int(query.get("v", [""])[0])
            except ValueError:
                since = None
            if since is not None:
                self.model.wait(since, WAIT_MAX)
            return self._send(200, self.model.snapshot())
        return self._send(404, {"error": "not found"})

    def do_POST(self):
        if urllib.parse.urlsplit(self.path).path != "/touch":
            return self._send(404, {"error": "not found"})
        if self.on_touch is None:
            return self._send(403, {"error": "view only: the mirror of the"
                                    " real screen takes no touches"})
        # JSON only: a plain form post from another site can't send it
        # without the browser asking first (CORS), and nothing here answers
        ctype = self.headers.get("Content-Type", "").split(";")[0].strip()
        if ctype != "application/json":
            return self._send(415, {"error": "send application/json"})
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            length = -1
        if not 0 < length <= BODY_MAX:
            return self._send(400, {"error": "bad length"})
        try:
            touch = check_touch(json.loads(self.rfile.read(length)))
        except ValueError as e:
            return self._send(400, {"error": str(e)})
        self.on_touch(*touch)
        return self._send(200, {"ok": True})


class Server(http.server.ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def handle_error(self, request, client_address):
        # A browser that closes the page mid-answer (Fluidd's tile
        # reloading, a tab closed) is normal: no traceback in the log
        if isinstance(sys.exc_info()[1], (BrokenPipeError,
                                          ConnectionResetError)):
            return
        super().handle_error(request, client_address)


def serve(model, host="127.0.0.1", port=8092, on_touch=None):
    """Serve MODEL on HOST:PORT in a background thread. ON_TOUCH(kind,
    *numbers) is called for each touch from the page; None: view only.
    Returns the server (server.server_address has the port)."""
    handler = type("ScreenHandler", (Handler,),
                   {"model": model, "on_touch": staticmethod(on_touch)
                    if on_touch else None})
    server = Server((host, port), handler)
    thread = threading.Thread(target=server.serve_forever,
                              name="kiln-screen-web", daemon=True)
    thread.start()
    return server


if __name__ == "__main__":
    sys.exit("kiln_screen.web: imported by kiln_screen.emulator and"
             " kiln_screen.mirror")
