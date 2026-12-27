"""HTTP server, router, request validation and WebSocket framing."""
import base64
import hashlib
import json
import os
import re
import socket
import struct
import sys
import threading
import time
import traceback
from http.server import BaseHTTPRequestHandler
from socketserver import TCPServer, ThreadingMixIn
from urllib.parse import parse_qs, urlsplit

from . import ROOT, VERSION, auth

WEB = os.path.join(ROOT, "web")
MAX_JSON = 12 * 1024 * 1024
MIME = {
    ".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8", ".svg": "image/svg+xml", ".png": "image/png",
    ".json": "application/json", ".webmanifest": "application/manifest+json",
}
ROUTES = {}
MOUNTS = {}     # path prefix -> function(handler, path); must do its own access checks


class ApiError(Exception):
    def __init__(self, status, code, message, **extra):
        super().__init__(message)
        self.status, self.code, self.message, self.extra = status, code, message, extra


def route(method, path, public=False):
    def deco(fn):
        ROUTES[(method, path)] = (fn, public)
        return fn
    return deco


class Stream:
    """A non-JSON response: a file object plus headers."""

    def __init__(self, fileobj, length, ctype, headers=None, cleanup=None, status=200):
        self.file, self.length, self.ctype = fileobj, length, ctype
        self.headers, self.cleanup, self.status = headers or {}, cleanup, status


class Request:
    def __init__(self, handler, query):
        self.h, self.query = handler, query
        self.length = handler.body_length
        self._json = None

    def q(self, name, default=None):
        return self.query.get(name, [default])[0]

    @property
    def json(self):
        if self._json is None:
            if self.length > MAX_JSON:
                raise ApiError(413, "too_large", "That request is too large.")
            raw = self.h.read_body(self.length)
            try:
                self._json = json.loads(raw.decode("utf-8")) if raw else {}
            except ValueError:
                raise ApiError(400, "bad_json", "The request body is not valid JSON.")
            if not isinstance(self._json, dict):
                raise ApiError(400, "bad_json", "The request body must be a JSON object.")
        return self._json

    def arg(self, name, kind=str, default=None, required=True):
        val = self.json.get(name, default)
        if val is None:
            if required:
                raise ApiError(400, "missing", "Missing value: %s" % name)
            return None
        if kind is int and isinstance(val, bool) or not isinstance(val, kind):
            raise ApiError(400, "bad_value", "Wrong type for: %s" % name)
        return val


_asset_cache = {"t": 0, "v": ""}


def asset_version():
    """Changes whenever any web file changes, so assets can be cached forever by URL."""
    now = time.monotonic()
    if _asset_cache["v"] and now - _asset_cache["t"] < 2:
        return _asset_cache["v"]
    h = hashlib.sha1(VERSION.encode())
    for base, dirs, files in os.walk(WEB):
        dirs.sort()
        for f in sorted(files):
            st = os.stat(os.path.join(base, f))
            h.update(("%s:%d:%d;" % (f, st.st_size, st.st_mtime_ns)).encode())
    _asset_cache.update(t=now, v=h.hexdigest()[:12])
    return _asset_cache["v"]


CSP = ("default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
       "img-src 'self' data: blob:; media-src 'self' blob:; font-src 'self'; "
       "connect-src 'self' ws://localhost:{port}; manifest-src 'self'; "
       "frame-src http://127.0.0.1:* http://localhost:{port}/apps/; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "PocketOS"
    sys_version = ""
    timeout = 75
    disable_nagle_algorithm = True
    body_length = 0
    body_read = 0

    def log_message(self, *a):
        pass

    # -- plumbing ---------------------------------------------------------
    def read_body(self, n):
        data = self.rfile.read(n) if n else b""
        self.body_read += len(data)
        return data

    def reply(self, status, body, ctype, headers=(), secure=True):
        if isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        if secure:
            self.security_headers()
        for k, v in headers:
            self.send_header(k, v)
        # An unread body would be parsed as the next request on this connection.
        if self.body_read < self.body_length:
            self.close_connection = True
            self.send_header("Connection", "close")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def security_headers(self):
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("X-Frame-Options", "DENY")

    def reply_json(self, status, obj, headers=()):
        self.reply(status, json.dumps(obj, separators=(",", ":")),
                   "application/json; charset=utf-8", [("Cache-Control", "no-store")] + list(headers))

    def fail(self, status, code, message, **extra):
        self.reply_json(status, dict(extra, error=code, message=message))

    # -- request entry ----------------------------------------------------
    def handle_any(self):
        self.body_length = self.body_read = 0
        try:
            self.dispatch()
        except ApiError as e:
            self.fail(e.status, e.code, e.message, **e.extra)
        except (BrokenPipeError, ConnectionResetError, socket.timeout):
            self.close_connection = True
        except PermissionError as e:
            self.fail(403, "permission", "Permission denied: %s" % (e.filename or ""))
        except FileNotFoundError as e:
            self.fail(404, "not_found", "Not found: %s" % (e.filename or ""))
        except OSError as e:
            self.fail(500, "os_error", e.strerror or str(e))
        except Exception:
            traceback.print_exc()
            sys.stderr.flush()
            self.fail(500, "internal", "Something went wrong in the backend. Details are in the POCKET OS log.")

    do_GET = do_POST = do_PUT = do_DELETE = do_HEAD = handle_any

    def dispatch(self):
        port = self.server.server_address[1]
        if self.headers.get("Transfer-Encoding"):
            self.close_connection = True
            raise ApiError(400, "bad_request", "Chunked uploads are not supported.")
        raw_len = self.headers.get("Content-Length") or "0"
        if not re.match(r"^[0-9]{1,12}$", raw_len):
            self.close_connection = True
            raise ApiError(400, "bad_request", "Bad Content-Length.")
        self.body_length = int(raw_len)

        # Host check defeats DNS rebinding: a hostile page can point its own name at
        # 127.0.0.1, but cannot make Safari send "Host: localhost".
        host = (self.headers.get("Host") or "").lower()
        local = "localhost:%d" % port
        url = urlsplit(self.path)
        if host == "127.0.0.1:%d" % port and self.command == "GET" and url.path == "/":
            # Previews run on 127.0.0.1. Keeping the desktop on "localhost" means the
            # session cookie is never sent to a project's own server.
            self.send_response(302)
            self.send_header("Location", "http://%s/" % local)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        if host != local:
            raise ApiError(403, "bad_host", "Open POCKET OS at http://%s" % local)

        for prefix, fn in MOUNTS.items():
            if url.path.startswith(prefix):
                if self.command not in ("GET", "HEAD"):
                    raise ApiError(405, "method", "Method not allowed.")
                return fn(self, url.path[len(prefix):])

        origin = self.headers.get("Origin")
        if origin is not None and origin != "http://" + local:
            raise ApiError(403, "bad_origin", "Requests from other sites are blocked.")

        if url.path.startswith("/api/"):
            site = self.headers.get("Sec-Fetch-Site")
            if site is not None and site not in ("same-origin", "none"):
                raise ApiError(403, "bad_origin", "Requests from other sites are blocked.")
            return self.api(url)
        if self.command not in ("GET", "HEAD"):
            raise ApiError(405, "method", "Method not allowed.")
        return self.static(url.path, port)

    def api(self, url):
        entry = ROUTES.get((self.command, url.path))
        if not entry:
            raise ApiError(404, "no_route", "Unknown API call.")
        fn, public = entry
        # A custom header cannot be added cross-site without a CORS preflight, which is never granted.
        if self.command != "GET" and not self.headers.get("X-Pocket"):
            raise ApiError(403, "csrf", "Request blocked.")
        self.session = auth.check(self.headers.get("Cookie"))
        if not public and not self.session:
            raise ApiError(401, "unpaired", "This browser is not paired with POCKET OS.")
        # Cookies are shared by every port on localhost, so a cookie alone may read but never act.
        # The key lives in the desktop's own origin storage, which other ports cannot see.
        if not public and self.command != "GET" and not auth.check_key(self.session, self.headers.get("X-Pocket")):
            raise ApiError(401, "unpaired", "This browser needs to be paired again.")
        result = fn(Request(self, parse_qs(url.query, keep_blank_values=True)))
        if result is NotImplemented:   # handler took over the socket
            return
        if isinstance(result, Stream):
            return self.stream(result)
        headers = ()
        if isinstance(result, tuple):
            result, headers = result
        self.reply_json(200, result if result is not None else {"ok": True}, headers)

    def stream(self, s):
        try:
            self.send_response(s.status)
            self.send_header("Content-Type", s.ctype)
            self.send_header("Content-Length", str(s.length))
            self.send_header("Cache-Control", "no-store")
            self.security_headers()
            for k, v in s.headers.items():
                self.send_header(k, v)
            self.end_headers()
            left = s.length
            while left > 0:
                chunk = s.file.read(min(65536, left))
                if not chunk:
                    self.close_connection = True
                    break
                self.wfile.write(chunk)
                left -= len(chunk)
        finally:
            s.file.close()
            if s.cleanup:
                s.cleanup()

    def static(self, path, port):
        if path in ("/", "/index.html"):
            with open(os.path.join(WEB, "index.html"), encoding="utf-8") as f:
                html = f.read().replace("{{v}}", asset_version())
            return self.reply(200, html, MIME[".html"], [
                ("Cache-Control", "no-cache"), ("Content-Security-Policy", CSP.format(port=port))])
        m = re.match(r"^/s/[0-9a-f]+/((?:[A-Za-z0-9_-]+/)*[A-Za-z0-9_-]+(?:\.[A-Za-z0-9_-]+)*)$", path)
        name = m.group(1) if m else {"/favicon.ico": "icon.png", "/apple-touch-icon.png": "icon.png",
                                     "/apple-touch-icon-precomposed.png": "icon.png"}.get(path)
        full = os.path.join(WEB, name) if name else None
        if not full or not os.path.isfile(full):
            raise ApiError(404, "not_found", "Not found.")
        with open(full, "rb") as f:
            data = f.read()
        self.reply(200, data, MIME.get(os.path.splitext(full)[1], "application/octet-stream"),
                   [("Cache-Control", "public, max-age=31536000, immutable")])

    # -- WebSocket --------------------------------------------------------
    def upgrade(self):
        key = self.headers.get("Sec-WebSocket-Key")
        if (self.headers.get("Upgrade") or "").lower() != "websocket" or not key:
            raise ApiError(400, "bad_request", "Expected a WebSocket.")
        # Browsers always send Origin on WebSockets; require it, since CORS does not apply here.
        if not self.headers.get("Origin"):
            raise ApiError(403, "bad_origin", "Origin required.")
        accept = base64.b64encode(hashlib.sha1(
            (key.strip() + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()).digest()).decode()
        self.send_response(101)
        self.send_header("Upgrade", "websocket")
        self.send_header("Connection", "Upgrade")
        self.send_header("Sec-WebSocket-Accept", accept)
        self.end_headers()
        self.close_connection = True
        self.connection.settimeout(None)
        return WebSocket(self)


class WebSocket:
    def __init__(self, handler):
        self.r, self.sock = handler.rfile, handler.connection
        self.lock = threading.Lock()
        self.open = True
        self.closing = False

    def send(self, data, op=2):
        n = len(data)
        head = bytes([0x80 | op])
        head += bytes([n]) if n < 126 else struct.pack("!BH", 126, n) if n < 65536 else struct.pack("!BQ", 127, n)
        with self.lock:
            if self.closing:     # nothing may follow a close frame
                raise BrokenPipeError
            self.closing = op == 8
            self.sock.sendall(head + data)

    def recv(self):
        """Next (opcode, payload), or None once closed. Handles fragments and pings."""
        parts, first, total = [], None, 0
        while True:
            head = self.r.read(2)
            if len(head) < 2:
                return None
            fin, op, n = head[0] & 0x80, head[0] & 15, head[1] & 127
            if not head[1] & 0x80:
                return None   # clients must mask
            if n == 126:
                n = struct.unpack("!H", self.r.read(2))[0]
            elif n == 127:
                n = struct.unpack("!Q", self.r.read(8))[0]
            total += n
            if total > 4 * 1024 * 1024:
                return None
            mask, data = self.r.read(4), self.r.read(n)
            if len(data) < n:
                return None
            if n:
                m = (mask * (n // 4 + 1))[:n]
                data = (int.from_bytes(data, "big") ^ int.from_bytes(m, "big")).to_bytes(n, "big")
            if op == 8:
                try:
                    self.send(data[:2], 8)
                except OSError:
                    pass
                return None
            if op == 9:
                self.send(data, 10)
                continue
            if op == 10:
                continue
            if op:
                first = op
            parts.append(data)
            if fin:
                return first, b"".join(parts)

    def close(self):
        self.open = False
        try:
            self.sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass


class Server(ThreadingMixIn, TCPServer):
    daemon_threads = True
    allow_reuse_address = True
    request_queue_size = 64

    def handle_error(self, request, client_address):
        exc = sys.exc_info()[1]
        if not isinstance(exc, (ConnectionError, socket.timeout, ValueError)):
            traceback.print_exc()
            sys.stderr.flush()


def make_server(port):
    # 127.0.0.1 only, by design: there is no option to listen on the network.
    return Server(("127.0.0.1", port), Handler)
